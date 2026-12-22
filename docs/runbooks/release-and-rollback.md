# Release & Rollback Runbook

> **Scope:** GFI Dental OS is an advanced prototype. Do not deploy for real patient care or PHI until the Phase 2+ gates documented in `docs/architecture/db-baseline-plan.md` and `SECURITY.md` are complete.

## Pre-Release Checklist

1. **Branch & CI green:**
   - PR merged via review on `main` with CI passing (`.github/workflows/ci.yml`): `ruff check --select S`, `bandit -r app/ -ll`, `pytest -q tests`, `npm run lint`, `npm run typecheck`, `npm run build`.
2. **Environment & Secret Gate:**
   - `APP_ENV=production` (or `staging`) and `DEMO_MODE=false`.
   - `ALLOW_EXTERNAL_AI_DATA_EGRESS=false` unless privacy, consent, retention, and contractual approvals are documented.
   - `DATABASE_URL` points to PostgreSQL (`postgresql+psycopg://...`) with rotated credentials.
   - `JWT_SECRET_KEY` is at least 32 high-entropy characters stored in the platform secret manager.
   - `CORS_ALLOWED_ORIGINS`, `APP_ORIGIN`, and `API_INTERNAL_URL` are exact HTTPS origins (no wildcards).
   - `GFI_INIT_DATABASE` and `GFI_INIT_WORKFORCE_DATABASE` are unset or `false`.
3. **Database Backup Before Migration:**
   - Take a verified snapshot / PITR restore point (or run `scripts/backup_db.py` for non-managed environments).
   - Confirm `alembic current` matches expected revision and test migrations on an isolated staging restore first.
4. **Deployment:**
   - Deploy backend image (non-root `appuser`, `HEALTHCHECK` on `/health`).
   - Deploy Next.js frontend with `APP_ORIGIN` and private `API_INTERNAL_URL`.

## Post-Release Smoke Verification

- `GET /health` returns HTTP `200` (`{"status":"ok",...}`).
- `GET /ready` returns HTTP `200` (`{"status":"ready","database":"reachable"}`).
- Verify response headers include `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Strict-Transport-Security`.
- Confirm OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) return `404` when `APP_ENV=production`.
- Confirm login -> session -> logout revokes the access JWT (`401` on reuse) and refresh replay revokes the session family.
- Monitor structured JSON logs for elevated `5xx`, `429`, or `REFRESH_TOKEN_REPLAY_DETECTED` events.

## Rollback Procedure

1. **Application rollback:** Immediately promote the previous known-good container image / frontend deployment (Render / PaaS rollback).
2. **Database rollback:**
   - Prefer forward-fix migrations over destructive downgrades in production.
   - Only run `alembic downgrade -1` if the migration was explicitly tested for reversible data safety.
   - If data corruption occurred, restore from the pre-release backup / PITR point into an **isolated** database, verify row counts and `/ready`, then cut over traffic.
3. **Credential / Token Incident:**
   - Rotate `JWT_SECRET_KEY` (forces global re-authentication), revoke compromised DB/provider secrets, and preserve audit logs for incident review.
4. **Post-Incident:** Record timeline, root cause, affected clinics (IDs only, no PHI), and regression test in a follow-up PR.
