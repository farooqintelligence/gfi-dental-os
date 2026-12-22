# Database, Migrations & Recovery Runbook

## Database Topology

- **Main application DB (`DATABASE_URL`)**: 22 SQLAlchemy models (`app/models/models.py` + `app/models/enterprise_saas.py`). Staging and production strictly require PostgreSQL (`postgresql+psycopg://`), enforced by `app/core/config.py`. Local dev defaults to `sqlite:///./data/gfi_dental_demo.db`.
- **Workforce DB (`GFI_WORKFORCE_DATABASE_URL`)**: 5 isolated tables (`app/workforce/models.py`) with no foreign keys to patient/clinical records.
- **Connection hygiene**:
  - PostgreSQL: `pool_pre_ping=True`, tunable `DB_POOL_SIZE` (default `5`), `DB_MAX_OVERFLOW` (default `10`), `DB_POOL_RECYCLE_SECONDS` (default `1800`).
  - SQLite: `PRAGMA foreign_keys=ON` enabled on every connection.

## Alembic Migrations

`alembic/env.py` normalizes PostgreSQL URLs to `postgresql+psycopg://`, escapes `%` for ConfigParser, falls back to `get_database_url()`, and binds both core and enterprise SQLAlchemy metadata (`Base.metadata`).

> **Important Baseline Caveat:** The current single revision (`alembic/versions/20260201_add_audit_logs.py`) creates only `audit_logs` and expects `users` and `clinics` to exist. Before deploying to a fresh empty PostgreSQL database, generate and review a complete baseline migration revision after rotating the previously exposed Supabase credential (see [../SECURITY.md](../SECURITY.md)). `TreatmentPlan.cost` also remains `Float` and is deferred to that baseline migration (matching `Numeric(12, 2)` on `ClaimsAuditLog.payout_amount` and `PurchaseOrder.total_cost`).

```bash
# Inspect current revision
alembic current

# Upgrade an existing schema that already contains users/clinics
alembic upgrade head
```

## Backups & Restore Verification

Create a consistent local backup (do **not** commit backup artifacts to Git):

```bash
python scripts/backup_db.py --output-dir backups --label gfi_dental
```

For production PostgreSQL (Supabase / RDS / Render Postgres):
1. Enable automated daily backups + Point-in-Time Recovery (PITR) with encryption at rest.
2. Suggested starting targets: **RPO ≤ 15 minutes** (PITR), **RTO ≤ 1 hour** (tested quarterly).
3. Restore drills: periodically restore a backup into an **isolated** database, run `alembic current`, verify row counts across `clinics`, `users`, `patients`, `audit_logs`, and run `GET /ready`.
