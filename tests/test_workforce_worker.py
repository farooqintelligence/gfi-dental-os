import asyncio
import threading
import tempfile
import unittest
import os
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.orm import sessionmaker

from app.workforce.database import WorkforceBase, create_workforce_engine
from app.workforce.handlers import handler_registry
from app.workforce.models import WorkforceExecution, WorkforceTask
from app.workforce.permissions import grant_agent_permission
from app.workforce.registry import create_agent
from app.workforce.task_ledger import cancel_task, create_task
from app.workforce.worker import WorkforceWorker, workforce_worker_enabled


class WorkforceWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory(
            prefix="gfi-workforce-worker-"
        )
        database_path = Path(self.temporary_directory.name) / "workforce.db"
        self.engine = create_workforce_engine(f"sqlite:///{database_path}")
        WorkforceBase.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        self.database = self.session_factory()
        self.agent = create_agent(
            self.database,
            clinic_id=72,
            agent_key="worker.echo",
            display_name="Worker Echo",
            role="task_executor",
            instructions="Echo structured task inputs.",
            max_retries=1,
        )
        self.database.commit()
        self.worker = WorkforceWorker(
            self.session_factory,
            poll_interval=0.01,
            retry_delay_seconds=0,
        )

    def tearDown(self):
        self.database.close()
        self.engine.dispose()
        self.temporary_directory.cleanup()

    def _create_task(self, *, handler_key="local.echo", max_attempts=None):
        return create_task(
            self.database,
            clinic_id=72,
            requested_by="user-12",
            agent_id=self.agent.id,
            handler_key=handler_key,
            input_data={"message": "safe local task"},
            max_attempts=max_attempts,
        )

    def test_worker_executes_only_registered_handler_and_records_history(self):
        task = self._create_task()
        self.database.commit()

        self.assertTrue(asyncio.run(self.worker.run_once()))
        self.database.refresh(task)
        self.assertEqual(task.status, "completed")
        self.assertEqual(task.result_data, {"echo": {"message": "safe local task"}})
        self.assertEqual(len(task.executions), 1)
        self.assertEqual(task.executions[0].status, "completed")

    def test_worker_retries_transient_failure_and_records_each_attempt(self):
        outcomes = {"calls": 0}

        def fail_once(input_data):
            outcomes["calls"] += 1
            if outcomes["calls"] == 1:
                raise RuntimeError("sensitive exception text must not be stored")
            return {"ok": True}

        handler_registry.register(
            "test.fail-once",
            fail_once,
            replace=True,
        )
        task = self._create_task(handler_key="test.fail-once")
        self.database.commit()

        self.assertTrue(asyncio.run(self.worker.run_once()))
        self.database.refresh(task)
        self.assertEqual(task.status, "pending")
        self.assertEqual(task.error_summary, "Handler execution failed")

        self.assertTrue(asyncio.run(self.worker.run_once()))
        self.database.refresh(task)
        self.assertEqual(task.status, "completed")
        self.assertEqual(task.attempt_count, 2)
        self.assertEqual(
            [execution.status for execution in task.executions],
            ["failed", "completed"],
        )
        self.assertNotIn(
            "sensitive",
            " ".join(execution.error_summary or "" for execution in task.executions),
        )

    def test_pending_task_can_be_cancelled_before_execution(self):
        task = self._create_task()
        cancel_task(
            self.database,
            task_id=task.id,
            clinic_id=72,
            cancelled_by="user-12",
        )
        self.database.commit()

        self.assertFalse(asyncio.run(self.worker.run_once()))
        self.database.refresh(task)
        self.assertEqual(task.status, "cancelled")
        self.assertEqual(task.attempt_count, 0)

    def test_running_task_cancellation_discards_handler_result(self):
        entered_handler = threading.Event()
        finish_handler = threading.Event()

        def wait_handler(input_data):
            entered_handler.set()
            finish_handler.wait(timeout=5)
            return {"should_not_be_saved": True}

        handler_registry.register("test.wait", wait_handler, replace=True)
        task = self._create_task(handler_key="test.wait")
        self.database.commit()

        async def execute_and_cancel():
            execution = asyncio.create_task(self.worker.run_once())
            self.assertTrue(await asyncio.to_thread(entered_handler.wait, 2))
            cancel_database = self.session_factory()
            try:
                cancel_task(
                    cancel_database,
                    task_id=task.id,
                    clinic_id=72,
                    cancelled_by="user-12",
                )
                cancel_database.commit()
            finally:
                cancel_database.close()
            finish_handler.set()
            self.assertTrue(await execution)

        asyncio.run(execute_and_cancel())
        self.database.refresh(task)
        self.assertEqual(task.status, "cancelled")
        self.assertIsNone(task.result_data)
        self.assertEqual(task.executions[0].status, "cancelled")

    def test_startup_recovers_interrupted_tasks_with_retry_bounds(self):
        retryable = self._create_task(max_attempts=2)
        final_attempt = self._create_task(max_attempts=1)
        for task in (retryable, final_attempt):
            task.status = "running"
            task.attempt_count = 1
            self.database.add(
                WorkforceExecution(
                    task_id=task.id,
                    attempt_number=1,
                    status="running",
                )
            )
        self.database.commit()

        recovered = self.worker.recover_interrupted_tasks()
        self.database.refresh(retryable)
        self.database.refresh(final_attempt)
        self.assertEqual(recovered, 2)
        self.assertEqual(retryable.status, "pending")
        self.assertEqual(final_attempt.status, "failed")
        self.assertTrue(all(item.status == "failed" for item in retryable.executions))
        self.assertTrue(all(item.status == "failed" for item in final_attempt.executions))

    def test_registered_delegation_handler_creates_bounded_child_work(self):
        parent_agent = create_agent(
            self.database,
            clinic_id=72,
            agent_key="worker.delegate",
            display_name="Delegating Agent",
            role="coordinator",
            instructions="Delegate an approved child task.",
            capabilities=["tasks.delegate"],
        )
        child_agent = create_agent(
            self.database,
            clinic_id=72,
            agent_key="worker.child",
            display_name="Child Agent",
            role="task_executor",
            instructions="Execute child work.",
        )
        grant_agent_permission(
            self.database,
            agent_id=parent_agent.id,
            clinic_id=72,
            permission="tasks.delegate",
            requires_approval=False,
        )
        parent = create_task(
            self.database,
            clinic_id=72,
            requested_by="user:12",
            agent_id=parent_agent.id,
            handler_key="local.delegate",
            input_data={
                "child_agent_id": child_agent.id,
                "child_handler_key": "local.echo",
                "child_input": {"message": "delegated"},
            },
        )
        self.database.commit()

        self.assertTrue(asyncio.run(self.worker.run_once()))
        self.database.refresh(parent)
        self.assertEqual(parent.status, "completed")
        child = (
            self.database.query(WorkforceTask)
            .filter_by(parent_id=parent.id)
            .one()
        )
        self.assertEqual(child.root_task_id, parent.root_task_id)
        self.assertEqual(child.requested_by, f"agent:{parent_agent.id}")
        self.assertEqual(child.status, "pending")

        self.assertTrue(asyncio.run(self.worker.run_once()))
        self.database.refresh(child)
        self.assertEqual(child.status, "completed")
        self.assertEqual(child.result_data, {"echo": {"message": "delegated"}})

    def test_worker_lifecycle_processes_queue_and_stops_cleanly(self):
        task = self._create_task()
        self.database.commit()

        async def run_worker():
            await self.worker.start()
            for _ in range(100):
                await asyncio.sleep(0.01)
                self.database.refresh(task)
                if task.status == "completed":
                    break
            await self.worker.stop()

        asyncio.run(run_worker())
        self.database.refresh(task)
        self.assertEqual(task.status, "completed")

    def test_only_one_worker_instance_can_run_per_process(self):
        second_worker = WorkforceWorker(self.session_factory)

        async def run_workers():
            await self.worker.start()
            try:
                with self.assertRaisesRegex(RuntimeError, "Only one Workforce worker"):
                    await second_worker.start()
            finally:
                await self.worker.stop()

        asyncio.run(run_workers())

    def test_worker_configuration_rejects_production_and_invalid_values(self):
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "GFI_WORKFORCE_WORKER_ENABLED": "true",
            },
            clear=False,
        ):
            with self.assertRaisesRegex(RuntimeError, "only in development and test"):
                workforce_worker_enabled()
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "development",
                "GFI_WORKFORCE_WORKER_ENABLED": "sometimes",
            },
            clear=False,
        ):
            with self.assertRaisesRegex(RuntimeError, "must be a boolean"):
                workforce_worker_enabled()


if __name__ == "__main__":
    unittest.main()
