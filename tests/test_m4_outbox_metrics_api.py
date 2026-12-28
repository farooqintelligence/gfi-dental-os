"""Tests for M4 clinic-scoped outbox lag and queue depth metrics API."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.main import app
from app.models.models import Clinic, OutboxEvent, User, VerificationStatus


class TestM4OutboxMetricsAPI(unittest.TestCase):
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
                name="Metrics Clinic One",
                license_number="MET-001",
                issuing_council="Test Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            c2 = Clinic(
                name="Metrics Clinic Two",
                license_number="MET-002",
                issuing_council="Test Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            db.add_all([c1, c2])
            db.flush()

            u1 = User(
                clinic_id=c1.id,
                email="metrics-admin1@clinic1.test",
                full_name="Metrics Admin One",
                hashed_password=uuid.uuid4().hex,
                role="CLINIC_ADMIN",
                verification_status=VerificationStatus.VERIFIED,
            )
            u2 = User(
                clinic_id=c2.id,
                email="metrics-admin2@clinic2.test",
                full_name="Metrics Admin Two",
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
                "sub": "metrics-admin1@clinic1.test",
                "user_id": self.u1_id,
                "clinic_id": self.c1_id,
                "role": "CLINIC_ADMIN",
            }
        )
        t2 = create_access_token(
            {
                "sub": "metrics-admin2@clinic2.test",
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

    def test_empty_and_populated_metrics_with_tenant_isolation(self) -> None:
        empty_resp = self.client.get("/api/v1/governance/outbox/metrics", headers=self.h1)
        self.assertEqual(empty_resp.status_code, 200, empty_resp.text)
        self.assertEqual(
            empty_resp.json(),
            {
                "pending_count": 0,
                "due_pending_count": 0,
                "processing_count": 0,
                "published_count": 0,
                "failed_count": 0,
                "dead_letter_count": 0,
                "total_count": 0,
                "oldest_pending_age_seconds": None,
            },
        )

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db = self.SessionLocal()
        try:
            db.add_all(
                [
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-c1-pending-due",
                        aggregate_type="workflow_run",
                        aggregate_id="1",
                        event_type="governance.workflow.execute",
                        payload={},
                        status="pending",
                        created_at=now - timedelta(seconds=120),
                        next_attempt_at=now - timedelta(seconds=10),
                    ),
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-c1-pending-future",
                        aggregate_type="workflow_run",
                        aggregate_id="2",
                        event_type="governance.workflow.execute",
                        payload={},
                        status="pending",
                        created_at=now - timedelta(seconds=30),
                        next_attempt_at=now + timedelta(seconds=300),
                    ),
                    OutboxEvent(
                        clinic_id=self.c1_id,
                        event_id="ev-c1-dlq",
                        aggregate_type="workflow_run",
                        aggregate_id="3",
                        event_type="governance.workflow.execute",
                        payload={},
                        status="dead_letter",
                        created_at=now - timedelta(seconds=60),
                        next_attempt_at=now,
                    ),
                    OutboxEvent(
                        clinic_id=self.c2_id,
                        event_id="ev-c2-pending",
                        aggregate_type="workflow_run",
                        aggregate_id="4",
                        event_type="governance.workflow.execute",
                        payload={},
                        status="pending",
                        created_at=now - timedelta(seconds=600),
                        next_attempt_at=now - timedelta(seconds=60),
                    ),
                ]
            )
            db.commit()
        finally:
            db.close()

        c1_resp = self.client.get("/api/v1/governance/outbox/metrics", headers=self.h1)
        self.assertEqual(c1_resp.status_code, 200, c1_resp.text)
        c1_data = c1_resp.json()
        self.assertEqual(c1_data["pending_count"], 2)
        self.assertEqual(c1_data["due_pending_count"], 1)
        self.assertEqual(c1_data["dead_letter_count"], 1)
        self.assertEqual(c1_data["total_count"], 3)
        self.assertIsNotNone(c1_data["oldest_pending_age_seconds"])
        self.assertGreaterEqual(c1_data["oldest_pending_age_seconds"], 115.0)
        self.assertLess(c1_data["oldest_pending_age_seconds"], 300.0)

        c2_resp = self.client.get("/api/v1/governance/outbox/metrics", headers=self.h2)
        self.assertEqual(c2_resp.status_code, 200, c2_resp.text)
        c2_data = c2_resp.json()
        self.assertEqual(c2_data["pending_count"], 1)
        self.assertEqual(c2_data["due_pending_count"], 1)
        self.assertEqual(c2_data["total_count"], 1)
        self.assertGreaterEqual(c2_data["oldest_pending_age_seconds"], 595.0)


if __name__ == "__main__":
    unittest.main()
