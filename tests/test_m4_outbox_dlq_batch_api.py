"""Tests for M4 clinic-scoped bulk dead-letter outbox replay API."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.main import app
from app.models.governance import WorkflowRun
from app.models.models import AuditLog, Clinic, OutboxEvent, User, VerificationStatus
from app.services.outbox_worker import process_pending_outbox_events


class TestM4OutboxDLQBatchAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)

        def _override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_get_db
        self.client = TestClient(app)

        db = self.SessionLocal()
        try:
            c1 = Clinic(
                name="DLQ Batch Clinic One",
                license_number="DLQB-001",
                issuing_council="Test Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            c2 = Clinic(
                name="DLQ Batch Clinic Two",
                license_number="DLQB-002",
                issuing_council="Test Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            db.add_all([c1, c2])
            db.flush()

            u1 = User(
                clinic_id=c1.id,
                email="dlq-batch-admin1@clinic1.test",
                full_name="DLQ Batch Admin One",
                hashed_password=uuid.uuid4().hex,
                role="CLINIC_ADMIN",
                verification_status=VerificationStatus.VERIFIED,
            )
            u2 = User(
                clinic_id=c2.id,
                email="dlq-batch-admin2@clinic2.test",
                full_name="DLQ Batch Admin Two",
                hashed_password=uuid.uuid4().hex,
                role="CLINIC_ADMIN",
                verification_status=VerificationStatus.VERIFIED,
            )
            db.add_all([u1, u2])
            db.commit()
            self.c1_id = c1.id
            self.c2_id = c2.id
            self.u1_id = u1.id
            self.u2_id = u2.id
        finally:
            db.close()

        t1 = create_access_token(
            {
                "sub": "dlq-batch-admin1@clinic1.test",
                "user_id": self.u1_id,
                "clinic_id": self.c1_id,
                "role": "CLINIC_ADMIN",
            }
        )
        t2 = create_access_token(
            {
                "sub": "dlq-batch-admin2@clinic2.test",
                "user_id": self.u2_id,
                "clinic_id": self.c2_id,
                "role": "CLINIC_ADMIN",
            }
        )
        self.h1 = {"Authorization": f"Bearer {t1}"}
        self.h2 = {"Authorization": f"Bearer {t2}"}

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_bulk_replay_clinic_isolation_audit_and_workflow_reset(self) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db = self.SessionLocal()
        try:
            r1 = WorkflowRun(
                clinic_id=self.c1_id,
                workflow_key="recall.dispatch",
                idempotency_key="wf-c1-1",
                status="failed",
                autonomy_tier="L3",
                error_code="OUTBOX_DEAD_LETTER",
                error_message="boom 1",
                finished_at=now - timedelta(minutes=5),
            )
            r2 = WorkflowRun(
                clinic_id=self.c2_id,
                workflow_key="recall.dispatch",
                idempotency_key="wf-c2-1",
                status="failed",
                autonomy_tier="L3",
                error_code="OUTBOX_DEAD_LETTER",
                error_message="boom 2",
                finished_at=now - timedelta(minutes=5),
            )
            db.add_all([r1, r2])
            db.flush()

            db.add_all(
                [
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-c1-dlq-wf",
                        aggregate_type="workflow_run",
                        aggregate_id=str(r1.id),
                        event_type="governance.workflow.execute",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        last_error="boom 1",
                        created_at=now - timedelta(minutes=10),
                        processed_at=now - timedelta(minutes=5),
                        next_attempt_at=now - timedelta(minutes=5),
                    ),
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-c1-pending",
                        aggregate_type="workflow_run",
                        aggregate_id="999",
                        event_type="governance.workflow.execute",
                        payload={},
                        status="pending",
                        attempts=1,
                        created_at=now - timedelta(minutes=2),
                        next_attempt_at=now + timedelta(minutes=2),
                    ),
                    OutboxEvent(
                        clinic_id=self.c2_id,
                        event_id="ev-c2-dlq-wf",
                        aggregate_type="workflow_run",
                        aggregate_id=str(r2.id),
                        event_type="governance.workflow.execute",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        last_error="boom 2",
                        created_at=now - timedelta(minutes=10),
                        processed_at=now - timedelta(minutes=5),
                        next_attempt_at=now - timedelta(minutes=5),
                    ),
                ]
            )
            db.commit()
            r1_id, r2_id = r1.id, r2.id
        finally:
            db.close()

        resp = self.client.post(
            "/api/v1/governance/outbox/dead-letters/replay-all",
            headers=self.h1,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(
            resp.json(),
            {"replayed_count": 1, "event_ids": ["ev-c1-dlq-wf"]},
        )

        db = self.SessionLocal()
        try:
            ev1 = db.query(OutboxEvent).filter_by(event_id="ev-c1-dlq-wf").one()
            self.assertEqual(ev1.status, "pending")
            self.assertEqual(ev1.attempts, 0)
            self.assertIsNone(ev1.last_error)
            self.assertIsNone(ev1.processed_at)

            ev_pending = db.query(OutboxEvent).filter_by(event_id="ev-c1-pending").one()
            self.assertEqual(ev_pending.status, "pending")
            self.assertEqual(ev_pending.attempts, 1)

            ev2 = db.query(OutboxEvent).filter_by(event_id="ev-c2-dlq-wf").one()
            self.assertEqual(ev2.status, "dead_letter")
            self.assertEqual(ev2.attempts, 3)

            run1 = db.query(WorkflowRun).filter_by(id=r1_id).one()
            self.assertEqual(run1.status, "queued")
            self.assertIsNone(run1.error_code)
            self.assertIsNone(run1.error_message)
            self.assertIsNone(run1.finished_at)

            run2 = db.query(WorkflowRun).filter_by(id=r2_id).one()
            self.assertEqual(run2.status, "failed")

            audits = (
                db.query(AuditLog)
                .filter(AuditLog.action == "governance.outbox.bulk_replayed")
                .all()
            )
            self.assertEqual(len(audits), 1)
            audit = audits[0]
            self.assertEqual(audit.clinic_id, self.c1_id)
            self.assertEqual(audit.actor_id, self.u1_id)
            self.assertEqual(audit.entity_type, "outbox_event")
            self.assertIsNone(audit.entity_id)
            meta = json.loads(audit.metadata_json)
            self.assertEqual(
                meta,
                {
                    "event_ids": ["ev-c1-dlq-wf"],
                    "event_type": None,
                    "replayed_count": 1,
                },
            )
        finally:
            db.close()

        # Replaying again when empty returns 0 and emits no extra audit row
        empty_resp = self.client.post(
            "/api/v1/governance/outbox/dead-letters/replay-all",
            headers=self.h1,
        )
        self.assertEqual(empty_resp.status_code, 200, empty_resp.text)
        self.assertEqual(empty_resp.json(), {"replayed_count": 0, "event_ids": []})

        db = self.SessionLocal()
        try:
            audit_count = (
                db.query(AuditLog)
                .filter(AuditLog.action == "governance.outbox.bulk_replayed")
                .count()
            )
            self.assertEqual(audit_count, 1)
        finally:
            db.close()

    def test_event_type_filter_limit_cap_and_oldest_first_ordering(self) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db = self.SessionLocal()
        try:
            db.add_all(
                [
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-alpha-1",
                        aggregate_type="custom",
                        aggregate_id="1",
                        event_type="billing.sync",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        created_at=now - timedelta(minutes=30),
                        next_attempt_at=now - timedelta(minutes=30),
                    ),
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-other",
                        aggregate_type="custom",
                        aggregate_id="2",
                        event_type="recall.notify",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        created_at=now - timedelta(minutes=25),
                        next_attempt_at=now - timedelta(minutes=25),
                    ),
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-alpha-2",
                        aggregate_type="custom",
                        aggregate_id="3",
                        event_type="billing.sync",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        created_at=now - timedelta(minutes=20),
                        next_attempt_at=now - timedelta(minutes=20),
                    ),
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-alpha-3",
                        aggregate_type="custom",
                        aggregate_id="4",
                        event_type="billing.sync",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        created_at=now - timedelta(minutes=10),
                        next_attempt_at=now - timedelta(minutes=10),
                    ),
                ]
            )
            db.commit()
        finally:
            db.close()

        # Test query params with limit=1
        resp_q = self.client.post(
            "/api/v1/governance/outbox/dead-letters/replay-all?event_type=billing.sync&limit=1",
            headers=self.h1,
        )
        self.assertEqual(resp_q.status_code, 200, resp_q.text)
        self.assertEqual(
            resp_q.json(),
            {"replayed_count": 1, "event_ids": ["ev-alpha-1"]},
        )

        # Test JSON body with limit=1 -> should get next oldest billing.sync
        resp_b = self.client.post(
            "/api/v1/governance/outbox/dead-letters/replay-all",
            headers=self.h1,
            json={"event_type": "billing.sync", "limit": 1},
        )
        self.assertEqual(resp_b.status_code, 200, resp_b.text)
        self.assertEqual(
            resp_b.json(),
            {"replayed_count": 1, "event_ids": ["ev-alpha-2"]},
        )

        # Validation error for out-of-range limit
        bad_resp = self.client.post(
            "/api/v1/governance/outbox/dead-letters/replay-all",
            headers=self.h1,
            json={"limit": 201},
        )
        self.assertEqual(bad_resp.status_code, 422)

        db = self.SessionLocal()
        try:
            remaining = {
                ev.event_id: ev.status
                for ev in db.query(OutboxEvent).filter_by(clinic_id=self.c1_id).all()
            }
            self.assertEqual(
                remaining,
                {
                    "ev-alpha-1": "pending",
                    "ev-alpha-2": "pending",
                    "ev-alpha-3": "dead_letter",
                    "ev-other": "dead_letter",
                },
            )
            audit = (
                db.query(AuditLog)
                .filter(AuditLog.action == "governance.outbox.bulk_replayed")
                .order_by(AuditLog.id.desc())
                .first()
            )
            self.assertIsNotNone(audit)
            self.assertEqual(json.loads(audit.metadata_json)["event_type"], "billing.sync")
        finally:
            db.close()

    def test_end_to_end_worker_reexecution_after_bulk_replay(self) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db = self.SessionLocal()
        try:
            r1 = WorkflowRun(
                clinic_id=self.c1_id,
                workflow_key="claim.followup",
                idempotency_key="wf-e2e-1",
                status="failed",
                autonomy_tier="L3",
                error_code="OUTBOX_DEAD_LETTER",
                error_message="transient outage",
                finished_at=now - timedelta(minutes=3),
            )
            r2 = WorkflowRun(
                clinic_id=self.c1_id,
                workflow_key="claim.followup",
                idempotency_key="wf-e2e-2",
                status="failed",
                autonomy_tier="L3",
                error_code="OUTBOX_DEAD_LETTER",
                error_message="transient outage",
                finished_at=now - timedelta(minutes=2),
            )
            db.add_all([r1, r2])
            db.flush()

            db.add_all(
                [
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-e2e-1",
                        aggregate_type="workflow_run",
                        aggregate_id=str(r1.id),
                        event_type="governance.workflow.execute",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        last_error="transient outage",
                        created_at=now - timedelta(minutes=4),
                        next_attempt_at=now - timedelta(minutes=3),
                    ),
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-e2e-2",
                        aggregate_type="workflow_run",
                        aggregate_id=str(r2.id),
                        event_type="governance.workflow.execute",
                        payload={},
                        status="dead_letter",
                        attempts=3,
                        last_error="transient outage",
                        created_at=now - timedelta(minutes=3),
                        next_attempt_at=now - timedelta(minutes=2),
                    ),
                ]
            )
            db.commit()
            r1_id, r2_id = r1.id, r2.id
        finally:
            db.close()

        replay_resp = self.client.post(
            "/api/v1/governance/outbox/dead-letters/replay-all",
            headers=self.h1,
            json={"event_type": "governance.workflow.execute", "limit": 10},
        )
        self.assertEqual(replay_resp.status_code, 200, replay_resp.text)
        self.assertEqual(
            replay_resp.json(),
            {"replayed_count": 2, "event_ids": ["ev-e2e-1", "ev-e2e-2"]},
        )

        db = self.SessionLocal()
        try:
            stats = process_pending_outbox_events(db, clinic_id=self.c1_id, batch_size=10)
            self.assertEqual(stats["claimed"], 2)
            self.assertEqual(stats["published"], 2)
            self.assertEqual(stats["dead_lettered"], 0)

            for ev_id in ("ev-e2e-1", "ev-e2e-2"):
                ev = db.query(OutboxEvent).filter_by(event_id=ev_id).one()
                self.assertEqual(ev.status, "published")
                self.assertIsNotNone(ev.processed_at)
                self.assertIsNone(ev.last_error)

            for run_id in (r1_id, r2_id):
                run = db.query(WorkflowRun).filter_by(id=run_id).one()
                self.assertEqual(run.status, "succeeded")
                self.assertEqual(
                    (run.output_json or {}).get("outcome"), "executed_async_worker"
                )
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
