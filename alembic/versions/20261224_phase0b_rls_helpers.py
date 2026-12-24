"""Add narrow SECURITY DEFINER helpers for runtime RLS enforcement.

Revision ID: 20261224_phase0b_rls_helpers
Revises: 20261223_phase1c_rag_rls
Create Date: 2026-12-24

Notes:
- Enables FastAPI to run as a non-owner, ``NOBYPASSRLS`` role (``gfi_app_runtime``)
  without weakening ``FORCE ROW LEVEL SECURITY`` policies on tenant tables.
- Every function pins ``search_path = public, pg_temp``, revokes ``EXECUTE`` from
  ``PUBLIC``, and grants ``EXECUTE`` to ``gfi_app_runtime`` when that role exists.
- License review queue helpers omit ``hashed_password`` and remain gated by
  ``verify_license_reviewer`` (``SUPER_ADMIN``) at the FastAPI boundary.
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261224_phase0b_rls_helpers"
down_revision: Union[str, None] = "20261223_phase1c_rag_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FUNCTION_SIGNATURES: tuple[str, ...] = (
    "public.rls_email_exists(text)",
    "public.rls_clinic_license_exists(text)",
    "public.rls_lookup_clinic_id_by_user_email(text)",
    "public.rls_lookup_clinic_id_by_refresh_jti(text)",
    "public.rls_lookup_active_clinic_id_by_mobile(text)",
    "public.rls_lookup_clinic_id_by_user_id(integer)",
    "public.rls_insert_anonymous_security_audit(text, text)",
    "public.rls_list_license_review_accounts(text, integer, integer)",
    "public.rls_list_license_review_audit(integer)",
)

CREATE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE OR REPLACE FUNCTION public.rls_email_exists(p_email text)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT EXISTS (SELECT 1 FROM public.users u WHERE u.email = p_email);
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_clinic_license_exists(p_license_number text)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT EXISTS (SELECT 1 FROM public.clinics c WHERE c.license_number = p_license_number);
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_lookup_clinic_id_by_user_email(p_email text)
    RETURNS integer
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT u.clinic_id FROM public.users u WHERE u.email = p_email LIMIT 1;
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_lookup_clinic_id_by_refresh_jti(p_jti text)
    RETURNS integer
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT rs.clinic_id FROM public.refresh_sessions rs WHERE rs.jti = p_jti LIMIT 1;
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_lookup_active_clinic_id_by_mobile(p_mobile text)
    RETURNS integer
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT c.id
        FROM public.clinics c
        WHERE c.registered_mobile = p_mobile
          AND c.subscription_status = 'active'
          AND upper(c.verification_status::text) = 'VERIFIED'
        LIMIT 1;
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_lookup_clinic_id_by_user_id(p_user_id integer)
    RETURNS integer
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT u.clinic_id FROM public.users u WHERE u.id = p_user_id LIMIT 1;
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_insert_anonymous_security_audit(
        p_event_type text,
        p_ip_address text
    )
    RETURNS void
    LANGUAGE plpgsql
    VOLATILE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
    BEGIN
        IF p_event_type IS NULL OR btrim(p_event_type) = '' THEN
            RAISE EXCEPTION 'event_type must not be empty';
        END IF;
        INSERT INTO public.security_audit_logs
            (user_id, clinic_id, event_type, ip_address, created_at)
        VALUES
            (
                NULL,
                NULL,
                p_event_type,
                left(coalesce(nullif(btrim(p_ip_address), ''), 'unknown'), 64),
                timezone('UTC', now())
            );
    END;
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_list_license_review_accounts(
        p_status text,
        p_skip integer,
        p_limit integer
    )
    RETURNS TABLE (
        user_id integer,
        clinic_id integer,
        email text,
        full_name text,
        clinic_name text,
        license_number text,
        issuing_council text,
        user_status text,
        clinic_status text,
        license_certificate_path text,
        created_at timestamp without time zone
    )
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT
            u.id,
            c.id,
            u.email::text,
            u.full_name::text,
            c.name::text,
            coalesce(u.license_number, '')::text,
            coalesce(u.issuing_council, '')::text,
            u.verification_status::text,
            c.verification_status::text,
            u.license_certificate_path::text,
            u.created_at
        FROM public.users u
        JOIN public.clinics c ON c.id = u.clinic_id
        WHERE upper(u.verification_status::text) = upper(p_status)
        ORDER BY u.created_at ASC
        OFFSET GREATEST(coalesce(p_skip, 0), 0)
        LIMIT LEAST(GREATEST(coalesce(p_limit, 100), 1), 200);
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.rls_list_license_review_audit(p_limit integer)
    RETURNS TABLE (
        id integer,
        user_id integer,
        clinic_id integer,
        reviewer_id text,
        previous_status text,
        new_status text,
        review_reason text,
        ip_address text,
        created_at timestamp without time zone
    )
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = public, pg_temp
    AS $$
        SELECT
            a.id,
            a.user_id,
            a.clinic_id,
            a.reviewer_id::text,
            a.previous_status::text,
            a.new_status::text,
            a.review_reason::text,
            a.ip_address::text,
            a.created_at
        FROM public.license_review_audit_logs a
        ORDER BY a.created_at DESC
        LIMIT LEAST(GREATEST(coalesce(p_limit, 50), 1), 200);
    $$
    """,
)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for stmt in CREATE_STATEMENTS:
        op.execute(stmt)

    for sig in FUNCTION_SIGNATURES:
        op.execute(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC")
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gfi_app_runtime') THEN
                    EXECUTE 'GRANT EXECUTE ON FUNCTION {sig} TO gfi_app_runtime';
                END IF;
            END
            $$
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for sig in reversed(FUNCTION_SIGNATURES):
        op.execute(f"DROP FUNCTION IF EXISTS {sig}")
