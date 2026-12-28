"""Tests for M4 transactional outbox worker and asynchronous workflow execution."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.governance import WorkflowRun
from app.models.models import AuditLog, Clinic, OutboxEvent, User, VerificationStatus
from app.services.governance import start_workflow_run
from app.services.outbox import enqueue_outbox_event
from app.services.outbox_worker import process_pending_outbox_events


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TestM4OutboxWorker(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        self.db = self.SessionLocal()

        self.c1 = Clinic(
            name="Outbox Clinic One",
            license_number="OBX-001",
            issuing_council="Test Council",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        self.c2 = Clinic(
            name="Outbox Clinic Two",
            license_number="OBX-002",
            issuing_council="Test Council",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        self.db.add_all([self.c1, self.c2])
        self.db.flush()

        self.actor = User(
            clinic_id=self.c1.id,
            email="worker-admin@clinic1.test",
            full_name="Worker Admin",
            hashed_password=uuid.uuid4().hex,
            role="clinic_admin",
        )
        self.db.add(self.actor)
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_async_workflow_run_executes_via_outbox_worker(self) -> None:
        run, replayed = start_workflow_run(
            self.db,
            clinic_id=self.c1.id,
            actor_id=self.actor.id,
            workflow_key="exception.triage",
            idempotency_key="async-run-1",
            autonomy_tier="L2",
            async_execution=True,
        )
        self.assertFalse(replayed)
        self.assertEqual(run.status, "queued")
        self.assertIsNone(run.finished_at)

        event = (
            self.db.query(OutboxEvent)
            .filter(
                OutboxEvent.clinic_id == self.c1.id,
                OutboxEvent.event_type == "governance.workflow.execute",
            )
            .one()
        )
        self.assertEqual(event.status, "pending")

        stats = process_pending_outbox_events(self.db, clinic_id=self.c1.id)
        self.assertEqual(stats, {"claimed": 1, "published": 1, "retried": 0, "dead_lettered": 0})

        self.db.refresh(run)
        self.db.refresh(event)
        self.assertEqual(run.status, "succeeded")
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(run.output_json["outcome"], "executed_async_worker")
        self.assertEqual(event.status, "published")
        self.assertIsNotNone(event.processed_at)

        audit_actions = [
            row.action
            for row in self.db.query(AuditLog).filter(AuditLog.clinic_id == self.c1.id).all()
        ]
        self.assertIn("governance.workflow.worker_completed", audit_actions)

    def test_outbox_worker_retries_then_succeeds(self) -> None:
        event = enqueue_outbox_event(
            self.db,
            clinic_id=self.c1.id,
            event_id="retry-evt-1",
            event_type="custom.flaky",
            aggregate_type="workflow_run",
            aggregate_id="1",
            payload={"step": "notify"},
        )
        self.db.commit()

        calls = {"count": 0}

        def flaky_handler(db, ev):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("transient gateway timeout")
            return {"ok": True}

        stats1 = process_pending_outbox_events(
            self.db,
            clinic_id=self.c1.id,
            max_attempts=3,
            base_backoff_seconds=30,
            handlers={"custom.flaky": flaky_handler},
        )
        self.assertEqual(stats1, {"claimed": 1, "published": 0, "retried": 1, "dead_lettered": 0})
        self.db.refresh(event)
        self.assertEqual(event.status, "pending")
        self.assertEqual(event.attempts, 1)
        self.assertIn("transient gateway timeout", event.last_error or "")
        self.assertGreater(event.next_attempt_at, _utc_now())

        # Advance next_attempt_at so the retry is due
        event.next_attempt_at = _utc_now() - timedelta(seconds=1)
        self.db.commit()

        stats2 = process_pending_outbox_events(
            self.db,
            clinic_id=self.c1.id,
            max_attempts=3,
            handlers={"custom.flaky": flaky_handler},
        )
        self.assertEqual(stats2, {"claimed": 1, "published": 1, "retried": 0, "dead_lettered": 0})
        self.db.refresh(event)
        self.assertEqual(event.status, "published")
        self.assertIsNone(event.last_error)

    def test_outbox_worker_dead_letters_and_fails_workflow_run(self) -> None:
        run, _ = start_workflow_run(
            self.db,
            clinic_id=self.c1.id,
            actor_id=self.actor.id,
            workflow_key="exception.triage",
            idempotency_key="dlq-run-1",
            autonomy_tier="L2",
            async_execution=True,
        )
        event = (
            self.db.query(OutboxEvent)
            .filter(
                OutboxEvent.clinic_id == self.c1.id,
                OutboxEvent.event_type == "governance.workflow.execute",
            )
            .one()
        )

        def always_fail(db, ev):
            raise RuntimeError("downstream pms unreachable")

        stats1 = process_pending_outbox_events(
            self.db,
            clinic_id=self.c1.id,
            max_attempts=2,
            base_backoff_seconds=10,
            handlers={"governance.workflow.execute": always_fail},
        )
        self.assertEqual(stats1["retried"], 1)

        self.db.refresh(event)
        event.next_attempt_at = _utc_now() - timedelta(seconds=1)
        self.db.commit()

        stats2 = process_pending_outbox_events(
            self.db,
            clinic_id=self.c1.id,
            max_attempts=2,
            handlers={"governance.workflow.execute": always_fail},
        )
        self.assertEqual(stats2["dead_lettered"], 1)

        self.db.refresh(event)
        self.db.refresh(run)
        self.assertEqual(event.status, "dead_letter")
        self.assertEqual(run.status, "failed")
        self.assertEqual(run.error_code, "OUTBOX_DEAD_LETTER")
        self.assertIn("downstream pms unreachable", run.error_message or "")

    def test_outbox_worker_respects_clinic_id_scoping(self) -> None:
        e1 = enqueue_outbox_event(
            self.db,
            clinic_id=self.c1.id,
            event_id="scope-c1",
            event_type="noop.event",
            aggregate_type="clinic",
            aggregate_id=self.c1.id,
            payload={},
        )
        e2 = enqueue_outbox_event(
            self.db,
            clinic_id=self.c2.id,
            event_id="scope-c2",
            event_type="noop.event",
            aggregate_type="clinic",
            aggregate_id=self.c2.id,
            payload={},
        )
        self.db.commit()

        stats = process_pending_outbox_events(self.db, clinic_id=self.c1.id)
        self.assertEqual(stats["published"], 1)

        self.db.refresh(e1)
        self.db.refresh(e2)
        self.assertEqual(e1.status, "published")
        self.assertEqual(e2.status, "pending")


if __name__ == "__main__":
    unittest.main()
