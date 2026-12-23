"""Offline verification tests for Phase 1B Production Database Foundation."""
from decimal import Decimal
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

_temp_db_dir = tempfile.TemporaryDirectory(prefix="gfi-db-foundation-tests-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{os.path.join(_temp_db_dir.name, 'foundation.db')}")

from app.core.config import get_database_url
from app.core.database import Base, set_postgres_tenant_context
from app.core.startup import initialize_database_for_startup
from app.models.models import (
    Clinic,
    OutboxEvent,
    Patient,
    TreatmentPlan,
    VerificationStatus,
)
from app.schemas.schemas import TreatmentPlanCreate, TreatmentPlanResponse
from app.services.outbox import enqueue_outbox_event
from app.workforce.models import WorkforceBase

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_CORE_TABLES = {
    "clinics",
    "users",
    "revoked_tokens",
    "refresh_sessions",
    "patients",
    "appointments",
    "treatment_plans",
    "telephony_calls",
    "security_audit_logs",
    "audit_logs",
    "ecah_audit_logs",
    "claims_audit_logs",
    "license_review_audit_logs",
    "branch_nodes",
    "branch_sync_audit_logs",
    "inventory_items",
    "agent_execution_trace_logs",
    "idempotency_records",
    "insurance_claims",
    "recall_campaigns",
    "purchase_orders",
    "clinical_audits",
    "tenant_enterprises",
    "enterprise_contracts",
    "outbox_events",
}

WORKFORCE_TABLES = {
    "workforce_agents",
    "workforce_tasks",
    "workforce_agent_permissions",
    "workforce_approvals",
    "workforce_executions",
}


class DatabaseFoundationTests(unittest.TestCase):
    def _run_alembic(self, args: list[str], database_url: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["APP_ENV"] = "test"
        env["DATABASE_URL"] = database_url
        env["GFI_INIT_DATABASE"] = "false"
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_url_normalization_rewrites_bare_postgres_and_preserves_explicit_driver(self):
        for app_env in ("development", "test", "staging", "production"):
            with patch.dict(
                os.environ,
                {"APP_ENV": app_env, "DATABASE_URL": "postgresql://u:p@db.example:5432/gfi"},
            ):
                self.assertEqual(
                    get_database_url(),
                    "postgresql+psycopg://u:p@db.example:5432/gfi",
                )
            with patch.dict(
                os.environ,
                {"APP_ENV": app_env, "DATABASE_URL": "postgres://u:p@db.example:5432/gfi"},
            ):
                self.assertEqual(
                    get_database_url(),
                    "postgresql+psycopg://u:p@db.example:5432/gfi",
                )
            with patch.dict(
                os.environ,
                {"APP_ENV": app_env, "DATABASE_URL": "postgresql+psycopg://u:p@db.example:5432/gfi"},
            ):
                self.assertEqual(
                    get_database_url(),
                    "postgresql+psycopg://u:p@db.example:5432/gfi",
                )

    def test_alembic_handles_percent_encoded_passwords_without_printing_secret(self):
        encoded_secret = "p%40ss%21w0rd%25secret"
        result = self._run_alembic(
            ["upgrade", "head", "--sql"],
            f"postgresql://offline_user:{encoded_secret}@localhost:5432/gfi_offline",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)
        self.assertNotIn(encoded_secret, result.stdout + result.stderr)
        self.assertIn("CREATE TABLE outbox_events", result.stdout)

    def test_gfi_init_database_false_skips_auto_create(self):
        with patch.dict(os.environ, {"APP_ENV": "development", "GFI_INIT_DATABASE": "false"}):
            with patch.object(Base.metadata, "create_all") as create_all_mock:
                initialize_database_for_startup()
                create_all_mock.assert_not_called()

    def test_empty_sqlite_alembic_upgrade_head_creates_all_core_tables(self):
        with tempfile.TemporaryDirectory(prefix="gfi-alembic-sqlite-") as tmpdir:
            db_path = Path(tmpdir) / "empty_baseline.db"
            db_url = f"sqlite:///{db_path}"
            result = self._run_alembic(["upgrade", "head"], db_url)
            self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)

            engine = create_engine(db_url)
            try:
                inspector = inspect(engine)
                tables = set(inspector.get_table_names())
                self.assertTrue(EXPECTED_CORE_TABLES.issubset(tables))
                self.assertTrue(WORKFORCE_TABLES.isdisjoint(tables))

                enterprise_indexes = {
                    idx["name"]: idx["unique"] for idx in inspector.get_indexes("tenant_enterprises")
                }
                self.assertTrue(enterprise_indexes.get("ix_tenant_enterprises_name"))

                patient_uniques = {uc["name"] for uc in inspector.get_unique_constraints("patients")}
                self.assertIn("uq_patients_id_clinic", patient_uniques)

                treatment_uniques = {
                    uc["name"] for uc in inspector.get_unique_constraints("treatment_plans")
                }
                self.assertIn("uq_treatment_plans_id_clinic", treatment_uniques)

                outbox_indexes = {idx["name"] for idx in inspector.get_indexes("outbox_events")}
                self.assertIn("ix_outbox_events_event_id", outbox_indexes)
                self.assertIn("ix_outbox_events_status_next_attempt_at", outbox_indexes)
                self.assertIn("ix_outbox_events_clinic_id_created_at", outbox_indexes)
            finally:
                engine.dispose()

    def test_offline_postgres_ddl_contains_numeric_money_outbox_jsonb_and_rls(self):
        result = self._run_alembic(
            ["upgrade", "head", "--sql"],
            "postgresql+psycopg://offline_user:offline_pass@localhost:5432/gfi_offline",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)
        sql = result.stdout
        self.assertIn("NUMERIC(12, 2)", sql)
        self.assertIn("ck_treatment_plans_cost_non_negative", sql)
        self.assertIn("CREATE TABLE outbox_events", sql)
        self.assertIn("JSONB", sql)
        self.assertIn("ck_outbox_events_status", sql)
        self.assertIn("ix_outbox_events_status_next_attempt_at", sql)
        self.assertIn("ix_outbox_events_clinic_id_created_at", sql)
        self.assertIn("ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("FORCE ROW LEVEL SECURITY", sql)
        self.assertIn("NULLIF(current_setting('app.current_clinic_id', true), '')::integer", sql)
        self.assertIn("CREATE POLICY clinic_isolation_clinics ON clinics", sql)
        self.assertIn("CREATE POLICY clinic_isolation_patients ON patients", sql)
        self.assertIn("CREATE POLICY clinic_isolation_outbox_events ON outbox_events", sql)
        self.assertIn("uq_patients_id_clinic", sql)
        self.assertIn("ix_tenant_enterprises_name", sql)
        self.assertNotIn(";;", sql)
        self.assertNotIn("clinic_isolation_tenant_enterprises", sql)
        self.assertNotIn("clinic_isolation_enterprise_contracts", sql)

    def test_treatment_plan_cost_decimal_precision_and_non_negative_check(self):
        with tempfile.TemporaryDirectory(prefix="gfi-money-") as tmpdir:
            db_path = Path(tmpdir) / "money.db"
            engine = create_engine(f"sqlite:///{db_path}")
            try:
                Base.metadata.create_all(bind=engine)
                session_factory = sessionmaker(bind=engine)
                db = session_factory()
                try:
                    clinic = Clinic(
                        name="Decimal Clinic",
                        license_number="DEC-1001",
                        issuing_council="Test Council",
                        verification_status=VerificationStatus.VERIFIED,
                        subscription_status="active",
                    )
                    db.add(clinic)
                    db.flush()
                    patient = Patient(
                        clinic_id=clinic.id,
                        name="Synthetic Patient",
                        age=30,
                        gender="F",
                        phone="+15550001111",
                    )
                    db.add(patient)
                    db.flush()

                    exact_cost = Decimal("0.10") + Decimal("0.20")
                    self.assertEqual(exact_cost, Decimal("0.30"))
                    schema_in = TreatmentPlanCreate(
                        patient_id=patient.id,
                        diagnosis="Synthetic caries",
                        procedure_name="Restoration",
                        cost=exact_cost,
                    )
                    plan = TreatmentPlan(clinic_id=clinic.id, **schema_in.model_dump())
                    db.add(plan)
                    db.commit()
                    db.refresh(plan)

                    self.assertEqual(Decimal(str(plan.cost)), Decimal("0.30"))
                    resp = TreatmentPlanResponse.model_validate(plan)
                    self.assertEqual(resp.cost, Decimal("0.30"))
                    self.assertEqual(resp.model_dump(mode="json")["cost"], "0.30")

                    # Negative cost must be rejected by the DB CheckConstraint too.
                    db.add(
                        TreatmentPlan(
                            clinic_id=clinic.id,
                            patient_id=patient.id,
                            diagnosis="Invalid negative",
                            procedure_name="Restoration",
                            cost=Decimal("-1.00"),
                        )
                    )
                    with self.assertRaises(IntegrityError):
                        db.commit()
                    db.rollback()
                finally:
                    db.close()
            finally:
                engine.dispose()

    def test_transactional_outbox_atomicity_uniqueness_status_and_phi_guard(self):
        with tempfile.TemporaryDirectory(prefix="gfi-outbox-") as tmpdir:
            db_path = Path(tmpdir) / "outbox.db"
            engine = create_engine(f"sqlite:///{db_path}")
            try:
                Base.metadata.create_all(bind=engine)
                session_factory = sessionmaker(bind=engine)
                db = session_factory()
                try:
                    clinic = Clinic(
                        name="Outbox Clinic",
                        license_number="OBX-1001",
                        issuing_council="Test Council",
                        verification_status=VerificationStatus.VERIFIED,
                        subscription_status="active",
                    )
                    db.add(clinic)
                    db.commit()
                    clinic_id = clinic.id

                    # Rollback removes BOTH domain mutation and staged outbox row
                    patient = Patient(
                        clinic_id=clinic_id,
                        name="Rollback Patient",
                        age=28,
                        gender="M",
                        phone="+15550002222",
                    )
                    db.add(patient)
                    db.flush()
                    enqueue_outbox_event(
                        db,
                        clinic_id=clinic_id,
                        event_id="evt-rollback-001",
                        event_type="patient.created",
                        aggregate_type="patient",
                        aggregate_id=patient.id,
                        payload={"record_created": True},
                    )
                    db.rollback()
                    self.assertEqual(db.query(OutboxEvent).count(), 0)
                    self.assertEqual(db.query(Patient).count(), 0)

                    # Commit persists both atomically
                    patient_ok = Patient(
                        clinic_id=clinic_id,
                        name="Committed Patient",
                        age=28,
                        gender="M",
                        phone="+15550003333",
                    )
                    db.add(patient_ok)
                    db.flush()
                    enqueue_outbox_event(
                        db,
                        clinic_id=clinic_id,
                        event_id="evt-commit-001",
                        event_type="patient.created",
                        aggregate_type="patient",
                        aggregate_id=patient_ok.id,
                        payload={"record_created": True},
                    )
                    db.commit()
                    row = db.query(OutboxEvent).one()
                    self.assertEqual(row.payload, {"record_created": True})
                    self.assertEqual(row.status, "pending")
                    self.assertEqual(db.query(Patient).count(), 1)

                    # Duplicate event_id is rejected on flush
                    with self.assertRaises(IntegrityError):
                        enqueue_outbox_event(
                            db,
                            clinic_id=clinic_id,
                            event_id="evt-commit-001",
                            event_type="patient.created",
                            aggregate_type="patient",
                            aggregate_id=patient_ok.id,
                            payload={},
                        )
                    db.rollback()

                    # Invalid status is rejected by CheckConstraint
                    db.add(
                        OutboxEvent(
                            clinic_id=clinic_id,
                            event_id="evt-bad-status-001",
                            aggregate_type="patient",
                            aggregate_id=str(patient_ok.id),
                            event_type="patient.created",
                            payload={},
                            status="unknown_state",
                        )
                    )
                    with self.assertRaises(IntegrityError):
                        db.commit()
                    db.rollback()

                    # Forbidden PHI/secret metadata keys are rejected
                    with self.assertRaises(ValueError):
                        enqueue_outbox_event(
                            db,
                            clinic_id=clinic_id,
                            event_id="evt-phi-001",
                            event_type="patient.created",
                            aggregate_type="patient",
                            aggregate_id=patient_ok.id,
                            payload={"patient_name": "Should Never Be Stored"},
                        )
                finally:
                    db.close()
            finally:
                engine.dispose()

    def test_set_postgres_tenant_context_sqlite_noop_and_validation(self):
        engine = create_engine("sqlite:///:memory:")
        try:
            session_factory = sessionmaker(bind=engine)
            db = session_factory()
            try:
                set_postgres_tenant_context(db, 42)
                for invalid in (0, -5, True, False, "42", None):
                    with self.assertRaises(ValueError):
                        set_postgres_tenant_context(db, invalid)  # type: ignore[arg-type]
            finally:
                db.close()
        finally:
            engine.dispose()

    def test_workforce_metadata_remains_strictly_isolated(self):
        core_tables = set(Base.metadata.tables.keys())
        workforce_tables = set(WorkforceBase.metadata.tables.keys())
        self.assertTrue(EXPECTED_CORE_TABLES.issubset(core_tables))
        self.assertEqual(workforce_tables, WORKFORCE_TABLES)
        self.assertTrue(core_tables.isdisjoint(workforce_tables))


if __name__ == "__main__":
    unittest.main()
