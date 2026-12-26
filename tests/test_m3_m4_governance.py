"""M3/M4 governance, policy evaluation, approvals, exceptions, and verification tests."""

from datetime import datetime, timedelta, timezone
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.governance import ApprovalRequest
from app.models.models import Appointment, Clinic, Patient, User, VerificationStatus


class M3M4GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autoflush=False, bind=self.engine)

        def _db():
            s = self.Session()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _db
        self.client = TestClient(app)

        db = self.Session()
        try:
            st = VerificationStatus.VERIFIED
            ca = Clinic(name="Clinic A", license_number="LA", verification_status=st, subscription_status="active")
            cb = Clinic(name="Clinic B", license_number="LB", verification_status=st, subscription_status="active")
            db.add_all([ca, cb])
            db.flush()

            pw = get_password_hash("StrongPass!123")
            admin_a1 = User(clinic_id=ca.id, email="a1@gfi.test", full_name="Admin A1", hashed_password=pw, role="CLINIC_ADMIN", verification_status=st)
            admin_a2 = User(clinic_id=ca.id, email="a2@gfi.test", full_name="Admin A2", hashed_password=pw, role="CLINIC_ADMIN", verification_status=st)
            admin_b = User(clinic_id=cb.id, email="b1@gfi.test", full_name="Admin B1", hashed_password=pw, role="CLINIC_ADMIN", verification_status=st)
            db.add_all([admin_a1, admin_a2, admin_b])
            db.flush()

            pat = Patient(clinic_id=ca.id, name="Pat A", age=30, gender="Female", phone="+971500000001")
            db.add(pat)
            db.flush()
            db.add(
                Appointment(
                    clinic_id=ca.id,
                    patient_id=pat.id,
                    doctor_name="Dr. Rao",
                    appointment_time=datetime(2026, 12, 28, 10, 0),
                    status="Cancelled",
                    notes="Open slot",
                )
            )
            db.commit()

            self.ca_id = ca.id
            self.cb_id = cb.id
            self.admin_a1_id = admin_a1.id
            self.h_a1 = self._hdr(admin_a1)
            self.h_a2 = self._hdr(admin_a2)
            self.h_b = self._hdr(admin_b)
        finally:
            db.close()

    def tearDown(self):
        app.dependency_overrides.clear()
        self.client.close()
        self.engine.dispose()

    @staticmethod
    def _hdr(user: User) -> dict[str, str]:
        tok = create_access_token(
            {
                "sub": user.email,
                "user_id": user.id,
                "clinic_id": user.clinic_id,
                "role": user.role,
            }
        )
        return {"Authorization": f"Bearer {tok}"}

    def test_policy_approval_separation_of_duties_and_workflow_verification(self):
        ev = self.client.post(
            "/api/v1/policies/evaluate",
            headers=self.h_a1,
            json={"action_type": "recall.dispatch", "autonomy_tier": "L3"},
        )
        self.assertEqual(ev.status_code, 200)
        self.assertEqual(ev.json()["decision"]["decision"], "require_approval")

        # Open chair slot exception detected for Clinic A only
        exc = self.client.get("/api/v1/intelligence/exceptions", headers=self.h_a1)
        self.assertEqual(exc.status_code, 200)
        self.assertEqual(exc.json()["count"], 1)
        self.assertEqual(exc.json()["exceptions"][0]["exception_type"], "open_chair_slot")
        self.assertEqual(
            self.client.get("/api/v1/intelligence/exceptions", headers=self.h_b).json()["count"],
            0,
        )

        # Create approval request
        appr = self.client.post(
            "/api/v1/approvals",
            headers=self.h_a1,
            json={
                "action_type": "recall.dispatch",
                "target_entity_type": "appointment",
                "target_entity_id": "1",
                "idempotency_key": "appr-key-1",
                "rationale": "Recover cancelled chair slot",
            },
        )
        self.assertEqual(appr.status_code, 201)
        appr_id = appr.json()["id"]

        # Self-approval rejected (separation of duties)
        self_dec = self.client.post(
            f"/api/v1/approvals/{appr_id}/decision",
            headers=self.h_a1,
            json={"decision": "approve"},
        )
        self.assertEqual(self_dec.status_code, 409)

        # Second admin approves
        ok_dec = self.client.post(
            f"/api/v1/approvals/{appr_id}/decision",
            headers=self.h_a2,
            json={"decision": "approve", "decision_note": "Verified slot"},
        )
        self.assertEqual(ok_dec.status_code, 200)
        self.assertEqual(ok_dec.json()["status"], "approved")

        # Workflow run with approval succeeds and replays idempotently
        run1 = self.client.post(
            "/api/v1/workflows/runs",
            headers=self.h_a1,
            json={
                "workflow_key": "recall.dispatch",
                "idempotency_key": "wf-key-1",
                "autonomy_tier": "L3",
                "approval_request_id": appr_id,
            },
        )
        self.assertEqual(run1.status_code, 201)
        self.assertEqual(run1.json()["status"], "succeeded")
        run_id = run1.json()["id"]

        replay = self.client.post(
            "/api/v1/workflows/runs",
            headers=self.h_a1,
            json={
                "workflow_key": "recall.dispatch",
                "idempotency_key": "wf-key-1",
                "autonomy_tier": "L3",
                "approval_request_id": appr_id,
            },
        )
        self.assertTrue(replay.json()["replayed"])

        # Cross-tenant approval lookup denied
        self.assertEqual(self.client.get("/api/v1/approvals", headers=self.h_b).json(), [])

        # Action verification endpoint records read-back evidence
        ver = self.client.post(
            f"/api/v1/actions/{run_id}/verify",
            headers=self.h_a1,
            json={"entity_type": "appointment", "external_id": "EXT-101", "expected_status": "Confirmed"},
        )
        self.assertEqual(ver.status_code, 200)
        self.assertFalse(ver.json()["verified"])

    def test_expired_approval_rejected(self):
        db = self.Session()
        try:
            req = ApprovalRequest(
                clinic_id=self.ca_id,
                action_type="appointment.cancel",
                risk_level="high",
                target_entity_type="appointment",
                target_entity_id="9",
                idempotency_key="exp-1",
                requested_by_user_id=self.admin_a1_id,
                status="pending",
                expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5),
            )
            db.add(req)
            db.commit()
            req_id = req.id
        finally:
            db.close()

        resp = self.client.post(
            f"/api/v1/approvals/{req_id}/decision",
            headers=self.h_a2,
            json={"decision": "approve"},
        )
        self.assertEqual(resp.status_code, 409)
