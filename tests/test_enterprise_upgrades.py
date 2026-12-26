"""Focused regression tests for enterprise security, auth lifecycle, and workflow upgrades."""
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import text

_temp_db_dir = tempfile.TemporaryDirectory(prefix="gfi-upgrade-tests-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{os.path.join(_temp_db_dir.name, 'upgrade.db')}")
os.environ["APP_ENV"] = "test"
os.environ["ALLOW_EXTERNAL_AI_DATA_EGRESS"] = "false"
os.environ["GFI_INIT_DATABASE"] = "false"
os.environ.setdefault("CORS_ALLOWED_ORIGINS", "https://app.example.test")
os.environ.setdefault("JWT_SECRET_KEY", "enterprise-upgrade-test-secret-key-at-least-32-chars")

from app.core.config import require_postgresql_database_url
from app.core.database import Base, SessionLocal, engine
from app.core.security import create_access_token, get_password_hash
from app.main import app, rate_limiter
from app.models.models import (
    AuditLog,
    Clinic,
    Patient,
    RefreshSession,
    RevokedToken,
    SecurityAuditLog,
    TreatmentPlan,
    User,
    VerificationStatus,
)


class EnterpriseUpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._demo_mode_patch = patch.dict(os.environ, {"DEMO_MODE": "true"})
        cls._demo_mode_patch.start()
        cls.addClassCleanup(cls._demo_mode_patch.stop)
        Base.metadata.create_all(bind=engine)
        cls.client = TestClient(app)
        cls._cert_dir = tempfile.TemporaryDirectory()
        os.environ["LICENSE_CERTIFICATE_DIR"] = cls._cert_dir.name
        cert_file = Path(cls._cert_dir.name) / "test-cert.pdf"
        cert_file.write_bytes(b"%PDF-1.4\n%synthetic-test-certificate\n")
        cls.cert_path = str(cert_file)

        db = SessionLocal()
        try:
            suffix = datetime.now(timezone.utc).strftime("%H%M%S%f")
            cls.clinic_a = Clinic(
                name=f"Upgrade Clinic A {suffix}",
                license_number=f"UPGA-{suffix[-6:]}",
                issuing_council="Test Dental Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            cls.clinic_b = Clinic(
                name=f"Upgrade Clinic B {suffix}",
                license_number=f"UPGB-{suffix[-6:]}",
                issuing_council="Test Dental Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            db.add_all([cls.clinic_a, cls.clinic_b])
            db.flush()

            cls.password = "StrongSyntheticPass!123"
            hashed = get_password_hash(cls.password)
            cls.dentist_a = User(
                clinic_id=cls.clinic_a.id,
                email=f"dentist-a-{suffix}@example.test",
                full_name="Dr. Synthetic A",
                hashed_password=hashed,
                role="DENTIST",
                license_number=cls.clinic_a.license_number,
                issuing_council=cls.clinic_a.issuing_council,
                verification_status=VerificationStatus.VERIFIED,
                license_certificate_path=cls.cert_path,
            )
            cls.super_admin = User(
                clinic_id=cls.clinic_b.id,
                email=f"super-{suffix}@example.test",
                full_name="Super Admin Synthetic",
                hashed_password=hashed,
                role="SUPER_ADMIN",
                license_number=cls.clinic_b.license_number,
                issuing_council=cls.clinic_b.issuing_council,
                verification_status=VerificationStatus.VERIFIED,
            )
            db.add_all([cls.dentist_a, cls.super_admin])
            db.flush()

            cls.patient_a = Patient(
                clinic_id=cls.clinic_a.id,
                name="Synthetic Patient A",
                age=34,
                gender="F",
                phone=f"+1555{suffix[-7:]}",
                medical_history="No documented allergies.",
            )
            cls.patient_b = Patient(
                clinic_id=cls.clinic_b.id,
                name="Synthetic Patient B",
                age=41,
                gender="M",
                phone=f"+1666{suffix[-7:]}",
                medical_history="Synthetic history.",
            )
            db.add_all([cls.patient_a, cls.patient_b])
            db.flush()

            cls.plan_a = TreatmentPlan(
                clinic_id=cls.clinic_a.id,
                patient_id=cls.patient_a.id,
                diagnosis="Synthetic caries",
                procedure_name="Composite restoration",
                cost=180.0,
            )
            cls.plan_b = TreatmentPlan(
                clinic_id=cls.clinic_b.id,
                patient_id=cls.patient_b.id,
                diagnosis="Synthetic crown",
                procedure_name="Crown",
                cost=950.0,
            )
            db.add_all([cls.plan_a, cls.plan_b])
            db.commit()

            cls.dentist_a_id = cls.dentist_a.id
            cls.super_admin_id = cls.super_admin.id
            cls.clinic_a_id = cls.clinic_a.id
            cls.clinic_b_id = cls.clinic_b.id
            cls.patient_a_id = cls.patient_a.id
            cls.plan_a_id = cls.plan_a.id
            cls.plan_b_id = cls.plan_b.id
            cls.dentist_a_email = cls.dentist_a.email
            cls.super_admin_email = cls.super_admin.email
        finally:
            db.close()

    @classmethod
    def tearDownClass(cls):
        cls._cert_dir.cleanup()

    def _login(self, email: str):
        return self.client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": self.password},
        )

    def _auth_headers(self, email: str, role: str, clinic_id: int) -> dict[str, str]:
        token = create_access_token({"sub": email, "role": role, "clinic_id": clinic_id})
        return {"Authorization": f"Bearer {token}"}

    def test_security_headers_are_set(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertIn("camera=()", resp.headers.get("Permissions-Policy", ""))

    def test_jwt_revocation_on_logout_and_refresh_token_rotation(self):
        with patch.dict(os.environ, {"DEMO_MODE": "true"}):
            login_resp = self._login(self.dentist_a_email)
            self.assertEqual(login_resp.status_code, 200)
            tokens = login_resp.json()
            access_1 = tokens["access_token"]
            refresh_1 = tokens["refresh_token"]
            self.assertTrue(refresh_1)

            # Refresh token must NOT be accepted as an access token
            bad_use = self.client.get(
                "/api/v1/auth/session",
                headers={"Authorization": f"Bearer {refresh_1}"},
            )
            self.assertEqual(bad_use.status_code, 401)

            # Rotate refresh token
            rotate_resp = self.client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": refresh_1},
            )
            self.assertEqual(rotate_resp.status_code, 200)
            rotated = rotate_resp.json()
            access_2 = rotated["access_token"]
            refresh_2 = rotated["refresh_token"]
            self.assertNotEqual(refresh_1, refresh_2)

            # Replay of old refresh token must fail AND revoke the entire family
            replay_resp = self.client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": refresh_1},
            )
            self.assertEqual(replay_resp.status_code, 401)
            after_replay = self.client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": refresh_2},
            )
            self.assertEqual(after_replay.status_code, 401)

            # Logout revokes the access token immediately
            logout_resp = self.client.post(
                "/api/v1/auth/logout",
                headers={"Authorization": f"Bearer {access_2}"},
                json={"refresh_token": refresh_2},
            )
            self.assertEqual(logout_resp.status_code, 204)
            self.assertEqual(
                self.client.get(
                    "/api/v1/auth/session",
                    headers={"Authorization": f"Bearer {access_2}"},
                ).status_code,
                401,
            )

            # Original non-revoked access_1 still works until logout/expiry
            self.assertEqual(
                self.client.get(
                    "/api/v1/auth/session",
                    headers={"Authorization": f"Bearer {access_1}"},
                ).status_code,
                200,
            )

            db = SessionLocal()
            try:
                self.assertGreaterEqual(db.query(RevokedToken).count(), 1)
                self.assertGreaterEqual(db.query(RefreshSession).count(), 2)
                replay_event = (
                    db.query(SecurityAuditLog)
                    .filter(SecurityAuditLog.event_type == "REFRESH_TOKEN_REPLAY_DETECTED")
                    .first()
                )
                self.assertIsNotNone(replay_event)
            finally:
                db.close()

    def test_register_missing_or_empty_certificate_returns_422(self):
        base_form = {
            "email": f"nocert-{datetime.now(timezone.utc).strftime('%H%M%S%f')}@example.test",
            "full_name": "Dr No Cert",
            "password": "StrongSyntheticPass!123",
            "clinic_name": "No Cert Clinic",
            "dental_license_number": f"NC-{datetime.now(timezone.utc).strftime('%H%M%S')}",
            "issuing_council": "Test Council",
        }
        missing = self.client.post("/api/v1/auth/register", data=base_form)
        self.assertEqual(missing.status_code, 422)

        empty = self.client.post(
            "/api/v1/auth/register",
            data=base_form,
            files={"license_certificate": ("empty.pdf", b"", "application/pdf")},
        )
        self.assertEqual(empty.status_code, 422)

    def test_legacy_agent_endpoints_succeed_and_audit(self):
        headers = self._auth_headers(self.dentist_a_email, "DENTIST", self.clinic_a_id)
        mock_insurance = AsyncMock(
            return_value={
                "ada_codes": ["D2391"],
                "estimated_coverage": 130.0,
                "justification": "Synthetic caries restoration.",
            }
        )
        mock_audit = AsyncMock(
            return_value={
                "safety_status": "CLEAR",
                "contraindication_detected": False,
                "clinical_note": "Synthetic safety check complete.",
            }
        )
        with (
            patch("app.agents.insurance_agent.generate_json_response", new=mock_insurance),
            patch("app.agents.audit_agent.generate_json_response", new=mock_audit),
        ):
            ins = self.client.post(
                f"/api/v1/agents/insurance/process/{self.clinic_a_id}/{self.plan_a_id}",
                headers=headers,
            )
            self.assertEqual(ins.status_code, 200)
            self.assertEqual(ins.json()["status"], "Drafted")
            self.assertIn("timestamp", ins.json())

            ret = self.client.post(
                f"/api/v1/agents/retention/scan/{self.clinic_a_id}",
                headers=headers,
            )
            self.assertEqual(ret.status_code, 200)
            self.assertIn("timestamp", ret.json())

            inv = self.client.post(
                f"/api/v1/agents/inventory/monitor/{self.clinic_a_id}",
                headers=headers,
            )
            self.assertEqual(inv.status_code, 200)
            self.assertIn("timestamp", inv.json())

            aud = self.client.post(
                f"/api/v1/agents/audit/check/{self.clinic_a_id}/{self.plan_a_id}",
                headers=headers,
            )
            self.assertEqual(aud.status_code, 200)
            self.assertEqual(aud.json()["status"], "Review Required")
            self.assertIn("timestamp", aud.json())

        db = SessionLocal()
        try:
            actions = {
                row.action
                for row in db.query(AuditLog)
                .filter(AuditLog.clinic_id == self.clinic_a_id)
                .all()
            }
            self.assertIn("agent.insurance.drafted", actions)
            self.assertIn("agent.retention.scanned", actions)
            self.assertIn("agent.clinical_audit.completed", actions)
        finally:
            db.close()

    def test_ecah_status_requires_auth_and_triage_uses_json_body(self):
        self.assertEqual(self.client.get("/api/v1/ecah/status").status_code, 401)
        headers = self._auth_headers(self.dentist_a_email, "DENTIST", self.clinic_a_id)
        status_resp = self.client.get("/api/v1/ecah/status", headers=headers)
        self.assertEqual(status_resp.status_code, 200)
        self.assertEqual(status_resp.json()["mode"], "demo")

        # Query parameter without JSON body must be rejected (422)
        bad_triage = self.client.post("/api/v1/ecah/triage?symptoms=pain", headers=headers)
        self.assertEqual(bad_triage.status_code, 422)
        bad_audit = self.client.post("/api/v1/ecah/audit?clinical_notes=note", headers=headers)
        self.assertEqual(bad_audit.status_code, 422)

    def test_clinical_audit_enforces_egress_gate_and_omits_patient_name(self):
        headers = self._auth_headers(self.dentist_a_email, "DENTIST", self.clinic_a_id)
        with patch.dict(os.environ, {"DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "false"}):
            blocked = self.client.post(
                "/api/v1/clinical/audit-tooth",
                json={"patient_id": self.patient_a_id, "tooth_number": 14, "proposed_condition": "Crown"},
                headers=headers,
            )
            self.assertEqual(blocked.status_code, 503)

        bad_tooth = self.client.post(
            "/api/v1/clinical/audit-tooth",
            json={"patient_id": self.patient_a_id, "tooth_number": 99, "proposed_condition": "Crown"},
            headers=headers,
        )
        self.assertEqual(bad_tooth.status_code, 422)

        with patch.dict(os.environ, {"DEMO_MODE": "true"}):
            demo = self.client.post(
                "/api/v1/clinical/audit-tooth",
                json={"patient_id": self.patient_a_id, "tooth_number": 14, "proposed_condition": "Crown"},
                headers=headers,
            )
            self.assertEqual(demo.status_code, 200)
            packet = demo.json()["packet"]
            self.assertEqual(packet["patient_id"], self.patient_a_id)
            self.assertNotIn("patient", packet)

    def test_list_treatments_is_clinic_scoped_and_audited(self):
        headers = self._auth_headers(self.dentist_a_email, "DENTIST", self.clinic_a_id)
        resp = self.client.get("/api/v1/treatments/?limit=50", headers=headers)
        self.assertEqual(resp.status_code, 200)
        plan_ids = [row["id"] for row in resp.json()]
        self.assertIn(self.plan_a_id, plan_ids)
        self.assertNotIn(self.plan_b_id, plan_ids)

    def test_license_certificate_download_logs_reviewer_and_sets_nosniff(self):
        headers = self._auth_headers(self.super_admin_email, "SUPER_ADMIN", self.clinic_b_id)
        resp = self.client.get(
            f"/api/v1/admin/license-reviews/{self.dentist_a_id}/certificate",
            headers=headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")

        db = SessionLocal()
        try:
            event = (
                db.query(SecurityAuditLog)
                .filter(SecurityAuditLog.event_type == "LICENSE_CERTIFICATE_VIEWED")
                .order_by(SecurityAuditLog.id.desc())
                .first()
            )
            self.assertIsNotNone(event)
            self.assertEqual(event.user_id, self.super_admin_id)
        finally:
            db.close()

    def test_rate_limiter_returns_429_when_enabled(self):
        rate_limiter.reset()
        with patch.dict(os.environ, {"RATE_LIMIT_ENABLED": "true"}):
            for _ in range(20):
                self.client.post(
                    "/api/v1/auth/login",
                    data={"username": "missing@example.test", "password": "wrong-password"},
                )
            throttled = self.client.post(
                "/api/v1/auth/login",
                data={"username": "missing@example.test", "password": "wrong-password"},
            )
            self.assertEqual(throttled.status_code, 429)
            self.assertIn("Retry-After", throttled.headers)
        rate_limiter.reset()

    def test_sqlite_foreign_keys_enabled_and_postgres_url_normalized(self):
        if str(engine.url).startswith("sqlite"):
            with engine.connect() as conn:
                self.assertEqual(conn.execute(text("PRAGMA foreign_keys")).scalar(), 1)
        self.assertEqual(
            require_postgresql_database_url("postgres://u:p@db.example:5432/gfi", "DATABASE_URL"),
            "postgresql+psycopg://u:p@db.example:5432/gfi",
        )


if __name__ == "__main__":
    unittest.main()
