import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.core.model_gateway import (
    BudgetExceededError,
    CircuitBreakerRegistry,
    EgressBlockedError,
    EmbeddingRequest,
    GatewayRequest,
    ModelGateway,
    estimate_cost_usd_micros,
    validate_provider_base_url,
)
from app.core.model_gateway.providers import (
    ProviderCompletionResult,
    ProviderEmbeddingResult,
)
from app.models.model_gateway import LLMUsageLedger, TenantModelPolicy
from app.models.models import Clinic, VerificationStatus

REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeProvider:
    def __init__(self, name: str, *, fail: bool = False, response_text: str = '{"ok": true}'):
        self.name = name
        self.fail = fail
        self.response_text = response_text
        self.calls = 0

    async def complete_async(self, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("synthetic-upstream-timeout")
        return ProviderCompletionResult(
            text=self.response_text,
            prompt_tokens=1000,
            completion_tokens=500,
            total_tokens=1500,
        )

    def complete_sync(self, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("synthetic-upstream-timeout")
        return ProviderCompletionResult(
            text=self.response_text,
            prompt_tokens=400,
            completion_tokens=100,
            total_tokens=500,
        )

    def embed_sync(self, *, texts, dimension, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("synthetic-embed-error")
        return ProviderEmbeddingResult(
            vectors=[[0.1] * dimension for _ in texts],
            prompt_tokens=len(texts) * 10,
            total_tokens=len(texts) * 10,
        )


class Phase1ModelGatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.db = self.Session()
        self.clinic = Clinic(
            name="Gateway Test Clinic",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        self.db.add(self.clinic)
        self.db.commit()
        self.db.refresh(self.clinic)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_pricing_micro_usd_is_deterministic(self):
        # gemini-2.5-flash: $0.30 / 1M input + $2.50 / 1M output
        cost = estimate_cost_usd_micros(
            provider="gemini",
            model="gemini-2.5-flash",
            prompt_tokens=1_000_000,
            completion_tokens=1_000_000,
        )
        self.assertEqual(cost, 2_800_000)
        self.assertEqual(
            estimate_cost_usd_micros(
                provider="openai_compatible",
                model="llama3",
                prompt_tokens=5000,
                completion_tokens=1000,
            ),
            0,
        )

    def test_provider_base_url_validation(self):
        self.assertEqual(validate_provider_base_url("https://api.openai.com/v1"), "https://api.openai.com/v1")
        self.assertEqual(validate_provider_base_url("http://127.0.0.1:11434/v1"), "http://127.0.0.1:11434/v1")
        with self.assertRaises(Exception):
            validate_provider_base_url("http://external.example/v1")

    async def test_primary_success_records_phi_free_ledger_and_cost(self):
        primary = _FakeProvider("gemini", response_text='{"triage_level": "Green"}')
        gateway = ModelGateway(providers={"gemini": primary})
        secret_phi = "SENSITIVE_PATIENT_PHI_MARKER_9988"

        with patch.dict(os.environ, {"APP_ENV": "test", "DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "true"}):
            res = await gateway.complete(
                GatewayRequest(
                    clinic_id=self.clinic.id,
                    feature_name="ecah-triage",
                    contents=f"Patient notes containing {secret_phi}",
                    json_mode=True,
                ),
                db=self.db,
                commit_ledger=True,
            )

        self.assertEqual(res.provider, "gemini")
        self.assertFalse(res.fallback_used)
        self.assertEqual(res.total_tokens, 1500)
        self.assertGreater(res.cost_usd_micros, 0)

        rows = self.db.query(LLMUsageLedger).filter(LLMUsageLedger.clinic_id == self.clinic.id).all()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.status, "success")
        self.assertEqual(row.feature_name, "ecah-triage")
        self.assertEqual(row.cost_usd_micros, res.cost_usd_micros)
        serialized = repr(row.__dict__)
        self.assertNotIn(secret_phi, serialized)

    async def test_fallback_routing_and_circuit_breaker_trip_and_recovery(self):
        now_box = [100.0]
        breakers = CircuitBreakerRegistry(
            failure_threshold=2,
            cooldown_seconds=30.0,
            clock=lambda: now_box[0],
        )
        primary = _FakeProvider("gemini", fail=True)
        fallback = _FakeProvider("openai_compatible", fail=False, response_text='{"ok": "fallback"}')
        gateway = ModelGateway(
            providers={"gemini": primary, "openai_compatible": fallback},
            circuit_breakers=breakers,
        )

        self.db.add(
            TenantModelPolicy(
                clinic_id=self.clinic.id,
                primary_provider="gemini",
                primary_model="gemini-2.5-flash",
                fallback_routes_json=[{"provider": "openai_compatible", "model": "gpt-4o-mini"}],
                max_retries=1,
            )
        )
        self.db.commit()

        with patch.dict(os.environ, {"APP_ENV": "test", "DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "true"}):
            res1 = await gateway.complete(
                GatewayRequest(clinic_id=self.clinic.id, feature_name="claims-audit", contents="test"),
                db=self.db,
                commit_ledger=True,
            )
            self.assertTrue(res1.fallback_used)
            self.assertEqual(res1.provider, "openai_compatible")
            self.assertEqual(primary.calls, 2)  # 1 initial + 1 retry -> opens breaker at threshold=2

            # While breaker is open, primary must not be called at all.
            res2 = await gateway.complete(
                GatewayRequest(clinic_id=self.clinic.id, feature_name="claims-audit", contents="test2"),
                db=self.db,
                commit_ledger=True,
            )
            self.assertTrue(res2.fallback_used)
            self.assertEqual(primary.calls, 2)

            # Advance past cooldown and restore primary.
            now_box[0] += 35.0
            primary.fail = False
            res3 = await gateway.complete(
                GatewayRequest(clinic_id=self.clinic.id, feature_name="claims-audit", contents="test3"),
                db=self.db,
                commit_ledger=True,
            )
            self.assertFalse(res3.fallback_used)
            self.assertEqual(res3.provider, "gemini")
            self.assertEqual(primary.calls, 3)

    async def test_budget_and_egress_guardrails_block_provider_calls(self):
        primary = _FakeProvider("gemini")
        gateway = ModelGateway(providers={"gemini": primary})

        # 1. Global egress disabled
        with patch.dict(os.environ, {"APP_ENV": "test", "DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "false"}):
            with self.assertRaises(EgressBlockedError):
                await gateway.complete(
                    GatewayRequest(clinic_id=self.clinic.id, feature_name="voice", contents="hi"),
                    db=self.db,
                    commit_ledger=True,
                )
        self.assertEqual(primary.calls, 0)

        # 2. Tenant-level egress disabled
        policy = TenantModelPolicy(
            clinic_id=self.clinic.id,
            allow_external_egress=False,
            daily_budget_usd_micros=100,
        )
        self.db.add(policy)
        self.db.commit()

        with patch.dict(os.environ, {"APP_ENV": "test", "DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "true"}):
            with self.assertRaises(EgressBlockedError):
                await gateway.complete(
                    GatewayRequest(clinic_id=self.clinic.id, feature_name="voice", contents="hi"),
                    db=self.db,
                    commit_ledger=True,
                )
        self.assertEqual(primary.calls, 0)

        # 3. Enable tenant egress, seed spend >= daily_budget_usd_micros
        policy.allow_external_egress = True
        self.db.add(
            LLMUsageLedger(
                clinic_id=self.clinic.id,
                request_id="seed-spend-1",
                feature_name="seed",
                operation_type="completion",
                provider="gemini",
                model="gemini-2.5-flash",
                fallback_used=False,
                attempt_count=1,
                status="success",
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
                cost_usd_micros=100,
                latency_ms=10,
            )
        )
        self.db.commit()

        with patch.dict(os.environ, {"APP_ENV": "test", "DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "true"}):
            with self.assertRaises(BudgetExceededError):
                await gateway.complete(
                    GatewayRequest(clinic_id=self.clinic.id, feature_name="voice", contents="hi"),
                    db=self.db,
                    commit_ledger=True,
                )
        self.assertEqual(primary.calls, 0)

    def test_sync_completion_and_embeddings(self):
        primary = _FakeProvider("gemini", response_text="rewritten query")
        gateway = ModelGateway(providers={"gemini": primary})
        with patch.dict(os.environ, {"APP_ENV": "test", "DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "true"}):
            sync_res = gateway.complete_sync(
                GatewayRequest(clinic_id=self.clinic.id, feature_name="rag-rewrite", contents="q"),
                db=self.db,
                commit_ledger=True,
            )
            emb_res = gateway.embed_sync(
                EmbeddingRequest(
                    clinic_id=self.clinic.id,
                    feature_name="rag-ingest",
                    texts=["chunk 1", "chunk 2"],
                    dimension=8,
                ),
                db=self.db,
                commit_ledger=True,
            )
        self.assertEqual(sync_res.text, "rewritten query")
        self.assertEqual(len(emb_res.vectors), 2)
        self.assertEqual(len(emb_res.vectors[0]), 8)

    def test_alembic_model_gateway_migration_sqlite_and_offline_postgres_rls(self):
        with tempfile.TemporaryDirectory(prefix="gfi-gateway-alembic-") as tmpdir:
            sqlite_url = f"sqlite:///{Path(tmpdir) / 'gw.db'}"
            env = os.environ.copy()
            env["APP_ENV"] = "test"
            env["DATABASE_URL"] = sqlite_url
            env["GFI_INIT_DATABASE"] = "false"

            up = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(up.returncode, 0, msg=up.stderr + up.stdout)
            eng = create_engine(sqlite_url)
            try:
                tables = set(inspect(eng).get_table_names())
                self.assertIn("tenant_model_policies", tables)
                self.assertIn("llm_usage_ledger", tables)
            finally:
                eng.dispose()

            pg_env = os.environ.copy()
            pg_env["APP_ENV"] = "test"
            pg_env["DATABASE_URL"] = "postgresql+psycopg://offline_user:offline_pass@localhost:5432/gfi_offline"
            pg_env["GFI_INIT_DATABASE"] = "false"

            sql_proc = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
                cwd=REPO_ROOT,
                env=pg_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(sql_proc.returncode, 0, msg=sql_proc.stderr + sql_proc.stdout)
            sql = sql_proc.stdout
            self.assertNotIn(";;", sql)
            for table in ("tenant_model_policies", "llm_usage_ledger"):
                self.assertIn(f"CREATE TABLE {table}", sql)
                self.assertIn(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", sql)
                self.assertIn(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY", sql)
                self.assertIn(f"CREATE POLICY clinic_isolation_{table} ON {table}", sql)
                self.assertIn(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table} TO gfi_app_runtime", sql)
