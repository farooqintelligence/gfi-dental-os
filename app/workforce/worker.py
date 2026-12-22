import asyncio
import json
import logging
import os
from threading import Lock
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

from app.workforce.database import WorkforceSessionLocal
from app.workforce.handlers import TaskExecutionContext, handler_registry
from app.workforce.models import (
    WorkforceAgent,
    WorkforceAgentPermission,
    WorkforceApproval,
    WorkforceExecution,
    WorkforceTask,
)


_MAX_RESULT_BYTES = 16_384
_MAX_RETRY_DELAY_SECONDS = 30
_PROCESS_WORKER_LOCK = Lock()
_PROCESS_WORKER_OWNER: Optional[int] = None
logger = logging.getLogger(__name__)


def workforce_worker_enabled() -> bool:
    value = os.environ.get("GFI_WORKFORCE_WORKER_ENABLED", "false").strip().lower()
    if value in {"1", "true", "yes"}:
        from app.core.config import get_app_environment

        if get_app_environment() in {"staging", "production"}:
            raise RuntimeError(
                "The local Workforce worker is supported only in development and test"
            )
        return True
    if value in {"0", "false", "no", ""}:
        return False
    raise RuntimeError(
        "GFI_WORKFORCE_WORKER_ENABLED must be a boolean value"
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _safe_result(result: Any) -> Dict[str, Any]:
    if not isinstance(result, dict):
        raise ValueError("Task handlers must return a JSON object")
    serialized = json.dumps(result, allow_nan=False)
    if len(serialized.encode("utf-8")) > _MAX_RESULT_BYTES:
        raise ValueError("Task handler result exceeds the 16 KiB limit")
    return result


class WorkforceWorker:
    def __init__(
        self,
        session_factory=WorkforceSessionLocal,
        *,
        poll_interval: float = 0.5,
        retry_delay_seconds: float = 1.0,
    ) -> None:
        if poll_interval <= 0 or retry_delay_seconds < 0:
            raise ValueError("Worker polling and retry delays are invalid")
        self._session_factory = session_factory
        self._poll_interval = poll_interval
        self._retry_delay_seconds = retry_delay_seconds
        self._stop_event: Optional[asyncio.Event] = None
        self._worker_task: Optional[asyncio.Task] = None
        self._owns_worker_slot = False
        self.last_error: Optional[str] = None

    async def start(self) -> None:
        if self._worker_task and not self._worker_task.done():
            return
        self._acquire_worker_slot()
        self._stop_event = asyncio.Event()
        try:
            await asyncio.to_thread(self.recover_interrupted_tasks)
            self._worker_task = asyncio.create_task(self.run_forever())
        except Exception:
            self._release_worker_slot()
            raise

    async def stop(self) -> None:
        if self._stop_event is None or self._worker_task is None:
            return
        self._stop_event.set()
        try:
            await self._worker_task
        finally:
            self._worker_task = None
            self._release_worker_slot()

    def _acquire_worker_slot(self) -> None:
        global _PROCESS_WORKER_OWNER
        with _PROCESS_WORKER_LOCK:
            owner_id = id(self)
            if (
                _PROCESS_WORKER_OWNER is not None
                and _PROCESS_WORKER_OWNER != owner_id
            ):
                raise RuntimeError("Only one Workforce worker may run per process")
            _PROCESS_WORKER_OWNER = owner_id
            self._owns_worker_slot = True

    def _release_worker_slot(self) -> None:
        global _PROCESS_WORKER_OWNER
        if not self._owns_worker_slot:
            return
        with _PROCESS_WORKER_LOCK:
            if _PROCESS_WORKER_OWNER == id(self):
                _PROCESS_WORKER_OWNER = None
            self._owns_worker_slot = False

    async def run_forever(self) -> None:
        if self._stop_event is None:
            self._stop_event = asyncio.Event()
        while not self._stop_event.is_set():
            try:
                worked = await self.run_once()
            except Exception:
                self.last_error = "Workforce worker iteration failed"
                logger.error("Workforce worker iteration failed; retrying safely")
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=self._poll_interval,
                    )
                except asyncio.TimeoutError:
                    pass
                continue
            self.last_error = None
            if not worked:
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=self._poll_interval,
                    )
                except asyncio.TimeoutError:
                    pass

    async def run_once(self) -> bool:
        claimed_task = await asyncio.to_thread(self._claim_next_task)
        if claimed_task is None:
            return False

        (
            task_id,
            attempt_number,
            handler_key,
            input_data,
            clinic_id,
            agent_id,
        ) = claimed_task
        try:
            handler_spec = handler_registry.get_spec(handler_key)
            handler_timeout = float(os.getenv("GFI_WORKFORCE_HANDLER_TIMEOUT_SECONDS", "30"))
            if handler_spec.accepts_context:
                context = TaskExecutionContext(
                    task_id=task_id,
                    clinic_id=clinic_id,
                    agent_id=agent_id,
                    delegate_callback=lambda child_agent_id, child_handler_key, child_input: (
                        self._delegate_task(
                            parent_task_id=task_id,
                            clinic_id=clinic_id,
                            parent_agent_id=agent_id,
                            child_agent_id=child_agent_id,
                            handler_key=child_handler_key,
                            input_data=child_input,
                        )
                    ),
                )
                result = await asyncio.wait_for(
                    asyncio.to_thread(
                        handler_spec.handler,
                        input_data,
                        context,
                    ),
                    timeout=handler_timeout,
                )
            else:
                result = await asyncio.wait_for(
                    asyncio.to_thread(
                        handler_spec.handler,
                        input_data,
                    ),
                    timeout=handler_timeout,
                )
            safe_result = _safe_result(result)
        except Exception:
            await asyncio.to_thread(
                self._finish_task,
                task_id,
                attempt_number,
                None,
                "Handler execution failed",
            )
        else:
            await asyncio.to_thread(
                self._finish_task,
                task_id,
                attempt_number,
                safe_result,
                None,
            )
        return True

    def recover_interrupted_tasks(self) -> int:
        database = self._session_factory()
        recovered_count = 0
        try:
            running_tasks = (
                database.query(WorkforceTask)
                .filter_by(status="running")
                .order_by(WorkforceTask.id)
                .all()
            )
            now = _utcnow()
            for task in running_tasks:
                execution = (
                    database.query(WorkforceExecution)
                    .filter_by(task_id=task.id, status="running")
                    .order_by(WorkforceExecution.attempt_number.desc())
                    .first()
                )
                if execution is not None:
                    execution.status = (
                        "cancelled" if task.cancel_requested else "failed"
                    )
                    execution.completed_at = now
                    execution.error_summary = (
                        None
                        if task.cancel_requested
                        else "Worker restarted during execution"
                    )
                if task.cancel_requested:
                    task.status = "cancelled"
                    task.completed_at = now
                elif task.attempt_count < task.max_attempts:
                    task.status = "pending"
                    task.next_attempt_at = now
                    task.error_summary = "Worker restarted; retry scheduled"
                else:
                    task.status = "failed"
                    task.completed_at = now
                    task.error_summary = "Worker restarted after final attempt"
                task.updated_at = now
                recovered_count += 1
            database.commit()
            return recovered_count
        except Exception:
            database.rollback()
            raise
        finally:
            database.close()

    def _claim_next_task(
        self,
    ) -> Optional[Tuple[int, int, str, Dict[str, Any], int, int]]:
        database = self._session_factory()
        try:
            now = _utcnow()
            candidate = (
                database.query(WorkforceTask)
                .filter(
                    WorkforceTask.status == "pending",
                    (WorkforceTask.next_attempt_at.is_(None))
                    | (WorkforceTask.next_attempt_at <= now),
                )
                .order_by(WorkforceTask.created_at, WorkforceTask.id)
                .first()
            )
            if candidate is None:
                return None

            agent = (
                database.query(WorkforceAgent)
                .filter_by(
                    id=candidate.agent_id,
                    clinic_id=candidate.clinic_id,
                    is_enabled=True,
                )
                .first()
            )
            if agent is None:
                self._fail_unclaimable_task(
                    database,
                    candidate,
                    "Agent is disabled or unavailable",
                    now,
                )
                return None

            try:
                required_permission = handler_registry.required_permission(
                    candidate.handler_key
                )
            except ValueError:
                self._fail_unclaimable_task(
                    database,
                    candidate,
                    "Task handler is unavailable",
                    now,
                )
                return None

            if required_permission:
                grant = (
                    database.query(WorkforceAgentPermission)
                    .filter_by(
                        agent_id=agent.id,
                        permission=required_permission,
                        is_granted=True,
                    )
                    .first()
                )
                approval = (
                    database.query(WorkforceApproval)
                    .filter_by(
                        task_id=candidate.id,
                        permission=required_permission,
                        status="approved",
                    )
                    .first()
                )
                if (
                    grant is None
                    or required_permission not in (agent.capabilities or [])
                    or (grant.requires_approval and approval is None)
                ):
                    self._fail_unclaimable_task(
                        database,
                        candidate,
                        "Required permission or approval is unavailable",
                        now,
                    )
                    return None

            candidate.status = "running"
            candidate.started_at = candidate.started_at or now
            candidate.updated_at = now
            candidate.attempt_count += 1
            candidate.next_attempt_at = None
            execution = WorkforceExecution(
                task_id=candidate.id,
                attempt_number=candidate.attempt_count,
                status="running",
                started_at=now,
            )
            database.add(execution)
            database.commit()
            return (
                candidate.id,
                candidate.attempt_count,
                candidate.handler_key,
                candidate.input_data,
                candidate.clinic_id,
                candidate.agent_id,
            )
        except Exception:
            database.rollback()
            raise
        finally:
            database.close()

    def _delegate_task(
        self,
        *,
        parent_task_id: int,
        clinic_id: int,
        parent_agent_id: int,
        child_agent_id: int,
        handler_key: str,
        input_data: Dict[str, Any],
    ) -> int:
        from app.workforce.task_ledger import create_task

        database = self._session_factory()
        try:
            child = create_task(
                database,
                clinic_id=clinic_id,
                requested_by=f"agent:{parent_agent_id}",
                agent_id=child_agent_id,
                handler_key=handler_key,
                input_data=input_data,
                parent_id=parent_task_id,
            )
            database.commit()
            return child.id
        except Exception:
            database.rollback()
            raise
        finally:
            database.close()

    def _fail_unclaimable_task(
        self,
        database: Session,
        task: WorkforceTask,
        error_summary: str,
        now: datetime,
    ) -> None:
        task.status = "failed"
        task.error_summary = error_summary
        task.completed_at = now
        task.updated_at = now
        database.commit()

    def _finish_task(
        self,
        task_id: int,
        attempt_number: int,
        result: Optional[Dict[str, Any]],
        error_summary: Optional[str],
    ) -> None:
        database = self._session_factory()
        try:
            task = database.query(WorkforceTask).filter_by(id=task_id).first()
            execution = (
                database.query(WorkforceExecution)
                .filter_by(task_id=task_id, attempt_number=attempt_number)
                .first()
            )
            if task is None or execution is None:
                raise LookupError("Claimed Workforce task or execution disappeared")

            now = _utcnow()
            execution.completed_at = now
            if task.cancel_requested:
                execution.status = "cancelled"
                task.status = "cancelled"
                task.completed_at = now
                task.error_summary = None
            elif error_summary:
                execution.status = "failed"
                execution.error_summary = error_summary
                task.error_summary = error_summary
                if task.attempt_count < task.max_attempts:
                    retry_delay = min(
                        self._retry_delay_seconds * (2 ** (attempt_number - 1)),
                        _MAX_RETRY_DELAY_SECONDS,
                    )
                    task.status = "pending"
                    task.next_attempt_at = now + timedelta(seconds=retry_delay)
                else:
                    task.status = "failed"
                    task.completed_at = now
            else:
                execution.status = "completed"
                task.status = "completed"
                task.result_data = result
                task.error_summary = None
                task.completed_at = now
            task.updated_at = now
            database.commit()
        except Exception:
            database.rollback()
            raise
        finally:
            database.close()
