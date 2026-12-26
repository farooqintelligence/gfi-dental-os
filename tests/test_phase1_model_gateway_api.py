import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.model_gateway import LLMUsageLedger
from app.models.models import Clinic, User, VerificationStatus


class Phase1ModelGatewayApiTests(unittest.TestCase):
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
            ca = Clinic(name="Clinic A", verification_status=st, subscription_status="active")
            cb = Clinic(name="Clinic B", verification_status=st, subscription_status="active")
            db.add_all([ca, cb])
            db.flush()
            pw = get_password_hash("StrongPass!123")
            u1 = User(
                clinic_id=ca.id,
                email="a@a.test",
                full_name="Admin A",
                hashed_password=pw,
                role="CLINIC_ADMIN",
                verification_status=st,
            )
            u2 = User(
                clinic_id=ca.id,
                email="d@a.test",
                full_name="Doc A",
                hashed_password=pw,
                role="DENTIST",
                verification_status=st,
            )
            u3 = User(
                clinic_id=cb.id,
                email="b@b.test",
                full_name="Admin B",
                hashed_password=pw,
                role="CLINIC_ADMIN",
                verification_status=st,
            )
            db.add_all([u1, u2, u3])
            db.commit()
            self.ca_id, self.cb_id = ca.id, cb.id
            self.ha = self._hdr(u1, ca.id)
            self.hd = self._hdr(u2, ca.id)
            self.hb = self._hdr(u3, cb.id)
        finally:
            db.close()

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()

    def _hdr(self, user: User, clinic_id: int) -> dict[str, str]:
        token = create_access_token(
            {"sub": user.email, "role": user.role, "clinic_id": clinic_id}
        )
        return {"Authorization": f"Bearer {token}"}

    def test_non_admin_denied_policy_and_usage(self):
        self.assertEqual(
            self.client.get("/api/v1/ai-gateway/policy", headers=self.hd).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/ai-gateway/usage", headers=self.hd).status_code,
            403,
        )

    def test_policy_crud_validation_and_tenant_isolation(self):
        r0 = self.client.get("/api/v1/ai-gateway/policy", headers=self.ha)
        self.assertEqual(r0.status_code, 200)
        self.assertFalse(r0.json()["is_custom"])

        bad = {
            "fallback_routes": [
                {
                    "provider": "openai_compatible",
                    "model": "gpt-4o-mini",
                    "base_url": "http://evil.example/v1",
                }
            ]
        }
        self.assertEqual(
            self.client.put(
                "/api/v1/ai-gateway/policy", headers=self.ha, json=bad
            ).status_code,
            422,
        )

        good = {
            "primary_provider": "gemini",
            "primary_model": "gemini-2.5-pro",
            "fallback_routes": [
                {
                    "provider": "openai_compatible",
                    "model": "gpt-4o-mini",
                    "base_url": "https://api.openai.com/v1",
                }
            ],
            "timeout_seconds": 15,
            "max_retries": 2,
            "daily_budget_usd_micros": 5_000_000,
            "monthly_budget_usd_micros": 50_000_000,
        }
        r1 = self.client.put(
            "/api/v1/ai-gateway/policy", headers=self.ha, json=good
        )
        self.assertEqual(r1.status_code, 200, msg=r1.text)
        self.assertTrue(r1.json()["is_custom"])
        self.assertEqual(r1.json()["primary_model"], "gemini-2.5-pro")

        rb = self.client.get("/api/v1/ai-gateway/policy", headers=self.hb)
        self.assertEqual(rb.status_code, 200)
        self.assertFalse(rb.json()["is_custom"])

    def test_usage_summary_aggregates_and_isolates_tenants(self):
        db = self.Session()
        try:
            def row(cid, rid, feat, prov, model, fb, att, pt, ct, cost, ms):
                return LLMUsageLedger(
                    clinic_id=cid,
                    request_id=rid,
                    feature_name=feat,
                    operation_type="json_completion",
                    provider=prov,
                    model=model,
                    fallback_used=fb,
                    attempt_count=att,
                    status="success",
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    total_tokens=pt + ct,
                    cost_usd_micros=cost,
                    latency_ms=ms,
                )

            db.add_all([
                row(self.ca_id, "a-1", "claims-audit", "gemini", "gemini-2.5-flash", False, 1, 1000, 200, 800, 120),
                row(self.ca_id, "a-2", "telephony-triage", "openai_compatible", "gpt-4o-mini", True, 2, 500, 100, 135, 210),
                row(self.cb_id, "b-1", "ecah-triage", "gemini", "gemini-2.5-flash", False, 1, 9000, 1000, 5200, 300),
            ])
            db.commit()
        finally:
            db.close()

        ra = self.client.get("/api/v1/ai-gateway/usage", headers=self.ha)
        self.assertEqual(ra.status_code, 200)
        ua = ra.json()
        self.assertEqual(ua["total_requests"], 2)
        self.assertEqual(ua["fallback_requests"], 1)
        self.assertEqual(ua["total_cost_usd_micros"], 935)
        self.assertEqual({e["request_id"] for e in ua["recent_entries"]}, {"a-1", "a-2"})

        rb = self.client.get("/api/v1/ai-gateway/usage", headers=self.hb)
        self.assertEqual(rb.status_code, 200)
        ub = rb.json()
        self.assertEqual(ub["total_requests"], 1)
        self.assertEqual([e["request_id"] for e in ub["recent_entries"]], ["b-1"])