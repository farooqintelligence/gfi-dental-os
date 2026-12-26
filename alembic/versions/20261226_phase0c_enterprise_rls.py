"""Enforce platform-admin RLS policies on enterprise tenant tables.

Revision ID: 20261226_phase0c_ent_rls
Revises: 20261224_phase1_model_gateway
Create Date: 2026-12-26

Notes:
- ``tenant_enterprises`` and ``enterprise_contracts`` have no ``clinic_id`` column
  and are accessible solely through ``SUPER_ADMIN`` routes in ``app/api/v1/enterprise.py``.
- Both tables are locked to ``FORCE ROW LEVEL SECURITY`` requiring transaction-local
  ``app.enterprise_admin = 'true'`` (set by ``bind_enterprise_admin`` after auth passes).
- Scopes policies directly to ``gfi_app_runtime`` when that role exists so Supabase
  ``anon`` and ``authenticated`` roles match zero policies.
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261226_phase0c_ent_rls"
down_revision: Union[str, None] = "20261224_phase1_model_gateway"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ENTERPRISE_TABLES: tuple[tuple[str, str], ...] = (
    ("tenant_enterprises", "enterprise_admin_only_tenant_enterprises"),
    ("enterprise_contracts", "enterprise_admin_only_enterprise_contracts"),
)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for table_name, policy_name in ENTERPRISE_TABLES:
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table_name} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {policy_name} ON public.{table_name}")
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gfi_app_runtime') THEN
                    EXECUTE $pol$
                        CREATE POLICY {policy_name}
                        ON public.{table_name}
                        FOR ALL
                        TO gfi_app_runtime
                        USING (coalesce(current_setting('app.enterprise_admin', true), '') = 'true')
                        WITH CHECK (coalesce(current_setting('app.enterprise_admin', true), '') = 'true')
                    $pol$;
                ELSE
                    EXECUTE $pol$
                        CREATE POLICY {policy_name}
                        ON public.{table_name}
                        FOR ALL
                        TO public
                        USING (coalesce(current_setting('app.enterprise_admin', true), '') = 'true')
                        WITH CHECK (coalesce(current_setting('app.enterprise_admin', true), '') = 'true')
                    $pol$;
                END IF;
            END
            $$
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for table_name, policy_name in reversed(ENTERPRISE_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {policy_name} ON public.{table_name}")
        op.execute(f"ALTER TABLE public.{table_name} NO FORCE ROW LEVEL SECURITY")
