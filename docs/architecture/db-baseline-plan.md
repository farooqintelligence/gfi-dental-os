# Database Baseline & Multi-Tenant Evolution Plan

**Status:** Phase 1B implemented locally (Alembic baseline chain, `Numeric(12, 2)` money precision, `outbox_events`, PostgreSQL RLS migration + `docs/sql/postgres_rls.sql`, and `set_postgres_tenant_context()`). Live PostgreSQL/Supabase rollout remains **pending** rotation of the previously exposed Supabase credential (see [../../SECURITY.md](../../SECURITY.md)).

## 1. Current Table Inventory (30 Total ORM Tables)

### Core & Enterprise Database (`DATABASE_URL` — 25 tables in `Base.metadata`)
| Group | Tables | Notes |
|---|---|---|
| Tenant & Auth | `clinics`, `users`, `revoked_tokens`, `refresh_sessions` | `clinic_id` / `clinics.id` are **`INTEGER`**; `revoked_tokens` & `refresh_sessions` enforce server-side revocation & rotation |
| Clinical Core | `patients`, `appointments`, `treatment_plans` | `TreatmentPlan.cost` converted to **`Numeric(12, 2)`** (`Decimal`); composite `UNIQUE (id, clinic_id)` added |
| Audit & Observability | `security_audit_logs`, `audit_logs`, `ecah_audit_logs`, `claims_audit_logs`, `license_review_audit_logs`, `agent_execution_trace_logs` | `20260201_add_audit_logs.py` chained after `20260101_baseline_core.py` |
| Telephony & Resilience | `telephony_calls`, `idempotency_records`, `outbox_events` | Transactional outbox (`app/services/outbox.py`) ready for atomic commit with domain mutations |
| Multi-Branch Fleet Sync | `branch_nodes`, `branch_sync_audit_logs` | Ed25519 signed batches; unique `(clinic_id, device_fingerprint)` and `(branch_id, batch_id)` |
| Inventory & Draft Agents | `inventory_items`, `insurance_claims`, `recall_campaigns`, `purchase_orders`, `clinical_audits` | `PurchaseOrder.total_cost` and `ClaimsAuditLog.payout_amount` use `Numeric(12, 2)` |
| Enterprise SaaS | `tenant_enterprises`, `enterprise_contracts` | `UNIQUE (tenant_enterprises.name)` added; global `SUPER_ADMIN` registry (excluded from `clinic_id` RLS) |

### Workforce Database (`GFI_WORKFORCE_DATABASE_URL` — 5 tables in `WorkforceBase.metadata`)
- `workforce_agents`, `workforce_tasks`, `workforce_agent_permissions`, `workforce_approvals`, `workforce_executions`
- Enforced strictly separate from `DATABASE_URL` (`app/workforce/database.py`); never merged into Dental DB Alembic metadata.

## 2. Phase 1B Status (Implemented vs. Pending External Rollout)

### Implemented in `feat/phase1-db-foundation`
- **URL normalization & Alembic safety:** `normalize_database_url()` in `app/core/config.py` rewrites bare `postgres://` and `postgresql://` URLs to `postgresql+psycopg://` across all environments (preserving explicit drivers), and `alembic/env.py` escapes `%` as `%%` for `ConfigParser` interpolation without logging credentials.
- **Fixed-precision money:** `TreatmentPlan.cost` (`Numeric(12, 2)` + `CheckConstraint("cost >= 0", name="ck_treatment_plans_cost_non_negative")`), `TreatmentPlanCreate`/`TreatmentPlanResponse` (`Decimal`), `fleet_sync.py`, `insurance_agent.py`, and `inventory_agent.py` updated to `Decimal`. Zero remaining monetary `Float` columns in `app/models/`.
- **Transactional Outbox:** `OutboxEvent` (`outbox_events`: `id`, `clinic_id`, unique `event_id`, `aggregate_type`, `aggregate_id`, `event_type`, `payload` as `JSON`/`JSONB`, `status` check constraint `pending`/`processing`/`published`/`failed`/`dead_letter`, `attempts`, `next_attempt_at`, `created_at`, `processed_at`, `last_error`, composite indexes `(status, next_attempt_at)` and `(clinic_id, created_at)`) + `app/services/outbox.py` (`enqueue_outbox_event` flushes inside caller transaction; rejects sensitive PHI/secret keys and payloads > 16 KiB).
- **Complete Alembic Chain (`alembic/versions/`):**
  1. `20260101_baseline_core` (`down_revision = None`) — 23 core/enterprise tables, `NUMERIC(12, 2)`, `ck_treatment_plans_cost_non_negative`, `UNIQUE (tenant_enterprises.name)`, composite `UNIQUE (id, clinic_id)` on `patients`, `appointments`, `treatment_plans`.
  2. `20260201_add_audit_logs` (`down_revision = "20260101_baseline_core"`) — preserves existing revision ID and creates `audit_logs`.
  3. `20261222_phase1b_outbox_and_rls` (`down_revision = "20260201_add_audit_logs"`) — creates `outbox_events` and applies PostgreSQL-only `ENABLE/FORCE ROW LEVEL SECURITY` + fail-closed policies on `clinics` (`id`) and all 22 `clinic_id` tables (`tenant_enterprises` & `enterprise_contracts` explicitly excluded as global `SUPER_ADMIN` tables).
- **SQLite batch mode:** `render_as_batch=True` enabled automatically for SQLite in `alembic/env.py`.
- **Tenant RLS helper & SQL reference:** `set_postgres_tenant_context(db, clinic_id)` in `app/core/database.py` (parameterized `set_config('app.current_clinic_id', :clinic_id, true)`) + [docs/sql/postgres_rls.sql](../sql/postgres_rls.sql). Note: Supabase's default `postgres` role typically has `BYPASSRLS`; live production enforcement requires connecting FastAPI as a dedicated non-owner, `NOBYPASSRLS` application role (separate from the migration owner role).

### Pending External PostgreSQL Rollout
1. Rotate the previously exposed Supabase PostgreSQL credential and provision a **non-superuser, non-owner** runtime DB role (e.g., `gfi_app_runtime`) with least-privilege DML grants only (migrations run under a separate migration role).
2. Wire `set_postgres_tenant_context(db, current_user.clinic_id)` into authenticated PostgreSQL request middleware/dependencies once live Postgres deployment is active.
3. Run `alembic upgrade head` against a disposable PostgreSQL 15/16 instance and add a GitHub Actions `postgres:16` service integration test verifying cross-clinic RLS enforcement.
4. Remaining Phase 2 schema items: `DSO -> Region -> Legal Entity -> Clinic` hierarchy FKs, composite tenant FKs referencing `(id, clinic_id)`, explicit `TIMESTAMPTZ` conversion, `ondelete` policies across audit/clinical FKs, and a separate `alembic_workforce/` migration track.
