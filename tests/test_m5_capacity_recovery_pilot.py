"""M5 Verified Pilot: end-to-end Appointment Capacity Recovery loop test."""

import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.connectors import ConnectorConnection
from app.models.models import AuditLog, Clinic, OutboxEvent, User, VerificationStatus


class M5CapacityRecoveryPilotTests(unittest.TestCase):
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
            clinic = Clinic(
                name="GFI Pilot Clinic",
                license_number="PILOT-01",
                issuing_council="Dental Council",
                verification_status=st,
                subscription_status="active",
            )
            db.add(clinic)
            db.flush()

            pw = get_password_hash("StrongPass!123")
            coord = User(
                clinic_id=clinic.id,
                email="coord@gfi.test",
                full_name="Front Desk Lead",
                hashed_password=pw,
                role="CLINIC_ADMIN",
                verification_status=st,
            )
            director = User(
                clinic_id=clinic.id,
                email="director@gfi.test",
                full_name="Clinical Director",
                hashed_password=pw,
                role="CLINIC_ADMIN",
                verification_status=st,
            )
            db.add_all([coord, director])
            db.commit()

            self.clinic_id = clinic.id
            self.h_coord = self._hdr(coord)
            self.h_director = self._hdr(director)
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

    def test_closed_loop_capacity_recovery_with_readback_verification(self):
        conn_resp = self.client.post(
            "/api/v1/connections",
            headers=self.h_coord,
            json={
                "provider": "synthetic_pms",
                "display_name": "Pilot PMS",
                "auth_ref": "synthetic://pilot-pms",
                "source_clinic_id": "PMS-PILOT",
                "config": {"dataset_version": "v1"},
            },
        )
        self.assertEqual(conn_resp.status_code, 201, conn_resp.text)
        conn_id = conn_resp.json()["id"]

        sync_resp = self.client.post(
            "/api/v1/sync/jobs",
            headers={**self.h_coord, "Idempotency-Key": "pilot-sync-1"},
            json={"connection_id": conn_id},
        )
        self.assertEqual(sync_resp.status_code, 201, sync_resp.text)
        self.assertEqual(sync_resp.json()["status"], "succeeded")

        exc_resp = self.client.get("/api/v1/intelligence/exceptions", headers=self.h_coord)
        self.assertEqual(exc_resp.status_code, 200)
        open_slots = [
            e for e in exc_resp.json()["exceptions"] if e["exception_type"] == "open_chair_slot"
        ]
        self.assertEqual(len(open_slots), 1)
        slot_appt_id = open_slots[0]["entity_id"]

        pol = self.client.post(
            "/api/v1/policies/evaluate",
            headers=self.h_coord,
            json={"action_type": "recall.dispatch", "autonomy_tier": "L3"},
        )
        self.assertEqual(pol.status_code, 200)
        self.assertTrue(pol.json()["decision"]["approval_required"])

        appr = self.client.post(
            "/api/v1/approvals",
            headers=self.h_coord,
            json={
                "action_type": "recall.dispatch",
                "target_entity_type": "appointment",
                "target_entity_id": slot_appt_id,
                "idempotency_key": "pilot-appr-1",
                "rationale": "Fill cancelled chair slot from waitlist",
            },
        )
        self.assertEqual(appr.status_code, 201)
        appr_id = appr.json()["id"]

        self.assertEqual(
            self.client.post(
                f"/api/v1/approvals/{appr_id}/decision",
                headers=self.h_coord,
                json={"decision": "approve"},
            ).status_code,
            409,
        )
        dec = self.client.post(
            f"/api/v1/approvals/{appr_id}/decision",
            headers=self.h_director,
            json={"decision": "approve", "decision_note": "Approved recall outreach"},
        )
        self.assertEqual(dec.status_code, 200)
        self.assertEqual(dec.json()["status"], "approved")

        run1 = self.client.post(
            "/api/v1/workflows/runs",
            headers=self.h_coord,
            json={
                "workflow_key": "recall.dispatch",
                "idempotency_key": "pilot-wf-1",
                "autonomy_tier": "L3",
                "approval_request_id": appr_id,
                "connection_id": conn_id,
                "input_payload": {"appointment_id": slot_appt_id},
            },
        )
        self.assertEqual(run1.status_code, 201)
        self.assertEqual(run1.json()["status"], "succeeded")
        run_id = run1.json()["id"]

        run_replay = self.client.post(
            "/api/v1/workflows/runs",
            headers=self.h_coord,
            json={
                "workflow_key": "recall.dispatch",
                "idempotency_key": "pilot-wf-1",
                "autonomy_tier": "L3",
                "approval_request_id": appr_id,
                "connection_id": conn_id,
                "input_payload": {"appointment_id": slot_appt_id},
            },
        )
        self.assertTrue(run_replay.json()["replayed"])

        ver_mismatch = self.client.post(
            f"/api/v1/actions/{run_id}/verify",
            headers=self.h_director,
            json={
                "connection_id": conn_id,
                "entity_type": "appointment",
                "external_id": "PMS-PILOT-APT-101",
                "expected_status": "Confirmed",
            },
        )
        self.assertEqual(ver_mismatch.status_code, 200)
        self.assertEqual(ver_mismatch.json()["observed_status"], "Scheduled")
        self.assertFalse(ver_mismatch.json()["verified"])

        db = self.Session()
        try:
            conn_row = db.query(ConnectorConnection).filter(ConnectorConnection.id == conn_id).one()
            conn_row.config_json = {"dataset_version": "v2"}
            db.commit()
        finally:
            db.close()

        ver_ok = self.client.post(
            f"/api/v1/actions/{run_id}/verify",
            headers=self.h_director,
            json={
                "connection_id": conn_id,
                "entity_type": "appointment",
                "external_id": "PMS-PILOT-APT-101",
                "expected_status": "Confirmed",
            },
        )
        self.assertEqual(ver_ok.status_code, 200)
        self.assertEqual(ver_ok.json()["observed_status"], "Confirmed")
        self.assertTrue(ver_ok.json()["verified"])

        db = self.Session()
        try:
            audit_actions = {
                a.action for a in db.query(AuditLog).filter(AuditLog.clinic_id == self.clinic_id).all()
            }
            self.assertIn("governance.action.verified", audit_actions)
            outbox_rows = db.query(OutboxEvent).filter(OutboxEvent.clinic_id == self.clinic_id).all()
            self.assertTrue(any(e.event_type == "governance.workflow.recorded" for e in outbox_rows))
        finally:
            db.close()
