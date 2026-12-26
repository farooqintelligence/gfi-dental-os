"""M2 Connector Gateway API, contract, idempotency, conflict, and isolation tests."""

import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.connectors import ConnectorConnection, ConnectorSyncJob, ExternalRecord
from app.models.models import Appointment, Clinic, OutboxEvent, Patient, User, VerificationStatus


class M2ConnectorGatewayTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autoflush=False, bind=self.engine)

        def _db():
            session = self.Session()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = _db
        self.client = TestClient(app)

        db = self.Session()
        try:
            st = VerificationStatus.VERIFIED
            clinic_a = Clinic(
                name="Clinic Alpha",
                license_number="LIC-ALPHA-01",
                issuing_council="Dental Council",
                verification_status=st,
                subscription_status="active",
            )
            clinic_b = Clinic(
                name="Clinic Beta",
                license_number="LIC-BETA-01",
                issuing_council="Dental Council",
                verification_status=st,
                subscription_status="active",
            )
            db.add_all([clinic_a, clinic_b])
            db.flush()

            pw = get_password_hash("StrongPass!123")
            admin_a = User(
                clinic_id=clinic_a.id,
                email="admin.a@gfi.test",
                full_name="Admin Alpha",
                hashed_password=pw,
                role="CLINIC_ADMIN",
                license_number=clinic_a.license_number,
                issuing_council=clinic_a.issuing_council,
                verification_status=st,
            )
            dentist_a = User(
                clinic_id=clinic_a.id,
                email="dentist.a@gfi.test",
                full_name="Dentist Alpha",
                hashed_password=pw,
                role="DENTIST",
                license_number="DOC-ALPHA-01",
                issuing_council=clinic_a.issuing_council,
                verification_status=st,
            )
            admin_b = User(
                clinic_id=clinic_b.id,
                email="admin.b@gfi.test",
                full_name="Admin Beta",
                hashed_password=pw,
                role="CLINIC_ADMIN",
                license_number=clinic_b.license_number,
                issuing_council=clinic_b.issuing_council,
                verification_status=st,
            )
            db.add_all([admin_a, dentist_a, admin_b])
            db.commit()

            self.clinic_a_id = clinic_a.id
            self.clinic_b_id = clinic_b.id
            self.admin_a_headers = self._auth_headers(admin_a)
            self.dentist_a_headers = self._auth_headers(dentist_a)
            self.admin_b_headers = self._auth_headers(admin_b)
        finally:
            db.close()

    def tearDown(self):
        app.dependency_overrides.clear()
        self.client.close()
        self.engine.dispose()

    @staticmethod
    def _auth_headers(user: User) -> dict[str, str]:
        token = create_access_token(
            {
                "sub": user.email,
                "user_id": user.id,
                "clinic_id": user.clinic_id,
                "role": user.role,
            }
        )
        return {"Authorization": f"Bearer {token}"}

    def _create_synthetic_connection(
        self,
        headers: dict[str, str],
        *,
        source_clinic_id: str = "PMS-ALPHA-01",
        conflict_policy: str = "manual_review",
        config: dict | None = None,
    ) -> dict:
        resp = self.client.post(
            "/api/v1/connections",
            headers=headers,
            json={
                "provider": "synthetic_pms",
                "display_name": "Primary Synthetic PMS",
                "auth_ref": "synthetic://alpha-pms-key",
                "source_clinic_id": source_clinic_id,
                "system_of_record_policy": "external_authoritative",
                "conflict_policy": conflict_policy,
                "config": config or {"dataset_version": "v1"},
            },
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()

    def test_connector_registry_capabilities_and_rbac(self):
        forbidden = self.client.get("/api/v1/connectors", headers=self.dentist_a_headers)
        self.assertEqual(forbidden.status_code, 403)

        resp = self.client.get("/api/v1/connectors", headers=self.admin_a_headers)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["clinic_id"], self.clinic_a_id)
        providers = {c["provider"]: c for c in body["connectors"]}
        self.assertIn("synthetic_pms", providers)
        caps = providers["synthetic_pms"]["capabilities"]
        self.assertTrue(caps["patient"]["read"])
        self.assertFalse(caps["patient"]["write"])
        self.assertTrue(caps["appointment"]["status_check"])

    def test_connection_rejects_raw_credentials_and_unknown_providers(self):
        for bad_ref in (
            "sk-live-raw-secret-token",
            "vault://user:pass@secret",
            "env://bad secret with spaces",
        ):
            r = self.client.post(
                "/api/v1/connections",
                headers=self.admin_a_headers,
                json={
                    "provider": "synthetic_pms",
                    "display_name": "Bad Auth Ref",
                    "auth_ref": bad_ref,
                    "source_clinic_id": "PMS-BAD-1",
                },
            )
            self.assertEqual(r.status_code, 422, f"Expected 422 for {bad_ref}")

        unknown = self.client.post(
            "/api/v1/connections",
            headers=self.admin_a_headers,
            json={
                "provider": "nonexistent_pms",
                "display_name": "Unknown",
                "auth_ref": "vault://pms/key",
                "source_clinic_id": "PMS-UNK-1",
            },
        )
        self.assertEqual(unknown.status_code, 400)

        self._create_synthetic_connection(self.admin_a_headers, source_clinic_id="PMS-DUP-1")
        dup = self.client.post(
            "/api/v1/connections",
            headers=self.admin_a_headers,
            json={
                "provider": "synthetic_pms",
                "display_name": "Duplicate",
                "auth_ref": "synthetic://alpha-dup",
                "source_clinic_id": "PMS-DUP-1",
            },
        )
        self.assertEqual(dup.status_code, 409)

    def test_connection_health_check_success_and_visible_failure(self):
        conn = self._create_synthetic_connection(self.admin_a_headers)
        ok_resp = self.client.post(
            f"/api/v1/connections/{conn['id']}/test",
            headers=self.admin_a_headers,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertTrue(ok_resp.json()["test_result"]["ok"])
        self.assertEqual(ok_resp.json()["connection_status"], "active")

        fail_conn = self._create_synthetic_connection(
            self.admin_a_headers,
            source_clinic_id="PMS-FAIL-AUTH",
            config={"simulate_failure": "auth_failed"},
        )
        fail_resp = self.client.post(
            f"/api/v1/connections/{fail_conn['id']}/test",
            headers=self.admin_a_headers,
        )
        self.assertEqual(fail_resp.status_code, 200)
        self.assertFalse(fail_resp.json()["test_result"]["ok"])
        self.assertEqual(fail_resp.json()["test_result"]["error_code"], "AUTH_REJECTED")
        self.assertEqual(fail_resp.json()["connection_status"], "error")

    def test_repeatable_idempotent_sync_provenance_and_outbox(self):
        conn = self._create_synthetic_connection(self.admin_a_headers)

        first = self.client.post(
            "/api/v1/sync/jobs",
            headers={**self.admin_a_headers, "Idempotency-Key": "sync-alpha-v1-001"},
            json={"connection_id": conn["id"]},
        )
        self.assertEqual(first.status_code, 201, first.text)
        j1 = first.json()
        self.assertFalse(j1["replayed"])
        self.assertEqual(j1["status"], "succeeded")
        self.assertEqual(j1["records_fetched"], 4)
        self.assertEqual(j1["records_created"], 4)
        self.assertEqual(j1["conflict_count"], 0)

        # Exact Idempotency-Key replay returns original job without duplicate writes
        replay = self.client.post(
            "/api/v1/sync/jobs",
            headers={**self.admin_a_headers, "Idempotency-Key": "sync-alpha-v1-001"},
            json={"connection_id": conn["id"]},
        )
        self.assertEqual(replay.status_code, 201)
        self.assertTrue(replay.json()["replayed"])
        self.assertEqual(replay.json()["id"], j1["id"])

        # Second sync with fresh key on same v1 dataset is fully idempotent (unchanged=4)
        second = self.client.post(
            "/api/v1/sync/jobs",
            headers={**self.admin_a_headers, "Idempotency-Key": "sync-alpha-v1-002"},
            json={"connection_id": conn["id"]},
        )
        self.assertEqual(second.status_code, 201)
        j2 = second.json()
        self.assertFalse(j2["replayed"])
        self.assertEqual(j2["status"], "succeeded")
        self.assertEqual(j2["records_created"], 0)
        self.assertEqual(j2["records_updated"], 0)
        self.assertEqual(j2["records_unchanged"], 4)

        records_resp = self.client.get(
            f"/api/v1/connections/{conn['id']}/records",
            headers=self.admin_a_headers,
        )
        self.assertEqual(records_resp.status_code, 200)
        records = records_resp.json()
        self.assertEqual(len(records), 4)
        self.assertTrue(all(r["reconciliation_status"] == "reconciled" for r in records))
        self.assertTrue(all(r["mapping_version"] == "1.0.0" for r in records))
        self.assertTrue(all(r["source_version"] == "v1" for r in records))

        db = self.Session()
        try:
            self.assertEqual(db.query(Patient).filter(Patient.clinic_id == self.clinic_a_id).count(), 2)
            self.assertEqual(
                db.query(Appointment).filter(Appointment.clinic_id == self.clinic_a_id).count(), 2
            )
            outbox_types = [
                e.event_type
                for e in db.query(OutboxEvent)
                .filter(OutboxEvent.clinic_id == self.clinic_a_id)
                .all()
            ]
            self.assertIn("connector.sync.completed", outbox_types)
        finally:
            db.close()

    def test_manual_review_prevents_silent_overwrite_and_source_wins_resolves(self):
        conn = self._create_synthetic_connection(
            self.admin_a_headers,
            conflict_policy="manual_review",
            config={"dataset_version": "v1"},
        )
        init_job = self.client.post(
            "/api/v1/sync/jobs",
            headers=self.admin_a_headers,
            json={"connection_id": conn["id"], "job_key": "conflict-step-1"},
        )
        self.assertEqual(init_job.status_code, 201)
        self.assertEqual(init_job.json()["status"], "succeeded")

        # Locally edit synced patient 1 in GFI before PMS v2 arrives
        db = self.Session()
        try:
            pat_link = (
                db.query(ExternalRecord)
                .filter(
                    ExternalRecord.clinic_id == self.clinic_a_id,
                    ExternalRecord.connection_id == conn["id"],
                    ExternalRecord.external_id == "PMS-ALPHA-01-PAT-001",
                )
                .one()
            )
            pat = db.query(Patient).filter(Patient.id == pat_link.internal_id).one()
            pat.medical_history = "Clinician verified local allergy note"
            db.commit()
            pat_id = pat.id
        finally:
            db.close()

        # Switch connection dataset to v2 and sync under manual_review
        upd = self.client.patch(
            f"/api/v1/connections/{conn['id']}",
            headers=self.admin_a_headers,
            json={"config": {"dataset_version": "v2"}},
        )
        self.assertEqual(upd.status_code, 200)

        v2_job = self.client.post(
            "/api/v1/sync/jobs",
            headers=self.admin_a_headers,
            json={"connection_id": conn["id"], "job_key": "conflict-step-2"},
        )
        self.assertEqual(v2_job.status_code, 201)
        v2_body = v2_job.json()
        self.assertEqual(v2_body["status"], "partial_conflict")
        self.assertEqual(v2_body["conflict_count"], 1)
        self.assertEqual(v2_body["records_created"], 1)  # PAT-003 added
        self.assertEqual(v2_body["records_updated"], 2)  # APT-101 + APT-102 updated

        # Verify local patient was NOT silently overwritten and conflict was surfaced
        db = self.Session()
        try:
            pat = db.query(Patient).filter(Patient.id == pat_id).one()
            self.assertEqual(pat.medical_history, "Clinician verified local allergy note")
            outbox_types = {
                e.event_type
                for e in db.query(OutboxEvent)
                .filter(OutboxEvent.clinic_id == self.clinic_a_id)
                .all()
            }
            self.assertIn("connector.conflict.detected", outbox_types)
        finally:
            db.close()

        conflicts_resp = self.client.get(
            f"/api/v1/connections/{conn['id']}/records?reconciliation_status=conflict",
            headers=self.admin_a_headers,
        )
        self.assertEqual(conflicts_resp.status_code, 200)
        conflicts = conflicts_resp.json()
        self.assertEqual(len(conflicts), 1)
        self.assertIn("medical_history", conflicts[0]["conflict_details"]["changed_fields"])

        # Switching to source_wins reconciles cleanly on next sync
        self.assertEqual(
            self.client.patch(
                f"/api/v1/connections/{conn['id']}",
                headers=self.admin_a_headers,
                json={"conflict_policy": "source_wins"},
            ).status_code,
            200,
        )
        resolved = self.client.post(
            "/api/v1/sync/jobs",
            headers=self.admin_a_headers,
            json={"connection_id": conn["id"], "job_key": "conflict-step-3"},
        )
        self.assertEqual(resolved.status_code, 201)
        self.assertEqual(resolved.json()["status"], "succeeded")
        self.assertEqual(resolved.json()["conflict_count"], 0)

    def test_visible_sync_failure_and_paused_connection_rejection(self):
        conn = self._create_synthetic_connection(
            self.admin_a_headers,
            source_clinic_id="PMS-TIMEOUT-01",
            config={"simulate_failure": "timeout"},
        )
        failed = self.client.post(
            "/api/v1/sync/jobs",
            headers=self.admin_a_headers,
            json={"connection_id": conn["id"], "job_key": "fail-timeout-1"},
        )
        self.assertEqual(failed.status_code, 201)
        fb = failed.json()
        self.assertEqual(fb["status"], "failed")
        self.assertEqual(fb["error_code"], "UPSTREAM_TIMEOUT")
        self.assertTrue(fb["summary"]["retriable"])

        fetched = self.client.get(
            f"/api/v1/sync/jobs/{fb['id']}",
            headers=self.admin_a_headers,
        )
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["error_code"], "UPSTREAM_TIMEOUT")

        # Paused connection refuses sync with explicit CONNECTION_INACTIVE error
        self.assertEqual(
            self.client.patch(
                f"/api/v1/connections/{conn['id']}",
                headers=self.admin_a_headers,
                json={"status": "paused", "config": {"dataset_version": "v1"}},
            ).status_code,
            200,
        )
        paused_job = self.client.post(
            "/api/v1/sync/jobs",
            headers=self.admin_a_headers,
            json={"connection_id": conn["id"], "job_key": "fail-paused-1"},
        )
        self.assertEqual(paused_job.status_code, 201)
        self.assertEqual(paused_job.json()["status"], "failed")
        self.assertEqual(paused_job.json()["error_code"], "CONNECTION_INACTIVE")

    def test_cross_tenant_isolation_between_clinic_a_and_clinic_b(self):
        conn_a = self._create_synthetic_connection(self.admin_a_headers)
        job_a = self.client.post(
            "/api/v1/sync/jobs",
            headers=self.admin_a_headers,
            json={"connection_id": conn_a["id"], "job_key": "iso-job-a"},
        ).json()

        self.assertEqual(
            self.client.get("/api/v1/connections", headers=self.admin_b_headers).json(),
            [],
        )
        self.assertEqual(
            self.client.get("/api/v1/sync/jobs", headers=self.admin_b_headers).json(),
            [],
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/connections/{conn_a['id']}/test",
                headers=self.admin_b_headers,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/connections/{conn_a['id']}/records",
                headers=self.admin_b_headers,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/sync/jobs",
                headers=self.admin_b_headers,
                json={"connection_id": conn_a["id"], "job_key": "cross-tenant-attempt"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/sync/jobs/{job_a['id']}",
                headers=self.admin_b_headers,
            ).status_code,
            404,
        )
