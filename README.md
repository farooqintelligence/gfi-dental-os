# GFI Dental OS

![CI](https://github.com/farooqintelligence/gfi-dental-os/actions/workflows/ci.yml/badge.svg)
![Status](https://img.shields.io/badge/status-advanced%20prototype-orange)
![Backend](https://img.shields.io/badge/backend-FastAPI%20%7C%20Python%203.11-009688)
![Frontend](https://img.shields.io/badge/frontend-Next.js%2016%20%7C%20React%2019-000000)
![AI](https://img.shields.io/badge/AI-Gemini%202.5%20Flash%20%7C%20Multi--Agent-4285F4)
![Database](https://img.shields.io/badge/DB-PostgreSQL%20%2F%20SQLite%20%7C%20Alembic-336791)

**GFI Dental OS** is a multi-tenant, multi-agent AI operating system prototype for dental clinics and DSO (Dental Service Organization) groups. It pairs a **Next.js 16 (App Router) dashboard and same-origin BFF** with an **async FastAPI backend**, **SQLAlchemy + Alembic persistence**, **server-enforced `clinic_id` tenant isolation**, **RBAC**, and **structured Gemini-powered clinical/operational agent workflows**.

> **Scope & Safety Notice:** This repository is an **advanced engineering prototype**, not a production-certified clinical system. Never enter real patient information (PHI). External AI provider calls are blocked by default unless `ALLOW_EXTERNAL_AI_DATA_EGRESS=true` is explicitly set, and demo mode returns clearly labeled synthetic/deterministic outputs. Review [SECURITY.md](./SECURITY.md) before any deployment or external use.

![GFI Dental OS sign-in screen](./docs/gfi-login.png)

---

## Executive Summary

Dental clinics juggle intake triage, appointment scheduling, treatment planning, insurance pre-audits, inventory monitoring, and multi-branch synchronization across fragmented legacy tools. GFI Dental OS demonstrates an end-to-end, AI-native SaaS architecture designed to unify those workflows behind strict security and tenant boundaries:

- **Same-Origin BFF Security Model:** Browser clients never hold raw JWTs in `localStorage`. The Next.js route handler (`/api/backend/[...path]`) stores the FastAPI access token in an `HttpOnly`, `SameSite=Lax` cookie, enforces origin + CSRF validation on state-changing requests, and forwards bearer auth server-side.
- **Multi-Tenant Isolation & RBAC:** Core clinical, operational, and audit queries derive `clinic_id` from the authenticated database-resolved principal rather than untrusted request bodies, enforcing role boundaries (`SUPER_ADMIN`, `TENANT_ADMIN`, `CLINIC_ADMIN`, `DENTIST`, `STAFF`, `READ_ONLY_DEMO`).
- **Async Multi-Agent Orchestration:** Supports parallel ECAH sweeps (Emergency, Consult, Audit, Handover), a Redis-backed encrypted Agent Swarm (`AES-GCM` with tenant-bound associated data), circuit breakers, idempotency keys, and an isolated local Agent Workforce ledger/worker subsystem.
- **Forward-Deployed Readiness:** Containerized with Docker, aligned with Render (`$PORT`) and PaaS `Procfile` deployments, health/readiness probes (`/health`, `/api/health`, `/ready`), request-ID tracing, and automated pytest + ESLint + TypeScript verification.

---

## System Architecture

```mermaid
flowchart LR
    User["Clinic Staff / Clinician Browser"] --> Next["Next.js 16 Dashboard & Same-Origin BFF"]
    Next -->|"HttpOnly Session + CSRF Check"| API["FastAPI Async API (X-Request-ID)"]

    subgraph Core["Security & Tenant Boundary"]
        Auth["JWT Auth + DB Principal Resolution"]
        RBAC["Clinic-Scoped RBAC (clinic_id)"]
        Audit["PHI-Safe Transactional Audit Log"]
    end

    API --> Auth --> RBAC
    RBAC --> Domain["Core Domain Routers (Patients, Appts, Treatments, Claims, Fleet)"]
    RBAC --> Orchestrator["Multi-Agent Orchestrator & ECAH Supervisor"]

    Orchestrator --> Gemini["Gemini 2.5 Flash API (Opt-In Egress Gate)"]
    Orchestrator --> Redis["Redis (AES-GCM Context + Circuit Breakers)"]
    Domain --> DB[("Supabase / PostgreSQL (SQLite Local Dev) + Alembic")]
    Domain --> Audit --> DB
    RBAC --> Workforce["Agent Workforce Ledger (Isolated SQLite DB)"]
```

### Key Architectural Decisions

- **Tenant Boundary Integrity:** `clinic_id` and role authorization are resolved from the database on each request; untrusted client IDs are never used as authorization gates.
- **PHI-Safe Observability:** Request validation and unhandled exception handlers return structured errors with `X-Request-ID` without leaking trace secrets or prompt contents. Audit logs record sensitive reads/writes without storing search terms or raw record bodies.
- **Explicit AI Egress Governance:** `ALLOW_EXTERNAL_AI_DATA_EGRESS` defaults to `false`. Remote OpenAI-compatible endpoints require HTTPS (HTTP allowed only for loopback dev). All LLM system prompts include an explicit untrusted-data boundary, and structured Pydantic schemas validate agent outputs before returning them.
- **Dual-Mode Development:** `DEMO_MODE=true` provides a zero-cost, offline-friendly synthetic clinic demo (blocked by configuration in `staging` and `production`).

---

## Enterprise SaaS & AI Engineering Highlights

| Capability | Implementation | Location |
|---|---|---|
| **Multi-Tenant RBAC & Auth Lifecycle** | HS256 JWT with `jti`/`iat`/`token_type`, server-side access-token revocation (`RevokedToken`), hashed refresh-token rotation with family replay detection (`RefreshSession`), DB-backed active clinic/license/role resolution, Next.js BFF `HttpOnly` cookies (`gfi_session`, `gfi_refresh`), CSRF double-submit & rotation, 6 MB proxy cap | `app/api/v1/auth.py`, `app/api/v1/deps.py`, `app/core/security.py`, `frontend/app/api/backend/[...path]/route.ts` |
| **API Security & Observability** | Sliding-window per-process rate limiting (`429` + `Retry-After` on login/register/refresh/telephony), OWASP security headers (FastAPI + Next.js), staging/prod CORS strictness, OpenAPI disabled in `production`, PHI-safe structured JSON request logging with `X-Request-ID` | `app/main.py`, `frontend/next.config.ts` |
| **Core Clinical & Operational Routes** | Clinic-scoped `patients`, `appointments`, `treatments` (including paginated audited `GET /api/v1/treatments/`), JSON-body ECAH routes (no PHI in URL query params), egress-gated `clinical/audit-tooth`, audited draft-only `/api/v1/agents/*` | `app/api/v1/treatments.py`, `app/api/v1/ecah.py`, `app/api/v1/clinical.py`, `app/api/v1/agents.py` |
| **Async AI Receptionist & Triage** | Inbound telephony triage webhook, `appointment_triage` and `treatment_summary` workflows, Gemini 2.5 Flash structured JSON outputs | `app/api/v1/ai_workflows.py`, `app/api/v1/telephony_mesh.py`, `app/services/ai_service.py` |
| **Multi-Agent Orchestration & Evals** | 4-agent ECAH sweep, 5-agent supervised swarm with retries, Redis `AES-256-GCM` tenant-bound context (`clinic_id` AAD), circuit breakers, deterministic offline agent evaluation & security harness | `app/core/agent_supervisor.py`, `app/api/v1/agent_swarm.py`, `app/services/ecah_service.py`, `tests/test_agent_evals.py` |
| **Claims Pre-Audit & Advisory AI** | CDT code validation, supplied tariff estimation, structured compliance notes (draft/advisory only — no live payer submission) | `app/api/v1/claims_clearinghouse.py`, `app/services/claims_service.py` |
| **Offline-First Fleet Sync** | Ed25519 signed branch payloads, nested DB transactions, server-wins conflict detection and audit logging | `app/api/v1/fleet_sync.py`, `frontend/lib/fleetSync.ts` |
| **Enterprise Tenant & License Review** | DSO tenant/SLA contract models (`NOT_ASSESSED` compliance posture), paginated `SUPER_ADMIN` license review queues, reviewer-attributed download audits with `nosniff` | `app/api/v1/enterprise.py`, `app/api/v1/license_reviews.py`, `app/models/enterprise_saas.py` |
| **Agent Workforce Subsystem** | Isolated SQLite/PostgreSQL DB, explicit handler registry (`local.echo`, `local.delegate`), recursion/descendant ceilings, exact-permission approval checks, handler timeouts | `app/workforce/`, `app/api/v1/workforce.py`, `docs/agent-workforce.md` |
| **Database, Migrations & Backups** | SQLAlchemy 2.0 ORM with FK/status indexes, Postgres `pool_pre_ping=True`, SQLite `PRAGMA foreign_keys=ON`, Alembic `postgresql+psycopg://` & `postgres://` normalization, safe backup utility & recovery runbook | `app/core/config.py`, `app/core/database.py`, `alembic/env.py`, `scripts/backup_db.py`, `docs/database-and-recovery.md` |
| **Hardened Deployment & Probes** | Non-root Python 3.11 Docker image with `.dockerignore`, `HEALTHCHECK`, `$PORT` support, `--proxy-headers`, graceful shutdown, PaaS `Procfile`, `/health`, `/api/health`, `/ready` | `Dockerfile`, `.dockerignore`, `Procfile`, `runtime.txt`, `app/main.py` |

---

## Repository Structure

```text
gfi-dental-os/
├── app/
│   ├── agents/                 # Domain draft agents (audit, insurance, inventory, retention)
│   ├── api/v1/                 # FastAPI routers (auth, clinical, AI, claims, swarm, fleet, workforce)
│   ├── core/                   # Config, DB engine, startup, security, AES-GCM agent supervisor
│   ├── models/                 # SQLAlchemy models (core multi-tenant + enterprise SaaS)
│   ├── schemas/                # Pydantic request/response contracts
│   ├── services/               # Gemini, LLM gateway, audit logging, resilience, claims, idempotency
│   ├── workforce/              # Isolated agent workforce DB, ledger, permissions, and worker
│   └── main.py                 # Canonical FastAPI app, middleware, health/readiness probes
├── frontend/
│   ├── app/
│   │   ├── api/backend/[...path]/ # Same-origin BFF proxy (HttpOnly JWT + CSRF)
│   │   ├── dashboard/          # Clinic operations dashboard & odontogram UI
│   │   ├── license-review/     # SUPER_ADMIN license review portal
│   │   ├── login/ & register/  # Authentication & clinic onboarding pages
│   ├── components/             # Agent, ECAH, claims, fleet sync, and odontogram panels
│   └── lib/                    # Typed API client and encrypted offline fleet sync helper
├── alembic/                    # Alembic config and migrations (env.py binds core + enterprise metadata)
├── docs/                       # Architecture, workforce, DB recovery docs, and UI preview
├── scripts/                    # Quickstart, dev, seed, test, DB backup, and manual/ smoke scripts
├── tests/                      # Pytest suite (117 tests: security, auth lifecycle, egress, agent evals, workforce)
├── .dockerignore               # Excludes secrets, DBs, VCS, and build artifacts from Docker context
├── .env.example                # Environment variable template (zero secrets)
├── Dockerfile                  # Non-root Python 3.11 container with HEALTHCHECK (port 10000 / $PORT)
├── Procfile                    # PaaS web process definition
├── runtime.txt                 # Python 3.11.11 runtime pin
├── requirements.txt            # Backend Python dependencies
└── package.json                # Root workspace commands (quickstart, dev, lint, typecheck, test, build)
```

---

## Quickstart

### 1. Local Full-Stack Quickstart (Recommended — Zero Paid Keys Required)

Prerequisites: **Python 3.11+** and **Node.js 20+**.

```bash
git clone https://github.com/farooqintelligence/gfi-dental-os.git
cd gfi-dental-os
npm run quickstart
```

What `npm run quickstart` does:
1. Creates `.env` from `.env.example` (only if `.env` does not already exist).
2. Creates `.venv/` and installs `requirements.txt`.
3. Installs `frontend/` npm dependencies.
4. Seeds synthetic local SQLite data and writes a per-install `GFI_DEMO_PASSWORD` to `.env`.
5. Starts both FastAPI (`http://127.0.0.1:8000`) and Next.js (`http://localhost:3000`).

Useful endpoints:
- Frontend Dashboard: <http://localhost:3000>
- API Health Check: <http://127.0.0.1:8000/api/health>
- API Readiness Probe: <http://127.0.0.1:8000/ready>
- OpenAPI Docs: <http://127.0.0.1:8000/docs>

Manual start (after installation):
```bash
npm run dev      # Starts FastAPI (127.0.0.1:8000) + Next.js (localhost:3000)
npm run seed     # Re-seeds synthetic demo account/data without starting servers
```

### 2. Docker Quickstart (Backend API)

Build and run the FastAPI container locally:

```bash
docker build -t gfi-dental-os-api .
docker run --rm -p 10000:10000 --env-file .env -e PORT=10000 gfi-dental-os-api
```

Verify the running container:

```bash
curl http://127.0.0.1:10000/health
curl http://127.0.0.1:10000/ready
```

For staging/production deployments (e.g., Render + Supabase/PostgreSQL):
- Set `APP_ENV=production`, `DEMO_MODE=false`, and a strong `JWT_SECRET_KEY` (32+ chars).
- Set `DATABASE_URL` to a PostgreSQL connection string (`postgresql+psycopg://...`).
- Set `CORS_ALLOWED_ORIGINS`, `APP_ORIGIN`, and `API_INTERNAL_URL` to exact production HTTPS origins.
- Set `REDIS_URL` and a 64-hex-char `AGENT_CONTEXT_ENCRYPTION_KEY` if enabling the encrypted multi-agent swarm.
- Leave `ALLOW_EXTERNAL_AI_DATA_EGRESS=false` until provider retention, privacy, and consent controls are approved.

### 3. Database Migrations (Alembic)

`alembic/env.py` reads `DATABASE_URL` strictly from the environment (no credentials in `alembic.ini`) and exposes both core and enterprise SQLAlchemy metadata:

```bash
alembic upgrade head
```

> **Note:** The initial Alembic revision adds the `audit_logs` table and is not a full baseline migration for pre-existing schemas. Verify migration history before running against an existing database.

---

## Verification & Quality Checks

Latest verified suite results:

```bash
npm run lint                                    # Passed: 0 errors, 0 warnings
npm run typecheck                               # Passed: 0 errors (tsc --noEmit)
npm test                                        # Passed: 117 passed, 1 warning (Starlette httpx2 deprecation)
npm run build --prefix frontend -- --webpack    # Passed: all 8 routes built cleanly
```

*(Note: default Turbopack `next build` hit a local Windows PostCSS loopback restriction `EACCES`; `--webpack` builds cleanly.)*

---

## Honest Prototype Limitations

To keep engineering claims transparent:
- **Rate limiting:** Implemented as an in-memory per-process sliding window; multi-replica production deployments should move counters to Redis.
- **Refresh-token concurrency:** The browser BFF does not auto-retry `401` responses with `/auth/refresh` (it clears cookies on `401`), so concurrent browser requests do not trigger false replay revocations today. Direct API clients calling `POST /api/v1/auth/refresh` concurrently with the same token *will* trigger family-wide `REFRESH_TOKEN_REPLAY_DETECTED` revocation because no grace window or single-flight lock exists yet.
- **Database baseline & column types:** The current Alembic revision only creates `audit_logs` (not a full baseline for fresh PostgreSQL deployments), and `TreatmentPlan.cost` remains `Float` (deferred to the PostgreSQL baseline migration to match `Numeric(12, 2)` on `ClaimsAuditLog` and `PurchaseOrder`).
- **Audit & CRUD scope:** Core, auth, agents, clinical, treatments, and license review paths are audited; full coverage across `enterprise.py`, `workforce.py`, direct `ecah.py` routes, and full update/delete/scheduling conflict workflows remain planned work.
- **Advisory-only AI workflows:** Insurance, retention, inventory, and claims outputs are **draft/advisory only**; no real payer submissions, patient messages, supplier orders, tool-calling receptionist actions, or RAG pipelines are active.
- **Historical exposure:** Historical Git cleanup and database credential rotation caveats are documented transparently in [SECURITY.md](./SECURITY.md).

---

## Documentation

- [AGENTS.md](./AGENTS.md) — Architecture map, coding conventions, and contributor verification rules
- [SECURITY.md](./SECURITY.md) — Security policy, data-handling rules, AI egress controls, and remediation notes
- [docs/](./docs/) — Extended technical documentation:
  - [docs/architecture.md](./docs/architecture.md) — Auth/BFF flow, tenant boundaries, and AI data flow
  - [docs/agent-workforce.md](./docs/agent-workforce.md) — Isolated Workforce database, handler registry, and safety ceilings
  - [docs/database-and-recovery.md](./docs/database-and-recovery.md) — Database topology, Alembic guidance, backups, and restore drills
