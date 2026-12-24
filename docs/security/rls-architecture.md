# PostgreSQL Multi-Tenant RLS & pgvector Architecture

Migration chain (`alembic/env.py` reads `DATABASE_URL` strictly from the environment and normalizes `postgres://` / `postgresql://` to `postgresql+psycopg://`):

`20260101_baseline_core` → `20260201_add_audit_logs` → `20261222_phase1b_outbox_and_rls` → `20261223_phase1c_rag_rls`

```mermaid
flowchart LR
    API["FastAPI Runtime<br/>(JWT-verified clinic_id)"] -->|"SET LOCAL app.current_clinic_id"| ROLE["gfi_app_runtime<br/>(non-owner, NOBYPASSRLS)"]
    CI["Deploy / CI Migration Step"] -->|"alembic upgrade head"| OWNER["Migration Owner Role<br/>(DDL & extension setup)"]
    OWNER --> PG
    ROLE --> PG
    subgraph PG["PostgreSQL + pgvector (ENABLE + FORCE RLS)"]
        direction TB
        OE["outbox_events<br/>policy: clinic_isolation_outbox_events"]
        RD["rag_documents<br/>policy: clinic_isolation_rag_documents"]
        RC["rag_chunks<br/>vector(N) / JSON fallback on SQLite<br/>policy: clinic_isolation_rag_chunks"]
    end
```

## Key Guarantees & Current Verification Status

- **Engine-level isolation:** `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` are enabled on `outbox_events`, `rag_documents`, and `rag_chunks` with policies named `clinic_isolation_{table_name}`.
- **Role separation:** DDL migrations and `CREATE EXTENSION IF NOT EXISTS vector` run under the migration owner role. Live FastAPI traffic is designed to run as the non-owner `gfi_app_runtime` role (`NOBYPASSRLS`), which sees `0` rows when `app.current_clinic_id` is unset.
- **SQLite parity for offline CI:** `rag_chunks.embedding` uses `sa.JSON().with_variant(PgVector(embedding_dim), "postgresql")`, allowing the isolated `pytest` suite (`141 passed, 1 skipped` on `main @ a8b1a63`) to run without a live PostgreSQL server.
- **Pending live verification:** Positive tenant-scoped read/write checks (`SET LOCAL app.current_clinic_id`) and pre-auth login/signup lookups under `NOBYPASSRLS` are still pending before switching the deployed FastAPI runtime `DATABASE_URL` off the owner role.
