"""Tests for M4 outbox dead-letter observability and replay API."""
from __future__ import annotations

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
from app.services.governance import start_workflow_run
from app.services.outbox_worker import process_pending_outbox_events


class TestM4OutboxDLQAPI(unittest.TestCase):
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
            self.c1 = Clinic(
                name="DLQ Clinic One",
                license_number="DLQ-001",
                issuing_council="Test Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            self.c2 = Clinic(
                name="DLQ Clinic Two",
                license_number="DLQ-002",
                issuing_council="Test Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            db.add_all([self.c1, self.c2])
            db.flush()

            self.u1 = User(
                clinic_id=self.c1.id,
                email="dlq-admin1@clinic1.test",
                full_name="DLQ Admin One",
                hashed_password=uuid.uuid4().hex,
                role="CLINIC_ADMIN",
                verification_status=VerificationStatus.VERIFIED,
            )
            self.u2 = User(
                clinic_id=self.c2.id,
                email="dlq-admin2@clinic2.test",
                full_name="DLQ Admin Two",
                hashed_password=uuid.uuid4().hex,
                role="CLINIC_ADMIN",
                verification_status=VerificationStatus.VERIFIED,
            )
            db.add_all([self.u1, self.u2])
            db.commit()

            self.c1_id = self.c1.id
            self.c2_id = self.c2.id
            self.u1_id = self.u1.id
            self.u2_id = self.u2.id
        finally:
            db.close()

        t1 = create_access_token(
            {
                "sub": "dlq-admin1@clinic1.test",
                "user_id": self.u1_id,
                "clinic_id": self.c1_id,
                "role": "CLINIC_ADMIN",
            }
        )
        t2 = create_access_token(
            {
                "sub": "dlq-admin2@clinic2.test",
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

    def _create_dead_letter_run(self, clinic_id: int, actor_id: int, key: str) -> tuple[int, str]:
        db = self.SessionLocal()
        try:
            run, _ = start_workflow_run(
                db,
                clinic_id=clinic_id,
                actor_id=actor_id,
                workflow_key="exception.triage",
                idempotency_key=key,
                autonomy_tier="L2",
                async_execution=True,
            )

            def always_fail(_db, _ev):
                raise RuntimeError("pms connector offline")

            stats = process_pending_outbox_events(
                db,
                clinic_id=clinic_id,
                max_attempts=1,
                handlers={"governance.workflow.execute": always_fail},
            )
            self.assertEqual(stats["dead_lettered"], 1)

            event = (
                db.query(OutboxEvent)
                .filter(
                    OutboxEvent.clinic_id == clinic_id,
                    OutboxEvent.status == "dead_letter",
                )
                .order_by(OutboxEvent.id.desc())
                .first()
            )
            self.assertIsNotNone(event)
            return run.id, event.event_id
        finally:
            db.close()

    def test_list_and_replay_dead_letter_with_tenant_isolation(self) -> None:
        run1_id, ev1_id = self._create_dead_letter_run(self.c1_id, self.u1_id, "dlq-api-1")
        _run2_id, ev2_id = self._create_dead_letter_run(self.c2_id, self.u2_id, "dlq-api-2")

        # Clinic 1 only sees its own dead letter
        list_resp = self.client.get("/api/v1/governance/outbox/dead-letters", headers=self.h1)
        self.assertEqual(list_resp.status_code, 200, list_resp.text)
        rows = list_resp.json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event_id"], ev1_id)
        self.assertEqual(rows[0]["status"], "dead_letter")

        # Clinic 1 cannot replay Clinic 2's event (404)
        cross_resp = self.client.post(
            f"/api/v1/governance/outbox/{ev2_id}/replay",
            headers=self.h1,
        )
        self.assertEqual(cross_resp.status_code, 404)

        # Clinic 1 replays its own event -> reset to pending & workflow_run reset to queued
        replay_resp = self.client.post(
            f"/api/v1/governance/outbox/{ev1_id}/replay",
            headers=self.h1,
        )
        self.assertEqual(replay_resp.status_code, 200, replay_resp.text)
        body = replay_resp.json()
        self.assertEqual(body["status"], "pending")
        self.assertEqual(body["attempts"], 0)
        self.assertIsNone(body["last_error"])

        # Replaying again while pending returns 409 Conflict
        dup_resp = self.client.post(
            f"/api/v1/governance/outbox/{ev1_id}/replay",
            headers=self.h1,
        )
        self.assertEqual(dup_resp.status_code, 409)

        # Worker now processes the replayed event cleanly
        db = self.SessionLocal()
        try:
            run = db.query(WorkflowRun).filter(WorkflowRun.id == run1_id).one()
            self.assertEqual(run.status, "queued")

            stats = process_pending_outbox_events(db, clinic_id=self.c1_id)
            self.assertEqual(stats["published"], 1)

            db.refresh(run)
            self.assertEqual(run.status, "succeeded")

            audit_actions = [
                a.action
                for a in db.query(AuditLog).filter(AuditLog.clinic_id == self.c1_id).all()
            ]
            self.assertIn("governance.outbox.replayed", audit_actions)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
