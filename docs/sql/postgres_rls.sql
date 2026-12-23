-- GFI Dental OS — PostgreSQL Row-Level Security (RLS) Reference Policy Script
-- Mirrors alembic/versions/20261222_phase1b_outbox_and_rls.py
--
-- Requirements for effective enforcement:
--   1. Supabase's default `postgres` role typically has BYPASSRLS.
--      Live production enforcement requires connecting FastAPI as a dedicated
--      non-owner, NOBYPASSRLS application role (separate from the migration owner role).
--      FORCE ROW LEVEL SECURITY ensures even table owners obey policies when not BYPASSRLS.
--   2. Every authenticated clinic request transaction must call:
--      SELECT set_config('app.current_clinic_id', '<clinic_id>', true);
--      via app.core.database.set_postgres_tenant_context(db, clinic_id).
--   3. Missing/empty `app.current_clinic_id` evaluates to NULL -> fail-closed (0 rows).
--   4. Column type of `clinic_id` (and `clinics.id`) is PostgreSQL INTEGER.
--
-- Global platform tables intentionally excluded (SUPER_ADMIN only, no clinic_id):
--   - tenant_enterprises
--   - enterprise_contracts

-- Tenant root table (`clinics.id`)
ALTER TABLE clinics ENABLE ROW LEVEL SECURITY;
ALTER TABLE clinics FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_clinics ON clinics;
CREATE POLICY clinic_isolation_clinics ON clinics
  USING (id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

-- Tenant-scoped tables keyed by `clinic_id` (22 tables: 20 NOT NULL + 2 nullable)
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE users FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_users ON users;
CREATE POLICY clinic_isolation_users ON users
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE revoked_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE revoked_tokens FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_revoked_tokens ON revoked_tokens;
CREATE POLICY clinic_isolation_revoked_tokens ON revoked_tokens
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE refresh_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE refresh_sessions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_refresh_sessions ON refresh_sessions;
CREATE POLICY clinic_isolation_refresh_sessions ON refresh_sessions
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE patients ENABLE ROW LEVEL SECURITY;
ALTER TABLE patients FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_patients ON patients;
CREATE POLICY clinic_isolation_patients ON patients
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE appointments ENABLE ROW LEVEL SECURITY;
ALTER TABLE appointments FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_appointments ON appointments;
CREATE POLICY clinic_isolation_appointments ON appointments
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE treatment_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE treatment_plans FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_treatment_plans ON treatment_plans;
CREATE POLICY clinic_isolation_treatment_plans ON treatment_plans
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE telephony_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE telephony_calls FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_telephony_calls ON telephony_calls;
CREATE POLICY clinic_isolation_telephony_calls ON telephony_calls
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE security_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE security_audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_security_audit_logs ON security_audit_logs;
CREATE POLICY clinic_isolation_security_audit_logs ON security_audit_logs
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_audit_logs ON audit_logs;
CREATE POLICY clinic_isolation_audit_logs ON audit_logs
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE ecah_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ecah_audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_ecah_audit_logs ON ecah_audit_logs;
CREATE POLICY clinic_isolation_ecah_audit_logs ON ecah_audit_logs
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE claims_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE claims_audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_claims_audit_logs ON claims_audit_logs;
CREATE POLICY clinic_isolation_claims_audit_logs ON claims_audit_logs
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE license_review_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE license_review_audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_license_review_audit_logs ON license_review_audit_logs;
CREATE POLICY clinic_isolation_license_review_audit_logs ON license_review_audit_logs
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE branch_nodes ENABLE ROW LEVEL SECURITY;
ALTER TABLE branch_nodes FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_branch_nodes ON branch_nodes;
CREATE POLICY clinic_isolation_branch_nodes ON branch_nodes
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE branch_sync_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE branch_sync_audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_branch_sync_audit_logs ON branch_sync_audit_logs;
CREATE POLICY clinic_isolation_branch_sync_audit_logs ON branch_sync_audit_logs
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE inventory_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_items FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_inventory_items ON inventory_items;
CREATE POLICY clinic_isolation_inventory_items ON inventory_items
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE agent_execution_trace_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_execution_trace_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_agent_execution_trace_logs ON agent_execution_trace_logs;
CREATE POLICY clinic_isolation_agent_execution_trace_logs ON agent_execution_trace_logs
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE idempotency_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE idempotency_records FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_idempotency_records ON idempotency_records;
CREATE POLICY clinic_isolation_idempotency_records ON idempotency_records
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE insurance_claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE insurance_claims FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_insurance_claims ON insurance_claims;
CREATE POLICY clinic_isolation_insurance_claims ON insurance_claims
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE recall_campaigns ENABLE ROW LEVEL SECURITY;
ALTER TABLE recall_campaigns FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_recall_campaigns ON recall_campaigns;
CREATE POLICY clinic_isolation_recall_campaigns ON recall_campaigns
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE purchase_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_orders FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_purchase_orders ON purchase_orders;
CREATE POLICY clinic_isolation_purchase_orders ON purchase_orders
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE clinical_audits ENABLE ROW LEVEL SECURITY;
ALTER TABLE clinical_audits FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_clinical_audits ON clinical_audits;
CREATE POLICY clinic_isolation_clinical_audits ON clinical_audits
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);

ALTER TABLE outbox_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbox_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS clinic_isolation_outbox_events ON outbox_events;
CREATE POLICY clinic_isolation_outbox_events ON outbox_events
  USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);
