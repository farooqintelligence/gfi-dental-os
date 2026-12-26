import asyncio
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from pathlib import Path
from sqlalchemy.exc import SQLAlchemyError

repository_root = Path(__file__).resolve().parents[1]
if str(repository_root) not in sys.path:
    sys.path.insert(0, str(repository_root))

from fastapi.testclient import TestClient
from starlette.requests import Request


temporary_database = tempfile.TemporaryDirectory(prefix="gfi-phase1-tests-")
temporary_database_path = os.path.join(
    temporary_database.name,
    "phase1-security.db",
)

os.environ.setdefault("DATABASE_URL", f"sqlite:///{temporary_database_path}")
os.environ["GFI_INIT_DATABASE"] = "true"
os.environ["GFI_SEED_DEMO_DATA"] = "false"
os.environ.setdefault("APP_ENV", "development")
os.environ["CORS_ALLOWED_ORIGINS"] = "https://app.example.test"
os.environ["JWT_SECRET_KEY"] = "phase1-unittest-secret-key-at-least-32-characters"

from app.main import app, unhandled_exception_handler
from app.core.database import Base, SessionLocal, engine
from app.core.security import create_access_token, get_password_hash
from app.models.models import (
    AuditLog,
    Appointment,
    ClinicalAudit,
    Clinic,
    InsuranceClaim,
    InventoryItem,
    LicenseReviewAuditLog,
    Patient,
    PurchaseOrder,
    RecallCampaign,
    TreatmentPlan,
    User,
    VerificationStatus,
)
from app.api.v1.enterprise import evaluate_compliance_flags
from app.api.v1.ai import get_ai_calls, get_ai_metrics, simulate_call
from app.services.ai_service import GeminiServiceError
from app.services.audit_log import AuditLogPersistenceError, persist_audit_event
from app.services.llm import LLMServiceError
from app.agents.audit_agent import ClinicalAuditAgent
from app.agents.insurance_agent import InsurancePreAuthAgent
from app.agents.inventory_agent import InventoryAgent
from app.agents.retention_agent import RetentionAgent


class Phase1SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        cls.client = TestClient(app)
        cls.db = SessionLocal()

        cls.clinic_one = Clinic(
            name="Test Clinic One",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        cls.clinic_two = Clinic(
            name="Test Clinic Two",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        cls.db.add_all([cls.clinic_one, cls.clinic_two])
        cls.db.flush()

        cls.user_one = User(
            clinic_id=cls.clinic_one.id,
            email="clinic-one@example.test",
            full_name="Clinic One Admin",
            hashed_password=get_password_hash("password123"),
            role="CLINIC_ADMIN",
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.db.add(cls.user_one)
        cls.db.flush()

        cls.demo_user = User(
            clinic_id=cls.clinic_one.id,
            email="demo-user@example.test",
            full_name="Read Only Demo",
            hashed_password=get_password_hash("password123"),
            role="READ_ONLY_DEMO",
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.staff_user = User(
            clinic_id=cls.clinic_one.id,
            email="staff-user@example.test",
            full_name="Synthetic Clinic Staff",
            hashed_password=get_password_hash("password123"),
            role="STAFF",
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.dentist_user = User(
            clinic_id=cls.clinic_one.id,
            email="dentist-user@example.test",
            full_name="Synthetic Clinic Dentist",
            hashed_password=get_password_hash("password123"),
            role="DENTIST",
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.license_reviewer = User(
            clinic_id=cls.clinic_one.id,
            email="license-reviewer@example.test",
            full_name="Synthetic License Reviewer",
            hashed_password=get_password_hash("password123"),
            role="SUPER_ADMIN",
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.db.add_all([
            cls.demo_user,
            cls.staff_user,
            cls.dentist_user,
            cls.license_reviewer,
        ])
        cls.db.flush()

        cls.patient_one = Patient(
            clinic_id=cls.clinic_one.id,
            name="Synthetic Search Match One",
            age=30,
            gender="X",
            phone="+15550000001",
            medical_history="Synthetic confidential clinical history",
        )
        cls.patient_two = Patient(
            clinic_id=cls.clinic_two.id,
            name="Synthetic Search Match Two",
            age=30,
            gender="X",
            phone="+15550000002",
        )
        cls.db.add_all([cls.patient_one, cls.patient_two])
        cls.db.commit()

        cls.auth_headers = {
            "Authorization": "Bearer " + create_access_token({
                "sub": cls.user_one.email,
                "clinic_id": cls.clinic_one.id,
                "role": cls.user_one.role,
            })
        }
        cls.demo_headers = {
            "Authorization": "Bearer " + create_access_token({
                "sub": cls.demo_user.email,
                "clinic_id": cls.clinic_one.id,
                "role": cls.demo_user.role,
            })
        }
        cls.reviewer_headers = {
            "Authorization": "Bearer " + create_access_token({
                "sub": cls.license_reviewer.email,
                "clinic_id": cls.clinic_one.id,
                "role": cls.license_reviewer.role,
            })
        }
        cls.staff_headers = {
            "Authorization": "Bearer " + create_access_token({
                "sub": cls.staff_user.email,
                "clinic_id": cls.clinic_one.id,
                "role": cls.staff_user.role,
            })
        }
        cls.dentist_headers = {
            "Authorization": "Bearer " + create_access_token({
                "sub": cls.dentist_user.email,
                "clinic_id": cls.clinic_one.id,
                "role": cls.dentist_user.role,
            })
        }

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.client.close()
        engine.dispose()
        temporary_database.cleanup()

    def test_missing_token_is_rejected(self):
        response = self.client.get("/api/v1/patients/")
        self.assertEqual(response.status_code, 401)

    def test_auth_session_returns_minimal_verified_membership(self):
        response = self.client.get(
            "/api/v1/auth/session",
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "user_id": self.user_one.id,
                "clinic_id": self.clinic_one.id,
                "role": self.user_one.role,
            },
        )

    def test_auth_session_requires_authentication(self):
        response = self.client.get("/api/v1/auth/session")
        self.assertEqual(response.status_code, 401)

    def test_invalid_token_is_rejected(self):
        response = self.client.get(
            "/api/v1/patients/",
            headers={"Authorization": "Bearer invalid-token"},
        )
        self.assertEqual(response.status_code, 401)

    def test_expired_token_is_rejected(self):
        expired_token = create_access_token(
            {
                "sub": self.user_one.email,
                "clinic_id": self.clinic_one.id,
                "role": self.user_one.role,
            },
            expires_delta=timedelta(seconds=-1),
        )
        response = self.client.get(
            "/api/v1/patients/",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        self.assertEqual(response.status_code, 401)

    def test_bypass_header_is_not_accepted(self):
        response = self.client.get(
            "/api/v1/patients/",
            headers={"X-Admin-Bypass-Key": "anything"},
        )
        self.assertEqual(response.status_code, 401)

    def test_cross_clinic_patient_is_hidden(self):
        response = self.client.get(
            f"/api/v1/patients/{self.patient_two.id}",
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 404)

    def test_token_cannot_switch_clinic_membership(self):
        mismatched_token = create_access_token({
            "sub": self.user_one.email,
            "clinic_id": self.clinic_two.id,
            "role": "SUPER_ADMIN",
        })
        response = self.client.get(
            "/api/v1/patients/",
            headers={"Authorization": f"Bearer {mismatched_token}"},
        )
        self.assertEqual(response.status_code, 401)

    def test_patient_search_is_clinic_scoped(self):
        response = self.client.get(
            "/api/v1/patients/search",
            params={"q": "Synthetic Search Match"},
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)
        results = response.json()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], self.patient_one.id)
        self.assertEqual(results[0]["clinic_id"], self.clinic_one.id)

    def test_patient_reads_are_audited_without_search_content(self):
        search_text = "Synthetic Search Match"
        response = self.client.get(
            "/api/v1/patients/search",
            params={"q": search_text},
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)

        search_event = (
            self.db.query(AuditLog)
            .filter(
                AuditLog.actor_id == self.user_one.id,
                AuditLog.action == "patient.searched",
            )
            .order_by(AuditLog.id.desc())
            .first()
        )
        self.assertIsNotNone(search_event)
        self.assertNotIn(search_text, search_event.metadata_json)
        self.assertEqual(json.loads(search_event.metadata_json)["result_count"], 1)

        detail_response = self.client.get(
            f"/api/v1/patients/{self.patient_one.id}",
            headers=self.auth_headers,
        )
        self.assertEqual(detail_response.status_code, 200)
        view_event = (
            self.db.query(AuditLog)
            .filter(
                AuditLog.actor_id == self.user_one.id,
                AuditLog.action == "patient.viewed",
                AuditLog.entity_id == str(self.patient_one.id),
            )
            .one()
        )
        self.assertEqual(view_event.clinic_id, self.clinic_one.id)

        patient_list_response = self.client.get(
            "/api/v1/patients/",
            headers=self.auth_headers,
        )
        self.assertEqual(patient_list_response.status_code, 200)
        appointment_list_response = self.client.get(
            "/api/v1/appointments/",
            headers=self.auth_headers,
        )
        self.assertEqual(appointment_list_response.status_code, 200)
        self.assertTrue(
            self.db.query(AuditLog)
            .filter(
                AuditLog.actor_id == self.user_one.id,
                AuditLog.action == "patient.listed",
            )
            .first()
        )
        self.assertTrue(
            self.db.query(AuditLog)
            .filter(
                AuditLog.actor_id == self.user_one.id,
                AuditLog.action == "appointment.listed",
            )
            .first()
        )

    def test_patient_read_fails_closed_when_audit_persistence_fails(self):
        with patch(
            "app.api.v1.patients.persist_audit_event",
            side_effect=AuditLogPersistenceError("synthetic audit failure"),
        ):
            response = self.client.get(
                "/api/v1/patients/",
                headers=self.auth_headers,
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"],
            "Audit logging is unavailable; retry the request.",
        )

    def test_read_audit_failure_rolls_back_and_surfaces_an_error(self):
        with patch.object(self.db, "commit", side_effect=SQLAlchemyError("synthetic failure")):
            with self.assertRaises(AuditLogPersistenceError):
                persist_audit_event(
                    self.db,
                    actor_id=self.user_one.id,
                    clinic_id=self.clinic_one.id,
                    action="patient.viewed",
                    entity_type="patient",
                    entity_id=self.patient_one.id,
                )

    def test_simulated_agent_results_do_not_create_operational_records(self):
        treatment_plan = TreatmentPlan(
            clinic_id=self.clinic_one.id,
            patient_id=self.patient_one.id,
            diagnosis="Synthetic diagnosis",
            procedure_name="Synthetic procedure",
            cost=100,
            updated_at=(
                datetime.now(timezone.utc).replace(tzinfo=None)
                - timedelta(days=200)
            ),
        )
        inventory_item = InventoryItem(
            clinic_id=self.clinic_one.id,
            sku="SYNTHETIC-SKU",
            name="Synthetic dental supply",
            quantity=Decimal("2"),
            unit="box",
        )
        self.db.add_all([treatment_plan, inventory_item])
        self.db.commit()

        before_counts = (
            self.db.query(ClinicalAudit).count(),
            self.db.query(InsuranceClaim).count(),
            self.db.query(RecallCampaign).count(),
            self.db.query(PurchaseOrder).count(),
        )
        simulation = AsyncMock(return_value={"simulated": True})
        with (
            patch("app.agents.audit_agent.generate_json_response", new=simulation),
            patch("app.agents.insurance_agent.generate_json_response", new=simulation),
            patch("app.agents.inventory_agent.generate_json_response", new=simulation),
            patch("app.agents.retention_agent.generate_json_response", new=simulation),
        ):
            agents = (
                ClinicalAuditAgent().run_safety_check(
                    self.db, self.clinic_one.id, treatment_plan.id,
                ),
                InsurancePreAuthAgent().process_treatment_plan(
                    self.db, self.clinic_one.id, treatment_plan.id,
                ),
                InventoryAgent().monitor_and_order(self.db, self.clinic_one.id),
                RetentionAgent().scan_and_trigger_recalls(self.db, self.clinic_one.id),
            )
            for operation in agents:
                with self.assertRaises(LLMServiceError):
                    asyncio.run(operation)

        after_counts = (
            self.db.query(ClinicalAudit).count(),
            self.db.query(InsuranceClaim).count(),
            self.db.query(RecallCampaign).count(),
            self.db.query(PurchaseOrder).count(),
        )
        self.assertEqual(after_counts, before_counts)

    def test_ai_generated_clinical_and_insurance_results_remain_reviewable_drafts(self):
        treatment_plan = TreatmentPlan(
            clinic_id=self.clinic_one.id,
            patient_id=self.patient_one.id,
            diagnosis="Synthetic diagnosis",
            procedure_name="Synthetic preventive care",
            cost=100,
        )
        self.db.add(treatment_plan)
        self.db.commit()

        with patch(
            "app.agents.insurance_agent.generate_json_response",
            new=AsyncMock(return_value={
                "ada_codes": ["D0120"],
                "estimated_coverage": 80,
                "justification": "Synthetic estimated coverage rationale",
            }),
        ):
            claim = asyncio.run(
                InsurancePreAuthAgent().process_treatment_plan(
                    self.db, self.clinic_one.id, treatment_plan.id,
                )
            )

        self.assertEqual(claim.status, "Drafted")
        self.db.refresh(treatment_plan)
        self.assertEqual(treatment_plan.status, "Pre-Auth Drafted")
        self.assertNotIn("submission_timestamp", json.loads(claim.packet_data))

        with patch(
            "app.agents.audit_agent.generate_json_response",
            new=AsyncMock(return_value={
                "safety_status": "CLEAR",
                "contraindication_detected": False,
                "clinical_note": "Synthetic advisory note",
            }),
        ):
            audit = asyncio.run(
                ClinicalAuditAgent().run_safety_check(
                    self.db, self.clinic_one.id, treatment_plan.id,
                )
            )

        self.assertEqual(audit.safety_status, "Review Required")
        self.assertIn("clinician review required", audit.audit_notes)

    def test_patient_search_validates_and_escapes_query(self):
        whitespace = self.client.get(
            "/api/v1/patients/search",
            params={"q": "   "},
            headers=self.auth_headers,
        )
        wildcard = self.client.get(
            "/api/v1/patients/search",
            params={"q": "%"},
            headers=self.auth_headers,
        )
        null_byte = self.client.get(
            "/api/v1/patients/search",
            params={"q": "Synthetic\x00"},
            headers=self.auth_headers,
        )
        self.assertEqual(whitespace.status_code, 400)
        self.assertEqual(wildcard.status_code, 200)
        self.assertEqual(wildcard.json(), [])
        self.assertEqual(null_byte.status_code, 400)

    def test_staff_can_schedule_appointments_but_not_create_clinical_records(self):
        appointment_response = self.client.post(
            "/api/v1/appointments/",
            headers={
                **self.staff_headers,
                "Idempotency-Key": str(uuid4()),
            },
            json={
                "patient_id": self.patient_one.id,
                "doctor_name": "Synthetic Dentist",
                "appointment_time": datetime.now(timezone.utc).isoformat(),
                "notes": "Synthetic confidential appointment note",
            },
        )
        self.assertEqual(appointment_response.status_code, 201)
        self.assertEqual(appointment_response.json()["clinic_id"], self.clinic_one.id)

        for path in (
            "/api/v1/patients/",
            "/api/v1/patients/search?q=Synthetic",
            f"/api/v1/patients/{self.patient_one.id}",
        ):
            staff_read = self.client.get(path, headers=self.staff_headers)
            self.assertEqual(staff_read.status_code, 200)
            records = staff_read.json() if isinstance(staff_read.json(), list) else [staff_read.json()]
            patient_record = next(record for record in records if record["id"] == self.patient_one.id)
            self.assertIsNone(patient_record["medical_history"])

        dentist_read = self.client.get(
            f"/api/v1/patients/{self.patient_one.id}",
            headers=self.dentist_headers,
        )
        self.assertEqual(
            dentist_read.json()["medical_history"],
            "Synthetic confidential clinical history",
        )

        staff_appointments = self.client.get(
            "/api/v1/appointments/",
            headers=self.staff_headers,
        )
        staff_appointment = next(
            item for item in staff_appointments.json()
            if item["id"] == appointment_response.json()["id"]
        )
        self.assertIsNone(staff_appointment["notes"])

        patient_response = self.client.post(
            "/api/v1/patients/",
            headers=self.staff_headers,
            json={
                "name": "Synthetic Unauthorized Patient",
                "age": 31,
                "gender": "X",
                "phone": "+15550000003",
            },
        )
        self.assertEqual(patient_response.status_code, 403)

    def test_fleet_management_requires_an_administrator(self):
        self.assertEqual(
            self.client.get("/api/v1/fleet/branches", headers=self.auth_headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/v1/fleet/branches", headers=self.dentist_headers).status_code,
            403,
        )

    def test_cross_clinic_agent_mismatch_is_rejected(self):
        response = self.client.post(
            f"/api/v1/agents/audit/check/{self.clinic_two.id}/999999",
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 403)

    def test_enterprise_routes_require_authentication(self):
        response = self.client.get("/api/v1/enterprise/tenants")
        self.assertEqual(response.status_code, 401)

    def test_enterprise_routes_restrict_global_data_to_super_admin(self):
        response = self.client.get(
            "/api/v1/enterprise/tenants",
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 403)

    def test_license_reviews_require_super_admin_session_not_shared_key(self):
        response = self.client.get("/api/v1/admin/license-reviews/pending")
        self.assertEqual(response.status_code, 401)

        response = self.client.get(
            "/api/v1/admin/license-reviews/pending",
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.get(
            "/api/v1/admin/license-reviews/pending",
            headers=self.reviewer_headers,
        )
        self.assertEqual(response.status_code, 200)

    def test_license_review_audit_attributes_decision_to_authenticated_reviewer(self):
        pending_user = User(
            clinic_id=self.clinic_two.id,
            email="pending-review@example.test",
            full_name="Synthetic Pending Applicant",
            hashed_password=get_password_hash("password123"),
            role="DENTIST",
            verification_status=VerificationStatus.PENDING,
        )
        self.db.add(pending_user)
        self.db.commit()

        response = self.client.post(
            f"/api/v1/admin/license-reviews/{pending_user.id}/decision",
            headers=self.reviewer_headers,
            json={
                "decision": "REJECTED",
                "review_reason": "Synthetic test decision",
            },
        )

        self.assertEqual(response.status_code, 200)
        audit_entry = (
            self.db.query(LicenseReviewAuditLog)
            .filter(LicenseReviewAuditLog.user_id == pending_user.id)
            .one()
        )
        self.assertEqual(audit_entry.reviewer_id, str(self.license_reviewer.id))

    def test_token_role_claim_cannot_elevate_database_role(self):
        elevated_claim_token = create_access_token({
            "sub": self.user_one.email,
            "clinic_id": self.clinic_one.id,
            "role": "SUPER_ADMIN",
        })
        response = self.client.get(
            "/api/v1/enterprise/tenants",
            headers={"Authorization": f"Bearer {elevated_claim_token}"},
        )
        self.assertEqual(response.status_code, 403)

    def test_ecah_status_does_not_claim_live_operation_without_provider(self):
        self.assertEqual(self.client.get("/api/v1/ecah/status").status_code, 401)
        response = self.client.get("/api/v1/ecah/status", headers=self.auth_headers)
        self.assertEqual(response.status_code, 200)
        status_data = response.json()
        self.assertIn(status_data["status"], {"configured", "demo", "unavailable"})
        self.assertIn(status_data["mode"], {"demo", "live", "unavailable"})
        if not status_data["live_genai_client_connected"]:
            self.assertIn(status_data["status"], {"demo", "unavailable"})

    def test_ecah_provider_failure_returns_safe_unavailable_response(self):
        with patch(
            "app.api.v1.ecah.ecah_mesh.run_emergency_triage_agent",
            new=AsyncMock(side_effect=GeminiServiceError("synthetic provider detail")),
        ):
            response = self.client.post(
                "/api/v1/ecah/triage",
                json={"symptoms": "synthetic test input"},
                headers=self.auth_headers,
            )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("synthetic provider detail", response.text)

    @patch.dict(os.environ, {"DEMO_MODE": "true"})
    def test_clinical_audit_provider_failure_is_not_returned_as_fallback_success(self):
        marker = "synthetic provider detail"
        with (
            self.assertLogs("app.api.v1.clinical", level="WARNING") as captured,
            patch(
                "app.api.v1.clinical.generate_json_response",
                new=AsyncMock(side_effect=RuntimeError(marker)),
            ),
        ):
            response = self.client.post(
                "/api/v1/clinical/audit-tooth",
                headers=self.auth_headers,
                json={
                    "patient_id": self.patient_one.id,
                    "tooth_number": 14,
                    "proposed_condition": "synthetic test treatment",
                },
            )

        self.assertEqual(response.status_code, 503)
        self.assertNotIn(marker, response.text)
        self.assertNotIn(marker, "\n".join(captured.output))
        self.assertNotEqual(response.json().get("status"), "Fallback")
        event = (
            self.db.query(AuditLog)
            .filter(
                AuditLog.clinic_id == self.clinic_one.id,
                AuditLog.action == "clinical.tooth_audit.requested",
            )
            .order_by(AuditLog.id.desc())
            .first()
        )
        self.assertIsNotNone(event)
        metadata = json.loads(event.metadata_json)
        self.assertEqual(metadata, {"tooth_number": 14})
        self.assertNotIn("patient", event.metadata_json.lower())

    def test_agent_failures_return_unavailable_without_exception_details(self):
        marker = "synthetic agent detail"
        agent_failures = (
            (
                "app.api.v1.agents.insurance_agent.process_treatment_plan",
                f"/api/v1/agents/insurance/process/{self.clinic_one.id}/999999",
            ),
            (
                "app.api.v1.agents.retention_agent.scan_and_trigger_recalls",
                f"/api/v1/agents/retention/scan/{self.clinic_one.id}",
            ),
            (
                "app.api.v1.agents.inventory_agent.monitor_and_order",
                f"/api/v1/agents/inventory/monitor/{self.clinic_one.id}",
            ),
            (
                "app.api.v1.agents.audit_agent.run_safety_check",
                f"/api/v1/agents/audit/check/{self.clinic_one.id}/999999",
            ),
        )

        with self.assertLogs("gfi.agents", level="ERROR") as captured:
            for service_path, endpoint in agent_failures:
                with patch(
                    service_path,
                    new=AsyncMock(side_effect=RuntimeError(marker)),
                ):
                    response = self.client.post(endpoint, headers=self.auth_headers)

                self.assertEqual(response.status_code, 503)
                self.assertNotIn(marker, response.text)

        self.assertNotIn(marker, "\n".join(captured.output))

    def test_clinical_audit_rejects_cross_clinic_patient(self):
        response = self.client.post(
            "/api/v1/clinical/audit-tooth",
            headers=self.auth_headers,
            json={
                "patient_id": self.patient_two.id,
                "tooth_number": 14,
                "proposed_condition": "synthetic test treatment",
            },
        )

        self.assertEqual(response.status_code, 404)

    @patch.dict(os.environ, {"DEMO_MODE": "true"})
    def test_clinical_audit_prompt_excludes_patient_identity(self):
        with patch(
            "app.api.v1.clinical.generate_json_response",
            new=AsyncMock(
                return_value={
                    "safety_status": "CLEAR",
                    "contraindication_detected": False,
                    "clinical_note": "Synthetic test result",
                }
            ),
        ) as generate_response:
            response = self.client.post(
                "/api/v1/clinical/audit-tooth",
                headers=self.auth_headers,
                json={
                    "patient_id": self.patient_one.id,
                    "tooth_number": 14,
                    "proposed_condition": "synthetic test treatment",
                },
            )

        self.assertEqual(response.status_code, 200)
        provider_prompt = generate_response.await_args.args[1]
        self.assertNotIn(self.patient_one.name, provider_prompt)
        self.assertNotRegex(
            provider_prompt,
            rf"(?<!\d){re.escape(str(self.patient_one.id))}(?!\d)",
        )

    def test_ai_appointment_workflow_omits_direct_record_identifiers(self):
        appointment = Appointment(
            clinic_id=self.clinic_one.id,
            patient_id=self.patient_one.id,
            doctor_name="Synthetic Dentist",
            appointment_time=datetime.now(timezone.utc),
            status="Scheduled",
            notes="Synthetic appointment note",
        )
        self.db.add(appointment)
        self.db.commit()

        with patch(
            "app.api.v1.ai_workflows.process_clinical_workflow",
            new=AsyncMock(return_value="Synthetic workflow result"),
        ) as run_workflow:
            response = self.client.post(
                "/api/v1/ai/workflows",
                headers=self.auth_headers,
                json={
                    "workflow": "appointment_triage",
                    "record_id": appointment.id,
                },
            )

        self.assertEqual(response.status_code, 200)
        provider_context = run_workflow.await_args.kwargs["clinical_data"]
        self.assertNotIn("appointment_id", provider_context)
        self.assertNotIn("patient_id", provider_context)
        self.assertNotIn("doctor_name", provider_context)

    def test_treatment_failure_logs_exception_type_without_exception_text(self):
        marker = "synthetic database detail"
        with (
            self.assertLogs("gfi.treatments", level="ERROR") as captured,
            patch(
                "app.api.v1.treatments.reserve_idempotency",
                side_effect=RuntimeError(marker),
            ),
        ):
            response = self.client.post(
                "/api/v1/treatments/",
                headers={
                    **self.auth_headers,
                    "Idempotency-Key": str(uuid4()),
                },
                json={
                    "patient_id": self.patient_one.id,
                    "diagnosis": "synthetic diagnosis",
                    "procedure_name": "synthetic procedure",
                    "cost": 10,
                },
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn(marker, response.text)
        self.assertNotIn(marker, "\n".join(captured.output))
        self.assertIn("exception_type=RuntimeError", "\n".join(captured.output))

    def test_registration_failure_logs_exception_type_without_sensitive_detail(self):
        marker = "synthetic registration detail"
        with (
            self.assertLogs("app.api.v1.auth", level="ERROR") as captured,
            patch(
                "app.api.v1.auth.store_license_certificate",
                return_value="synthetic-missing-certificate.pdf",
            ),
            patch(
                "app.api.v1.auth.get_password_hash",
                side_effect=RuntimeError(marker),
            ),
        ):
            response = self.client.post(
                "/api/v1/auth/register",
                data={
                    "email": "synthetic-register@example.com",
                    "full_name": "Synthetic Registration",
                    "password": "Synthetic-Password-123",
                    "clinic_name": "Synthetic Registration Clinic",
                    "dental_license_number": "TEST-1234",
                    "issuing_council": "Synthetic Dental Board",
                },
                files={
                    "license_certificate": (
                        "synthetic-certificate.pdf",
                        b"%PDF-1.4 synthetic test file",
                        "application/pdf",
                    ),
                },
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn(marker, response.text)
        self.assertNotIn(marker, "\n".join(captured.output))
        self.assertIn("exception_type=RuntimeError", "\n".join(captured.output))

    @patch.dict(os.environ, {"DEMO_MODE": "true"})
    def test_clinical_audit_demo_result_is_explicitly_simulated(self):
        with patch(
            "app.api.v1.clinical.generate_json_response",
            new=AsyncMock(return_value={"simulated": True}),
        ):
            response = self.client.post(
                "/api/v1/clinical/audit-tooth",
                headers=self.auth_headers,
                json={
                    "patient_id": self.patient_one.id,
                    "tooth_number": 14,
                    "proposed_condition": "synthetic test treatment",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "simulated")
        self.assertTrue(response.json()["is_demo_data"])

    def test_ai_preview_uses_synthetic_call_data_and_marks_demo_status(self):
        calls = asyncio.run(get_ai_calls())

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["patient_name"], "Synthetic Demo Caller")
        self.assertEqual(calls[0]["phone_number"], "+1-555-0101")
        self.assertTrue(calls[0]["is_demo_data"])
        self.assertIn("no call or appointment was made", calls[0]["status"])
        self.assertIn("Synthetic demo transcript", calls[0]["transcript"])

    def test_ai_preview_metrics_are_explicitly_labeled_as_demo_data(self):
        metrics = asyncio.run(get_ai_metrics())

        self.assertTrue(metrics["is_demo_data"])
        self.assertEqual(metrics["active_status"], "Simulated demo metrics")

    def test_call_simulation_does_not_claim_a_completed_booking(self):
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "DEMO_MODE": "true",
                "ALLOW_EXTERNAL_AI_DATA_EGRESS": "false",
            },
        ):
            result = asyncio.run(
                simulate_call(
                    patient_name="Synthetic Demo Caller",
                    intent="I need to book an appointment",
                    current_user=SimpleNamespace(clinic_id=1),
                )
            )

        self.assertTrue(result["is_demo_data"])
        self.assertIn("no call or appointment was made", result["status"])
        self.assertIn("No appointment has been booked", result["analysis"])

    def test_compliance_fields_remain_unassessed(self):
        result = evaluate_compliance_flags("US", "HIPAA")
        self.assertEqual(result.compliance_status, "NOT_ASSESSED")
        self.assertIsNone(result.hipaa_covered_entity)
        self.assertIsNone(result.encryption_at_rest)
        self.assertIn("Unverified", result.data_residency_jurisdiction)

    def test_health_and_readiness(self):
        health = self.client.get("/health")
        api_health = self.client.get("/api/health")
        ready = self.client.get("/ready")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(api_health.status_code, 200)
        self.assertEqual(api_health.json()["status"], "ok")
        self.assertIn("uptime_seconds", api_health.json())
        self.assertEqual(ready.status_code, 200)

    def test_readiness_logs_do_not_include_exception_messages(self):
        marker = "synthetic-sensitive-error-marker"
        with (
            self.assertLogs("app.main", level="ERROR") as captured,
            patch("app.main.engine.connect", side_effect=RuntimeError(marker)),
        ):
            response = self.client.get(
                "/ready",
                headers={"X-Request-ID": "safe-test-request-id"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["request_id"], "safe-test-request-id")
        self.assertNotIn(marker, response.text)
        self.assertNotIn(marker, "\n".join(captured.output))
        self.assertIn("RuntimeError", "\n".join(captured.output))

    def test_unhandled_exception_response_and_logs_are_sanitized(self):
        marker = "synthetic-sensitive-error-marker"
        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/synthetic-test",
            "headers": [],
            "query_string": b"",
            "state": {"request_id": "safe-test-request-id"},
        })
        try:
            raise RuntimeError(marker)
        except RuntimeError as exc:
            with self.assertLogs("app.main", level="ERROR") as captured:
                response = asyncio.run(unhandled_exception_handler(request, exc))

        response_body = response.body.decode("utf-8")
        self.assertEqual(response.status_code, 500)
        self.assertIn("safe-test-request-id", response_body)
        self.assertNotIn(marker, response_body)
        self.assertNotIn(marker, "\n".join(captured.output))
        self.assertIn("RuntimeError", "\n".join(captured.output))

    def test_demo_role_is_read_only(self):
        previous_demo_mode = os.environ.get("DEMO_MODE")
        os.environ["DEMO_MODE"] = "true"
        try:
            read_response = self.client.get("/api/v1/patients/", headers=self.demo_headers)
            write_response = self.client.post(
                "/api/v1/patients/",
                headers={**self.demo_headers, "Idempotency-Key": str(uuid4())},
                json={
                    "name": "Synthetic Test Patient",
                    "age": 28,
                    "gender": "X",
                    "phone": "+15550000003",
                },
            )
        finally:
            if previous_demo_mode is None:
                os.environ.pop("DEMO_MODE", None)
            else:
                os.environ["DEMO_MODE"] = previous_demo_mode
        self.assertEqual(read_response.status_code, 200)
        self.assertEqual(write_response.status_code, 403)

    def test_audit_log_endpoint_is_clinic_scoped_and_admin_only(self):
        self.db.add_all([
            AuditLog(
                actor_id=self.user_one.id,
                clinic_id=self.clinic_one.id,
                action="test.clinic_one",
                entity_type="test",
                metadata_json="{}",
            ),
            AuditLog(
                actor_id=None,
                clinic_id=self.clinic_two.id,
                action="test.clinic_two",
                entity_type="test",
                metadata_json="{}",
            ),
        ])
        self.db.commit()
        response = self.client.get("/api/v1/audit-logs", headers=self.auth_headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(all(entry["clinic_id"] == self.clinic_one.id for entry in response.json()))
        self.assertIn("test.clinic_one", [entry["action"] for entry in response.json()])
        self.assertNotIn("test.clinic_two", [entry["action"] for entry in response.json()])
        forbidden = self.client.get("/api/v1/audit-logs", headers=self.demo_headers)
        self.assertEqual(forbidden.status_code, 403)

    def test_validation_errors_use_safe_structured_response(self):
        response = self.client.get(
            "/api/v1/patients/?limit=0",
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "VALIDATION_ERROR")
        self.assertNotIn("input", response.json()["error"]["fields"][0])

    def test_production_cors_rejects_unconfigured_origin(self):
        allowed = self.client.options(
            "/",
            headers={
                "Origin": "https://app.example.test",
                "Access-Control-Request-Method": "GET",
            },
        )
        denied = self.client.options(
            "/",
            headers={
                "Origin": "https://evil.example.test",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(
            allowed.headers.get("access-control-allow-origin"),
            "https://app.example.test",
        )
        self.assertIsNone(
            denied.headers.get("access-control-allow-origin"),
        )


if __name__ == "__main__":
    unittest.main()
