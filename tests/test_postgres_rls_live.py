"""Live PostgreSQL RLS enforcement tests executed under gfi_app_runtime (NOBYPASSRLS).

Skipped automatically when ``TEST_DATABASE_URL`` is unset (see ``tests/conftest.py``).
Executed in GitHub Actions against a live ``pgvector/pgvector:0.8.7-pg17`` container.
"""

from __future__ import annotations

import os
import uuid
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import normalize_database_url
from app.core.startup import verify_postgres_runtime_role
from app.models.enterprise_saas import EnterpriseContract, TenantEnterprise
from app.models.models import Clinic, Patient, User, VerificationStatus


def _sqlstate(exc: DBAPIError) -> str:
    return (
        getattr(exc.orig, "sqlstate", None)
        or getattr(exc.orig, "pgcode", None)
        or type(exc.orig).__name__
    )


def _owner_engine():
    dsn = os.environ["TEST_DATABASE_URL"].strip()
    return create_engine(normalize_database_url(dsn), pool_pre_ping=True)


def _try_nested(conn, fn):
    sp = conn.begin_nested()
    try:
        res = fn()
        sp.commit()
        return ("OK", res)
    except DBAPIError as exc:
        sp.rollback()
        return ("BLOCKED", _sqlstate(exc))


def _switch_to_runtime_role(conn) -> None:
    sp_set = conn.begin_nested()
    try:
        conn.execute(text("SET LOCAL ROLE gfi_app_runtime"))
        sp_set.commit()
        return
    except DBAPIError:
        sp_set.rollback()

    sp_grant = conn.begin_nested()
    try:
        conn.execute(text("GRANT gfi_app_runtime TO CURRENT_USER WITH SET TRUE"))
        sp_grant.commit()
    except DBAPIError:
        sp_grant.rollback()
        conn.execute(text("GRANT gfi_app_runtime TO CURRENT_USER"))
    conn.execute(text("SET LOCAL ROLE gfi_app_runtime"))


@pytest.mark.postgres
def test_runtime_role_direct_connection_and_startup_guard():
    """Verify gfi_app_runtime attributes, startup guard, and alembic_version denial."""
    owner_eng = _owner_engine()
    runtime_dsn = os.environ.get("TEST_RUNTIME_DATABASE_URL", "").strip()
    runtime_eng = (
        create_engine(normalize_database_url(runtime_dsn), pool_pre_ping=True)
        if runtime_dsn
        else None
    )
    try:
        with owner_eng.connect() as conn:
            role_row = conn.execute(
                text(
                    "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, "
                    "       rolbypassrls, rolreplication "
                    "FROM pg_roles WHERE rolname = 'gfi_app_runtime'"
                )
            ).mappings().one()
            assert role_row["rolcanlogin"] is True
            assert role_row["rolsuper"] is False
            assert role_row["rolcreatedb"] is False
            assert role_row["rolcreaterole"] is False
            assert role_row["rolbypassrls"] is False
            assert role_row["rolreplication"] is False

        with patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
            with pytest.raises(RuntimeError, match="bypasses RLS"):
                verify_postgres_runtime_role(owner_eng)

        if runtime_eng is not None:
            with patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
                info = verify_postgres_runtime_role(runtime_eng)
            assert info == {
                "role_name": "gfi_app_runtime",
                "is_superuser": False,
                "bypass_rls": False,
            }
            with runtime_eng.connect() as rconn:
                tx = rconn.begin()
                try:
                    assert _try_nested(
                        rconn,
                        lambda: rconn.execute(
                            text("SELECT COUNT(*) FROM public.alembic_version")
                        ).scalar(),
                    ) == ("BLOCKED", "42501")
                    tag = uuid.uuid4().hex[:8]
                    assert (
                        rconn.execute(
                            text("SELECT public.rls_email_exists(:email)"),
                            {"email": f"ci-missing-{tag}@example.test"},
                        ).scalar()
                        is False
                    )
                finally:
                    tx.rollback()
    finally:
        owner_eng.dispose()
        if runtime_eng is not None:
            runtime_eng.dispose()


@pytest.mark.postgres
def test_clinic_and_enterprise_rls_isolation_under_gfi_app_runtime():
    """Prove fail-closed clinic & enterprise-admin RLS in a rolled-back live transaction."""
    owner_eng = _owner_engine()
    tag = uuid.uuid4().hex[:10]
    synthetic_hash = f"ci-synthetic-hash-{tag}"
    try:
        with owner_eng.connect() as conn:
            tx = conn.begin()
            try:
                sess = Session(bind=conn)
                c1 = Clinic(
                    name=f"CI Clinic One {tag}",
                    license_number=f"CI1-{tag[:6].upper()}",
                    issuing_council="CI Dental Council",
                    verification_status=VerificationStatus.VERIFIED,
                    subscription_status="active",
                )
                c2 = Clinic(
                    name=f"CI Clinic Two {tag}",
                    license_number=f"CI2-{tag[:6].upper()}",
                    issuing_council="CI Dental Council",
                    verification_status=VerificationStatus.VERIFIED,
                    subscription_status="active",
                )
                sess.add_all([c1, c2])
                sess.flush()

                u1 = User(
                    clinic_id=c1.id,
                    email=f"u1-{tag}@example.test",
                    full_name="Clinic One Admin",
                    hashed_password=synthetic_hash,
                    role="CLINIC_ADMIN",
                    license_number=c1.license_number,
                    issuing_council=c1.issuing_council,
                    verification_status=VerificationStatus.VERIFIED,
                )
                p1 = Patient(
                    clinic_id=c1.id,
                    name=f"Patient One {tag}",
                    age=31,
                    gender="Other",
                    phone="5550101",
                )
                p2 = Patient(
                    clinic_id=c2.id,
                    name=f"Patient Two {tag}",
                    age=29,
                    gender="Other",
                    phone="5550102",
                )
                ent = TenantEnterprise(
                    name=f"CI DSO {tag}",
                    region="UAE",
                    compliance_framework="HIPAA_DPDP",
                )
                sess.add_all([u1, p1, p2, ent])
                sess.flush()
                sess.add(
                    EnterpriseContract(
                        tenant_id=ent.id,
                        contract_title=f"CI SLA {tag}",
                        sla_terms="99.9%",
                        status="Active",
                    )
                )
                sess.flush()

                c1_id, c2_id, ent_id = c1.id, c2.id, ent.id

                _switch_to_runtime_role(conn)
                assert conn.execute(text("SELECT current_user")).scalar_one() == "gfi_app_runtime"

                # 1. Clinic RLS: unset, empty, and malformed context fail closed
                conn.execute(text("RESET app.current_clinic_id"))
                assert conn.execute(text("SELECT COUNT(*) FROM public.patients")).scalar() == 0
                assert conn.execute(text("SELECT COUNT(*) FROM public.clinics")).scalar() == 0
                assert _try_nested(
                    conn,
                    lambda: conn.execute(
                        text(
                            "INSERT INTO public.patients (clinic_id, name, age, gender, phone) "
                            "VALUES (:cid, 'Denied', 30, 'Other', '5550199')"
                        ),
                        {"cid": c1_id},
                    ),
                ) == ("BLOCKED", "42501")

                conn.execute(text("SELECT set_config('app.current_clinic_id', '', true)"))
                assert conn.execute(text("SELECT COUNT(*) FROM public.patients")).scalar() == 0

                conn.execute(text("SELECT set_config('app.current_clinic_id', 'not-an-int', true)"))
                assert _try_nested(
                    conn,
                    lambda: conn.execute(text("SELECT COUNT(*) FROM public.patients")).scalar(),
                ) == ("BLOCKED", "22P02")

                # 2. Clinic 1 isolation: own read/write allowed, cross-tenant denied
                conn.execute(
                    text("SELECT set_config('app.current_clinic_id', :cid, true)"),
                    {"cid": str(c1_id)},
                )
                seen_c1 = conn.execute(
                    text("SELECT clinic_id FROM public.patients ORDER BY id")
                ).scalars().all()
                assert seen_c1 == [c1_id]
                assert (
                    conn.execute(
                        text(
                            "INSERT INTO public.patients (clinic_id, name, age, gender, phone) "
                            "VALUES (:cid, 'Allowed C1', 35, 'Other', '5550103')"
                        ),
                        {"cid": c1_id},
                    ).rowcount
                    == 1
                )
                assert _try_nested(
                    conn,
                    lambda: conn.execute(
                        text(
                            "INSERT INTO public.patients (clinic_id, name, age, gender, phone) "
                            "VALUES (:cid, 'Cross Tenant', 35, 'Other', '5550104')"
                        ),
                        {"cid": c2_id},
                    ),
                ) == ("BLOCKED", "42501")
                assert (
                    conn.execute(
                        text("UPDATE public.patients SET name = 'Mutated' WHERE clinic_id = :cid"),
                        {"cid": c2_id},
                    ).rowcount
                    == 0
                )

                # 3. Clinic 2 isolation: cannot see Clinic 1 rows
                conn.execute(
                    text("SELECT set_config('app.current_clinic_id', :cid, true)"),
                    {"cid": str(c2_id)},
                )
                assert (
                    conn.execute(
                        text("SELECT COUNT(*) FROM public.patients WHERE clinic_id = :cid"),
                        {"cid": c1_id},
                    ).scalar()
                    == 0
                )

                # 4. Enterprise admin RLS: fail closed unless app.enterprise_admin='true'
                conn.execute(text("RESET app.enterprise_admin"))
                assert (
                    conn.execute(
                        text("SELECT COUNT(*) FROM public.tenant_enterprises WHERE id = :id"),
                        {"id": ent_id},
                    ).scalar()
                    == 0
                )
                assert _try_nested(
                    conn,
                    lambda: conn.execute(
                        text(
                            "INSERT INTO public.tenant_enterprises "
                            "(name, region, compliance_framework, created_at) "
                            "VALUES (:n, 'IN', 'DPDP', CURRENT_TIMESTAMP)"
                        ),
                        {"n": f"Denied DSO {tag}"},
                    ),
                ) == ("BLOCKED", "42501")

                conn.execute(text("SELECT set_config('app.enterprise_admin', 'true', true)"))
                assert (
                    conn.execute(
                        text("SELECT COUNT(*) FROM public.tenant_enterprises WHERE id = :id"),
                        {"id": ent_id},
                    ).scalar()
                    == 1
                )
                assert (
                    conn.execute(
                        text("SELECT COUNT(*) FROM public.enterprise_contracts WHERE tenant_id = :id"),
                        {"id": ent_id},
                    ).scalar()
                    == 1
                )

                # 5. SECURITY DEFINER auth helpers & sequence allocation work as gfi_app_runtime
                assert (
                    conn.execute(
                        text("SELECT public.rls_lookup_clinic_id_by_user_email(:e)"),
                        {"e": f"u1-{tag}@example.test"},
                    ).scalar()
                    == c1_id
                )
                assert conn.execute(text("SELECT nextval('public.clinics_id_seq')")).scalar() > 0
                conn.execute(
                    text("SELECT public.rls_insert_anonymous_security_audit('CI_RLS_SMOKE', '127.0.0.1')")
                )
                assert _try_nested(
                    conn,
                    lambda: conn.execute(
                        text("SELECT COUNT(*) FROM public.alembic_version")
                    ).scalar(),
                ) == ("BLOCKED", "42501")
            finally:
                tx.rollback()
    finally:
        owner_eng.dispose()


@pytest.mark.postgres
def test_m2_connector_tables_rls_isolation_under_gfi_app_runtime():
    """Verify M2 Connector Gateway tables enforce clinic-scoped RLS under gfi_app_runtime."""
    from app.models.connectors import (
        ConnectorConnection,
        ConnectorSyncJob,
        ExternalRecord,
    )

    owner_eng = _owner_engine()
    tag = uuid.uuid4().hex[:10]
    try:
        with owner_eng.connect() as conn:
            tx = conn.begin()
            try:
                sess = Session(bind=conn)
                c1 = Clinic(
                    name=f"M2 RLS Clinic One {tag}",
                    license_number=f"M2A-{tag[:6].upper()}",
                    issuing_council="CI Dental Council",
                    verification_status=VerificationStatus.VERIFIED,
                    subscription_status="active",
                )
                c2 = Clinic(
                    name=f"M2 RLS Clinic Two {tag}",
                    license_number=f"M2B-{tag[:6].upper()}",
                    issuing_council="CI Dental Council",
                    verification_status=VerificationStatus.VERIFIED,
                    subscription_status="active",
                )
                sess.add_all([c1, c2])
                sess.flush()

                conn1 = ConnectorConnection(
                    clinic_id=c1.id,
                    provider="synthetic_pms",
                    display_name="Clinic 1 PMS",
                    auth_ref=f"synthetic://c1-{tag}",
                    source_clinic_id=f"EXT-C1-{tag}",
                    capabilities_json={"patient": {"read": True}},
                    config_json={},
                    status="active",
                )
                conn2 = ConnectorConnection(
                    clinic_id=c2.id,
                    provider="synthetic_pms",
                    display_name="Clinic 2 PMS",
                    auth_ref=f"synthetic://c2-{tag}",
                    source_clinic_id=f"EXT-C2-{tag}",
                    capabilities_json={"patient": {"read": True}},
                    config_json={},
                    status="active",
                )
                sess.add_all([conn1, conn2])
                sess.flush()

                sess.add_all(
                    [
                        ExternalRecord(
                            clinic_id=c1.id,
                            connection_id=conn1.id,
                            source_system="synthetic_pms",
                            entity_type="patient",
                            internal_id=101,
                            external_id=f"PAT-C1-{tag}",
                            source_clinic_id=conn1.source_clinic_id,
                            source_version="v1",
                            mapping_version="1.0.0",
                            payload_sha256="a" * 64,
                            reconciliation_status="reconciled",
                        ),
                        ExternalRecord(
                            clinic_id=c2.id,
                            connection_id=conn2.id,
                            source_system="synthetic_pms",
                            entity_type="patient",
                            internal_id=202,
                            external_id=f"PAT-C2-{tag}",
                            source_clinic_id=conn2.source_clinic_id,
                            source_version="v1",
                            mapping_version="1.0.0",
                            payload_sha256="b" * 64,
                            reconciliation_status="reconciled",
                        ),
                        ConnectorSyncJob(
                            clinic_id=c1.id,
                            connection_id=conn1.id,
                            job_key=f"m2-rls-c1-{tag}",
                            entity_types_json=["patient"],
                            status="succeeded",
                            summary_json={},
                        ),
                        ConnectorSyncJob(
                            clinic_id=c2.id,
                            connection_id=conn2.id,
                            job_key=f"m2-rls-c2-{tag}",
                            entity_types_json=["patient"],
                            status="succeeded",
                            summary_json={},
                        ),
                    ]
                )
                sess.flush()
                c1_id, c2_id = c1.id, c2.id

                _switch_to_runtime_role(conn)

                # Unset context fails closed across all 3 M2 tables
                conn.execute(text("RESET app.current_clinic_id"))
                for stmt in (
                    "SELECT COUNT(*) FROM public.connector_connections",
                    "SELECT COUNT(*) FROM public.external_records",
                    "SELECT COUNT(*) FROM public.connector_sync_jobs",
                ):
                    assert conn.execute(text(stmt)).scalar() == 0

                # Clinic 1 context sees only Clinic 1 rows and cannot write Clinic 2 rows
                conn.execute(
                    text("SELECT set_config('app.current_clinic_id', :cid, true)"),
                    {"cid": str(c1_id)},
                )
                for stmt in (
                    "SELECT clinic_id FROM public.connector_connections",
                    "SELECT clinic_id FROM public.external_records",
                    "SELECT clinic_id FROM public.connector_sync_jobs",
                ):
                    assert conn.execute(text(stmt)).scalars().all() == [c1_id]

                assert _try_nested(
                    conn,
                    lambda: conn.execute(
                        text(
                            "INSERT INTO public.connector_connections "
                            "(clinic_id, provider, display_name, auth_ref, source_clinic_id, "
                            " system_of_record_policy, conflict_policy, capabilities_json, "
                            " config_json, status, created_at, updated_at) "
                            "VALUES (:cid, 'synthetic_pms', 'Cross', 'synthetic://x', :scid, "
                            " 'external_authoritative', 'manual_review', '{}'::jsonb, '{}'::jsonb, "
                            " 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                        ),
                        {"cid": c2_id, "scid": f"CROSS-{tag}"},
                    ),
                ) == ("BLOCKED", "42501")

                # Clinic 2 context cannot see Clinic 1 rows
                conn.execute(
                    text("SELECT set_config('app.current_clinic_id', :cid, true)"),
                    {"cid": str(c2_id)},
                )
                for stmt in (
                    "SELECT COUNT(*) FROM public.connector_connections WHERE clinic_id = :cid",
                    "SELECT COUNT(*) FROM public.external_records WHERE clinic_id = :cid",
                    "SELECT COUNT(*) FROM public.connector_sync_jobs WHERE clinic_id = :cid",
                ):
                    assert conn.execute(text(stmt), {"cid": c1_id}).scalar() == 0
            finally:
                tx.rollback()
    finally:
        owner_eng.dispose()
@pytest.mark.postgres
def test_m3_m4_governance_tables_rls_isolation_under_gfi_app_runtime():
    """Verify M3/M4 governance tables enforce clinic-scoped RLS under gfi_app_runtime."""
    from datetime import datetime, timedelta, timezone

    from app.models.governance import (
        ActionVerification,
        AgentDefinition,
        ApprovalRequest,
        WorkflowRun,
    )

    owner_eng = _owner_engine()
    tag = uuid.uuid4().hex[:10]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with owner_eng.connect() as conn:
            tx = conn.begin()
            try:
                sess = Session(bind=conn)
                c1 = Clinic(
                    name=f"M4 RLS Clinic One {tag}",
                    license_number=f"M4A-{tag[:6].upper()}",
                    issuing_council="CI Dental Council",
                    verification_status=VerificationStatus.VERIFIED,
                    subscription_status="active",
                )
                c2 = Clinic(
                    name=f"M4 RLS Clinic Two {tag}",
                    license_number=f"M4B-{tag[:6].upper()}",
                    issuing_council="CI Dental Council",
                    verification_status=VerificationStatus.VERIFIED,
                    subscription_status="active",
                )
                sess.add_all([c1, c2])
                sess.flush()

                a1 = AgentDefinition(
                    clinic_id=c1.id,
                    agent_key=f"recall-{tag}",
                    display_name="Recall Agent",
                    autonomy_tier="L3",
                    allowed_tools_json=["recall.dispatch"],
                    requires_approval_actions_json=["recall.dispatch"],
                    enabled=True,
                )
                a2 = AgentDefinition(
                    clinic_id=c2.id,
                    agent_key=f"recall-{tag}",
                    display_name="Recall Agent",
                    autonomy_tier="L3",
                    allowed_tools_json=["recall.dispatch"],
                    requires_approval_actions_json=["recall.dispatch"],
                    enabled=True,
                )
                sess.add_all([a1, a2])
                sess.flush()

                req1 = ApprovalRequest(
                    clinic_id=c1.id,
                    action_type="recall.dispatch",
                    risk_level="high",
                    target_entity_type="appointment",
                    target_entity_id="1",
                    idempotency_key=f"appr-c1-{tag}",
                    status="pending",
                    expires_at=now + timedelta(hours=24),
                )
                req2 = ApprovalRequest(
                    clinic_id=c2.id,
                    action_type="recall.dispatch",
                    risk_level="high",
                    target_entity_type="appointment",
                    target_entity_id="2",
                    idempotency_key=f"appr-c2-{tag}",
                    status="pending",
                    expires_at=now + timedelta(hours=24),
                )
                sess.add_all([req1, req2])
                sess.flush()

                run1 = WorkflowRun(
                    clinic_id=c1.id,
                    workflow_key="recall.dispatch",
                    idempotency_key=f"wf-c1-{tag}",
                    approval_request_id=req1.id,
                    status="succeeded",
                    autonomy_tier="L3",
                    input_json={},
                    output_json={},
                )
                run2 = WorkflowRun(
                    clinic_id=c2.id,
                    workflow_key="recall.dispatch",
                    idempotency_key=f"wf-c2-{tag}",
                    approval_request_id=req2.id,
                    status="succeeded",
                    autonomy_tier="L3",
                    input_json={},
                    output_json={},
                )
                sess.add_all([run1, run2])
                sess.flush()

                sess.add_all(
                    [
                        ActionVerification(
                            clinic_id=c1.id,
                            workflow_run_id=run1.id,
                            entity_type="appointment",
                            external_id=f"EXT-C1-{tag}",
                            expected_status="Confirmed",
                            observed_status="Confirmed",
                            verified=True,
                            details_json={},
                        ),
                        ActionVerification(
                            clinic_id=c2.id,
                            workflow_run_id=run2.id,
                            entity_type="appointment",
                            external_id=f"EXT-C2-{tag}",
                            expected_status="Confirmed",
                            observed_status="Confirmed",
                            verified=True,
                            details_json={},
                        ),
                    ]
                )
                sess.flush()
                c1_id, c2_id = c1.id, c2.id

                _switch_to_runtime_role(conn)

                conn.execute(text("RESET app.current_clinic_id"))
                for stmt in (
                    "SELECT COUNT(*) FROM public.agent_definitions",
                    "SELECT COUNT(*) FROM public.approval_requests",
                    "SELECT COUNT(*) FROM public.workflow_runs",
                    "SELECT COUNT(*) FROM public.action_verifications",
                ):
                    assert conn.execute(text(stmt)).scalar() == 0

                conn.execute(
                    text("SELECT set_config('app.current_clinic_id', :cid, true)"),
                    {"cid": str(c1_id)},
                )
                for stmt in (
                    "SELECT clinic_id FROM public.agent_definitions",
                    "SELECT clinic_id FROM public.approval_requests",
                    "SELECT clinic_id FROM public.workflow_runs",
                    "SELECT clinic_id FROM public.action_verifications",
                ):
                    assert conn.execute(text(stmt)).scalars().all() == [c1_id]

                assert _try_nested(
                    conn,
                    lambda: conn.execute(
                        text(
                            "INSERT INTO public.approval_requests "
                            "(clinic_id, action_type, risk_level, target_entity_type, "
                            " target_entity_id, idempotency_key, status, expires_at, created_at) "
                            "VALUES (:cid, 'recall.dispatch', 'high', 'appointment', '9', "
                            " :idem, 'pending', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                        ),
                        {"cid": c2_id, "idem": f"cross-{tag}"},
                    ),
                ) == ("BLOCKED", "42501")
            finally:
                tx.rollback()
    finally:
        owner_eng.dispose()
