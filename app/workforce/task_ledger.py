import json
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.workforce.handlers import handler_registry
from app.workforce.limits import get_workforce_limits
from app.workforce.models import (
    WorkforceAgent,
    WorkforceAgentPermission,
    WorkforceApproval,
    WorkforceTask,
)


_MAX_TASK_INPUT_BYTES = 16_384
_MAX_ATTEMPTS = 5
_TASK_CREATION_LOCK = RLock()


def create_task(
    database: Session,
    *,
    clinic_id: int,
    requested_by: str,
    agent_id: int,
    handler_key: str,
    input_data: Dict[str, Any],
    parent_id: Optional[int] = None,
    max_attempts: Optional[int] = None,
) -> WorkforceTask:
    with _TASK_CREATION_LOCK:
        return _create_task(
            database,
            clinic_id=clinic_id,
            requested_by=requested_by,
            agent_id=agent_id,
            handler_key=handler_key,
            input_data=input_data,
            parent_id=parent_id,
            max_attempts=max_attempts,
        )


def _create_task(
    database: Session,
    *,
    clinic_id: int,
    requested_by: str,
    agent_id: int,
    handler_key: str,
    input_data: Dict[str, Any],
    parent_id: Optional[int],
    max_attempts: Optional[int],
) -> WorkforceTask:
    if not isinstance(clinic_id, int) or clinic_id <= 0:
        raise ValueError("A valid clinic_id is required")
    if not requested_by or len(requested_by) > 200:
        raise ValueError("A requesting user is required")
    if not isinstance(input_data, dict):
        raise ValueError("Task input must be a JSON object")
    try:
        serialized_input = json.dumps(input_data, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError("Task input must contain JSON-compatible values") from error
    if len(serialized_input.encode("utf-8")) > _MAX_TASK_INPUT_BYTES:
        raise ValueError("Task input exceeds the 16 KiB limit")
    handler_spec = handler_registry.get_spec(handler_key)

    agent = (
        database.query(WorkforceAgent)
        .filter_by(id=agent_id, clinic_id=clinic_id, is_enabled=True)
        .first()
    )
    if agent is None:
        raise LookupError("Enabled agent not found")
    if max_attempts is None:
        max_attempts = min(agent.max_retries + 1, _MAX_ATTEMPTS)
    if not isinstance(max_attempts, int) or not 1 <= max_attempts <= _MAX_ATTEMPTS:
        raise ValueError(f"max_attempts must be between 1 and {_MAX_ATTEMPTS}")

    task_status = "pending"
    required_permission = handler_spec.required_permission
    if required_permission:
        permission = (
            database.query(WorkforceAgentPermission)
            .filter_by(
                agent_id=agent.id,
                permission=required_permission,
                is_granted=True,
            )
            .first()
        )
        if (
            permission is None
            or required_permission not in (agent.capabilities or [])
        ):
            raise PermissionError("Agent lacks permission for this handler")
        if permission.requires_approval:
            task_status = "awaiting_approval"

    parent = None
    if parent_id is not None:
        parent = (
            database.query(WorkforceTask)
            .filter_by(id=parent_id, clinic_id=clinic_id)
            .first()
        )
        if parent is None:
            raise LookupError("Parent task not found")
        if parent.status not in {"pending", "queued", "running"}:
            raise ValueError("A child can only be delegated from a non-terminal task")

        limits = get_workforce_limits()
        if parent.depth >= limits.max_recursion_depth:
            raise ValueError("Maximum Workforce delegation depth reached")
        child_count = (
            database.query(WorkforceTask)
            .filter_by(parent_id=parent.id, clinic_id=clinic_id)
            .count()
        )
        if child_count >= limits.max_children_per_parent:
            raise ValueError("Maximum children per parent reached")
        root_task_id = parent.root_task_id or parent.id
        descendant_count = (
            database.query(WorkforceTask)
            .filter_by(root_task_id=root_task_id, clinic_id=clinic_id)
            .filter(WorkforceTask.id != root_task_id)
            .count()
        )
        if descendant_count >= limits.max_descendants_per_root:
            raise ValueError("Maximum descendants per root task reached")

    task = WorkforceTask(
        parent_id=parent.id if parent else None,
        root_task_id=(parent.root_task_id or parent.id) if parent else None,
        clinic_id=clinic_id,
        agent_id=agent.id,
        handler_key=handler_key,
        requested_by=requested_by,
        depth=(parent.depth + 1) if parent else 0,
        status=task_status,
        input_data=input_data,
        max_attempts=max_attempts,
    )
    database.add(task)
    database.flush()
    if parent is None:
        task.root_task_id = task.id
        database.flush()
    if task_status == "awaiting_approval":
        database.add(
            WorkforceApproval(
                task_id=task.id,
                permission=required_permission,
                status="pending",
                requested_by=requested_by,
            )
        )
        database.flush()
    return task


def get_task(
    database: Session,
    *,
    task_id: int,
    clinic_id: int,
) -> Optional[WorkforceTask]:
    return (
        database.query(WorkforceTask)
        .filter_by(id=task_id, clinic_id=clinic_id)
        .first()
    )


def list_tasks(
    database: Session,
    *,
    clinic_id: int,
    limit: int = 50,
    offset: int = 0,
):
    if not 1 <= limit <= 100:
        raise ValueError("Task list limit must be between 1 and 100")
    if offset < 0:
        raise ValueError("Task list offset must not be negative")
    return (
        database.query(WorkforceTask)
        .filter_by(clinic_id=clinic_id)
        .order_by(WorkforceTask.created_at.desc(), WorkforceTask.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def cancel_task(
    database: Session,
    *,
    task_id: int,
    clinic_id: int,
    cancelled_by: str,
) -> WorkforceTask:
    task = get_task(database, task_id=task_id, clinic_id=clinic_id)
    if task is None:
        raise LookupError("Task not found")
    now = datetime.now(timezone.utc)
    pending = [task]
    visited = set()
    changed = False
    while pending:
        current = pending.pop()
        if current.id in visited:
            continue
        visited.add(current.id)
        if current.status not in {"completed", "failed", "cancelled", "rejected"}:
            changed = True
            current.cancel_requested = True
            current.cancelled_by = cancelled_by
            if current.status != "running":
                current.status = "cancelled"
                current.completed_at = now
                for approval in current.approvals:
                    if approval.status == "pending":
                        approval.status = "cancelled"
                        approval.decided_by = cancelled_by
                        approval.decided_at = now
        children = (
            database.query(WorkforceTask)
            .filter_by(parent_id=current.id, clinic_id=clinic_id)
            .all()
        )
        pending.extend(children)
    if not changed:
        raise ValueError("Task and its descendants are already terminal")
    database.flush()
    return task
