# Database Baseline & Multi-Tenant Evolution Plan

**Status:** Planning document (Phase 0/1) — baseline PostgreSQL migration is **deferred** until the previously exposed Supabase credential is rotated (see [../../SECURITY.md](../../SECURITY.md)).

## 1. Current Table Inventory (29 Total ORM Tables)

### Core & Enterprise Database (`DATABASE_URL` — 24 tables in `Base.metadata`)
| Group | Tables | Notes |
|---|---|---|
| Tenant & Auth | `clinics`, `users`, `revoked_tokens`, `refresh_sessions` | `revoked_tokens` & `refresh_sessions` added for server-side JWT revocation and rotating refresh sessions with replay detection |
| Clinical Core | `patients`, `appointments`, `treatment_plans` | `TreatmentPlan.cost` is still **`Float`** (see §2) |
| Audit & Observability | `security_audit_logs`, `audit_logs`, `ecah_audit_logs`, `claims_audit_logs`, `license_review_audit_logs`, `agent_execution_trace_logs` | Only `audit_logs` has an Alembic revision (`20260201_add_audit_logs.py`) |
| Telephony & Resilience | `telephony_calls`, `idempotency_records` | `IdempotencyRecord` enforces `(clinic_id, operation, idempotency_key)` uniqueness |
| Multi-Branch Fleet Sync | `branch_nodes`, `branch_sync_audit_logs` | Ed25519 signed batches; unique `(clinic_id, device_fingerprint)` and `(branch_id, batch_id)` |
| Inventory & Draft Agents | `inventory_items`, `insurance_claims`, `recall_campaigns`, `purchase_orders`, `clinical_audits` | Draft-only outputs; no `ondelete` cascades on child FKs yet |
| Enterprise SaaS | `tenant_enterprises`, `enterprise_contracts` | No FK links `clinics` -> `tenant_enterprises` yet; `tenant_enterprises.name` lacks DB `UNIQUE` constraint |

### Workforce Database (`GFI_WORKFORCE_DATABASE_URL` — 5 tables in `WorkforceBase.metadata`)
- `workforce_agents`, `workforce_tasks`, `workforce_agent_permissions`, `workforce_approvals`, `workforce_executions`
- Enforced strictly separate from `DATABASE_URL` (`app/workforce/database.py`); no patient/clinical FKs.

*(Note: 22 tables existed prior to Phase 1 auth hardening; adding `revoked_tokens` and `refresh_sessions` brought the core database to **24 tables + 5 workforce tables = 29 total**.)*

## 2. Schema Defects & Money/Key Gaps to Fix in the Baseline Migration

1. **Remaining `Float` money field:**
   - `treatment_plans.cost` (`app/models/models.py:148`) is `Float`. Convert to `Numeric(12, 2)` in the PostgreSQL baseline migration to match `claims_audit_logs.payout_amount` and `purchase_orders.total_cost`.
2. **Missing enterprise hierarchy foreign keys (`DSO -> Region -> Legal Entity -> Clinic`):**
   - Introduce `organizations` / `regions` / `legal_entities` (or link `clinics.enterprise_id -> tenant_enterprises.id` first as an incremental step).
   - Add composite unique constraints `(id, clinic_id)` on parent tables (`patients`, `treatment_plans`, `appointments`) so child tables can use **composite tenant foreign keys** `(patient_id, clinic_id) REFERENCES patients(id, clinic_id)` — making cross-clinic FK references physically impossible in PostgreSQL.
3. **Missing `UNIQUE` constraint & `ondelete` policies:**
   - Add `UNIQUE (name)` on `tenant_enterprises`.
   - Define explicit `ondelete="RESTRICT"` / `"CASCADE"` rules on clinical and audit foreign keys (audit tables must **never** cascade-delete).
4. **Timezone-aware timestamps:**
   - Standardize PostgreSQL columns on `TIMESTAMPTZ` (`DateTime(timezone=True)`).
5. **Transactional Outbox (Pre-Phase 2 Financial Ledger Requirement):**
   - Before adding double-entry billing/GL, payer submission, or supplier ordering, introduce an `outbox_events` table written in the **same DB transaction** as the domain mutation (`id`, `clinic_id`, `aggregate_type`, `aggregate_id`, `event_type`, `payload_json`, `status`, `attempts`, `available_at`, `created_at`). A separate worker polls with `FOR UPDATE SKIP LOCKED` to deliver idempotently without holding DB locks across external API calls.

## 3. Safe Procedure to Generate the PostgreSQL Alembic Baseline

**Prerequisite:** Rotate the previously exposed Supabase PostgreSQL credential and verify connectivity with a new credential first.

1. Spin up an **empty, disposable** PostgreSQL 15/16 instance (`DATABASE_URL=postgresql+psycopg://...`).
2. Back up any existing staging/production database via `pg_dump --format=custom`.
3. Generate a single clean baseline revision covering all 24 core/enterprise tables (with `Numeric(12, 2)` for `treatment_plans.cost`, `TIMESTAMPTZ`, `UNIQUE(tenant_enterprises.name)`, and composite tenant keys):
   ```bash
   alembic revision --autogenerate -m "baseline_core_and_enterprise_schema"
   ```
4. Review the generated migration line-by-line (verify indexes, FK `ondelete`, no unintended drops).
5. Chain `20260201_add_audit_logs.py` as superseded (or keep a separate Alembic branch `alembic_workforce/` for the 5 workforce tables).
6. Test `alembic upgrade head` -> `alembic downgrade base` -> `alembic upgrade head` against the empty PostgreSQL instance.
7. Enable **PostgreSQL Row-Level Security (RLS)** as defense-in-depth on every tenant table:
   ```sql
   ALTER TABLE patients ENABLE ROW LEVEL SECURITY;
   ALTER TABLE patients FORCE ROW LEVEL SECURITY;
   CREATE POLICY clinic_isolation_patients ON patients
     USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
     WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer);
   ```
   Set `SET LOCAL app.current_clinic_id = :clinic_id` inside each authenticated request transaction using a **non-superuser** application DB role.
8. Add automated PostgreSQL integration tests in CI (GitHub Actions `services: postgres:16`) verifying cross-clinic RLS rejection and migration round-trips.
