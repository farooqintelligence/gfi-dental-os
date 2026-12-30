# GFI Dental OS

![CI](https://github.com/farooqintelligence/gfi-dental-os/actions/workflows/ci.yml/badge.svg)
![Backend](https://img.shields.io/badge/backend-FastAPI%20%7C%20Python%203.11-009688)
![Frontend](https://img.shields.io/badge/frontend-Next.js%2016%20%7C%20React%2019-000000)
![Database](https://img.shields.io/badge/PostgreSQL%2017-RLS%20Enforced-336791)
![AI](https://img.shields.io/badge/AI-Gemini%202.5%20Flash%20%7C%20LangGraph-4285F4)

**GFI Dental OS** is a multi-tenant AI Dental Operating System built for Dental Service Organizations (DSOs).
It combines **FastAPI**, **Next.js 16**, **PostgreSQL 17 Row-Level Security**, and **LangGraph / Gemini** agent workflows behind strict JWT + RBAC tenant boundaries.
Async governance execution runs through a crash-resilient **transactional outbox worker** with bounded retries, queue lag telemetry, single/bulk dead-letter replay, and PHI-safe audit logging.

> **Scope & Safety Notice:** This repository is an **advanced engineering prototype**, not a production-certified clinical system. Never enter real patient information (PHI). External AI provider calls are blocked by default unless `ALLOW_EXTERNAL_AI_DATA_EGRESS=true` is explicitly set, and demo mode returns clearly labeled synthetic/deterministic outputs. Review [SECURITY.md](./SECURITY.md) before any deployment or external use.

---

## 5:15 Architecture, Agentic Workflows & Vision Keynote

![GFI Dental OS — 5:15 Full Architecture, Agentic Workflows & Vision Keynote](./docs/assets/demo-poster.png)

> **Full 5:15 HD Keynote (`1920×1080`, `30 FPS`, 8 chapters):** Render locally from [`demo-video/`](./demo-video/) with `npm run render`, or link this poster to the published YouTube URL once uploaded.

---

## Executive Architecture

```mermaid
flowchart LR
    UI["Next.js Dashboard"] -->|"HttpOnly BFF + CSRF"| API["FastAPI Multi-Tenant API (JWT + RBAC)"]
    API -->|"app.current_clinic_id"| DB[("PostgreSQL 17 (RLS Enforced)")]
    DB -->|"FOR UPDATE SKIP LOCKED"| Worker["Transactional Outbox Worker (SKIP LOCKED)"]
    Worker -->|"Retries Exhausted / Ops Recovery"| DLQ["DLQ Replay & Audit Log"]
    DLQ -->|"Re-queue & Governance Audit"| DB
```

## Verified Production Signals

| Signal | Verified Scope | Evidence |
|---|---|---|
| **191+ Automated Tests** | Unit, API, tenant isolation, worker & DLQ replay (`191 passed, 5 skipped` offline suite) | `tests/`, `.github/workflows/ci.yml` |
| **Live PostgreSQL 17 RLS** | Cross-tenant isolation verified against non-owner `NOBYPASSRLS` role (`gfi_app_runtime`) | `postgres-rls` CI job, `alembic/` |
| **Transactional Outbox + DLQ** | Single & bulk replay, queue lag metrics, linked `WorkflowRun` reset, immutable audit trail | `app/services/outbox_worker.py`, `app/api/v1/governance.py`, `frontend/components/OutboxOpsPanel.tsx` |
| **Security Gates** | Ruff (`--select S`) + Bandit (`-ll`) clean in CI, plus Next.js ESLint, `tsc --noEmit`, and production build | `.github/workflows/ci.yml`, `frontend/` |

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
    Domain --> DB[("PostgreSQL + pgvector (SQLite Local Dev) + Alembic + RLS")]
    Domain --> Audit --> DB
    RBAC --> Workforce["Agent Workforce Ledger (Isolated SQLite DB)"]
```

### LangGraph Corrective-RAG Flow (`POST /api/v1/agents/ask`)

```mermaid
flowchart TD
    Start["START (JWT-derived clinic_id & user_id)"] --> Router["router_node (intent & safety gate)"]
    Router -->|"out_of_scope / diagnosis"| Refuse["refuse_node (safe refusal)"]
    Router -->|"policy / billing / triage SOP"| Retrieve["retrieve_node (pgvector <=> / tenant RLS)"]
    Retrieve -->|"provider error"| Escalate["escalate_node (safe abstention, no web search)"]
    Retrieve --> Grade["grade_node (structured relevance check)"]
    Grade -->|"provider error"| Escalate
    Grade -->|"relevant"| Generate["generate_node (cited [doc:chunk] + disclaimer)"]
    Grade -->|"not relevant & retry_count < 1"| Rewrite["rewrite_node (retry_count += 1)"]
    Rewrite -->|"provider error"| Escalate
    Rewrite --> Retrieve
    Grade -->|"not relevant & retry_count >= 1"| Escalate
    Generate -->|"provider error"| Escalate
    Generate --> Outbox["persist_outbox_node (PHI-safe outbox_events)"]
    Escalate --> Outbox
    Refuse --> Outbox
    Outbox --> EndNode["END"]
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
| **Multi-Agent Orchestration & Evals** | 4-agent ECAH sweep, 5-agent supervised swarm with retries, Redis `AES-256-GCM` tenant-bound context (`clinic_id` AAD), circuit breakers, deterministic offline agent evaluation, 30-query lexical RAG benchmark & security harness | `app/core/agent_supervisor.py`, `app/api/v1/agent_swarm.py`, `app/services/ecah_service.py`, `tests/test_agent_evals.py`, `scripts/eval_rag.py`, `tests/test_rag_eval_30.py` |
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
├── data/                       # Synthetic SOPs (01-06) & 30-query offline RAG eval set (no real PHI)
├── docs/                       # Architecture, workforce, DB recovery docs, and UI preview
├── scripts/                    # Quickstart, dev, seed, test, DB backup, eval_rag.py, and manual/ smoke scripts
├── tests/                      # Pytest suite (191 passed, 5 skipped offline tests: security, auth lifecycle, egress, RAG + 30-query eval, LangGraph, outbox worker & DLQ replay, workforce)
├── .dockerignore               # Excludes secrets, DBs, VCS, and build artifacts from Docker context
├── .env.example                # Environment variable template (zero secrets)
├── Dockerfile                  # Non-root Python 3.11 container with HEALTHCHECK (port 10000 / $PORT)
├── docker-compose.yml          # Local pgvector + Redis + migrate + API stack (CI checks Compose config, image build, UID 1001, alembic heads; live stack boot pending)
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

`alembic/env.py` reads `DATABASE_URL` strictly from the environment (no credentials in `alembic.ini`), normalizes `postgres://` and `postgresql://` URLs to `postgresql+psycopg://`, escapes `%`-encoded passwords safely, and exposes core + enterprise + RAG metadata:

```bash
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic upgrade head --sql   # Offline DDL preview
```

Migration chain: `20260101_baseline_core` → `20260201_add_audit_logs` → `20261222_phase1b_outbox_and_rls` → `20261223_phase1c_rag_rls`.

> **Note:** On PostgreSQL, `ENABLE`/`FORCE ROW LEVEL SECURITY` policies require connecting FastAPI as a non-owner, `NOBYPASSRLS` application role (separate from the migration owner role). Do not run migrations against live databases without backup and review.

---

## Verification & Quality Checks

Run checks locally (pytest is isolated from `.env` and blocks live remote DB access via `tests/conftest.py`):

```bash
.\.venv\Scripts\python.exe -m pytest            # Backend isolated suite (191 passed, 5 skipped)
npm run lint                                    # Frontend ESLint
npm run typecheck                               # Frontend TypeScript check (tsc --noEmit)
npm run build --prefix frontend -- --webpack    # Production Next.js build (--webpack on Windows)
```

---

## Verified Capabilities vs. Production Roadmap

| Area | Verified in This Repo | Production Roadmap (Not Yet Implemented / Certified) |
|---|---|---|
| **Multi-Tenant Auth & BFF** | HS256 JWT with `jti` revocation, hashed refresh-token rotation + replay detection, Next.js `HttpOnly` cookie BFF + CSRF validation | Distributed Redis rate limiter, refresh grace window for concurrent direct-API callers, SSO/OIDC & MFA |
| **Database & Tenant Isolation** | Full Alembic baseline, `Numeric(12, 2)` money precision (`TreatmentPlan.cost`), transactional `outbox_events`, PostgreSQL `ENABLE`/`FORCE RLS` policies using `app.current_clinic_id` | Non-owner `NOBYPASSRLS` runtime role provisioning, automated backup restore drills, live Postgres integration CI |
| **Tenant-Scoped RAG** | `rag_documents` & `rag_chunks` with `pgvector` (`public` schema `vector(N)`) + RLS, SQLite offline fallback, SHA-256 dedup, configurable `EMBEDDING_MODEL` & `EMBEDDING_DIM`, synthetic SOP docs | Automated document upload/re-indexing pipeline, HNSW/IVFFlat index tuning, human-curated clinical knowledge governance |
| **LangGraph Orchestration** | `StateGraph` corrective-RAG loop (`router -> retrieve -> grade -> generate / rewrite max 1 / escalate / refuse`), `POST /api/v1/agents/ask` with JWT-only `clinic_id`, PHI-safe `outbox_events` persistence, offline evals | Background outbox publisher worker, streaming UI panel, live online LLM-judge evals & observability tracing |
| **Clinical & Operational Agents** | Draft/advisory-only ECAH sweep, claims pre-audit, retention/inventory/audit routes, opt-in AI egress gate (`ALLOW_EXTERNAL_AI_DATA_EGRESS=false` default) | Live payer clearinghouse submission, real appointment booking/messaging with human approval workflows |
| **Compliance & Operations** | PHI-safe structured logging, `X-Request-ID`, OWASP headers, isolated pytest suite | Independent security penetration testing, legal/BAA review, HIPAA/DPDP readiness assessment (no certifications claimed) |

---

## Architecture Diagrams

### LangGraph Corrective-RAG Workflow (`app/agents/graph.py`)

Compiled `StateGraph(AgentState)` with `MAX_REWRITE_RETRIES = 1`, three terminal paths converging on PHI-safe `outbox_events` persistence (`event_id = rag-{trace_id}`), and routing via `route_after_router`, `route_after_retrieve`, `route_after_grade`, and `route_after_rewrite`:

```mermaid
flowchart TD
    ST(["START"]) --> R["router<br/>(router_node)"]
    R -->|"route_after_router → refuse"| RF["refuse<br/>(refuse_node)"]
    R -->|"route_after_router → retrieve"| RT["retrieve<br/>(retrieve_node)"]
    RT -->|"route_after_retrieve → escalate"| ES["escalate<br/>(escalate_node)"]
    RT -->|"route_after_retrieve → grade"| GR["grade<br/>(grade_node)"]
    GR -->|"provider_error"| ES
    GR -->|"graded_relevant & chunks"| GN["generate<br/>(generate_node)"]
    GR -->|"retry_count below 1 (max 1)"| RW["rewrite<br/>(rewrite_node)"]
    GR -->|"retries exhausted"| ES
    RW -->|"route_after_rewrite → retrieve"| RT
    RW -->|"route_after_rewrite → escalate"| ES
    GN --> PO["persist_outbox<br/>(persist_outbox_node)"]
    ES --> PO
    RF --> PO
    PO --> EN(["END"])
```

- In `route_after_grade`, `retry_count < MAX_REWRITE_RETRIES` (`MAX_REWRITE_RETRIES = 1`) caps query rewrites to one retry before escalating.

### Multi-Tenant PostgreSQL RLS & Role Separation

See [docs/security/rls-architecture.md](docs/security/rls-architecture.md) for the migration chain and `ENABLE`/`FORCE ROW LEVEL SECURITY` diagram (`clinic_isolation_outbox_events`, `clinic_isolation_rag_documents`, `clinic_isolation_rag_chunks`, and non-owner `gfi_app_runtime`).

### Local Multi-Service Stack (`docker-compose.yml`)

`docker-compose.yml` wires `pgvector/pgvector:0.8.7-pg17`, `redis:8.12.2-alpine`, a one-shot `migrate` service (`alembic upgrade head`, healthcheck disabled), and the non-root `api` container on `127.0.0.1:10000`. CI (`Docker Build & Compose Check`) validates `docker compose config --quiet`, builds the `api` image, checks non-root UID `1001`, and runs `alembic heads` (`PYTHONPATH=/app`). Live multi-container boot (`docker compose up --build` with running `pgvector` and `redis` containers) is **not yet verified in CI**.

### Offline 30-Query Synthetic RAG Benchmark

`scripts/eval_rag.py` runs `data/evals/rag_eval_30.json` against the 6 synthetic SOPs in `data/sample_sops/` (`01`-`06`, 6 chunks total) plus 1 private Clinic B fixture using a deterministic SHA-256 hashed-lexical embedder on isolated SQLite (`top_k=3`, abstention threshold `0.10`).

- **Baseline:** 22 ranking queries (18 in-domain, 4 hard negatives): `Hit@1 = 1.0`, `Hit@3 = 1.0`, `MRR@3 = 1.0`; `0/4` cross-clinic leaks; `4/4` out-of-scope abstained (`max_score = 0.0582`).
- **Scope limit:** Each SOP fits in one chunk and uses lexical hashing, so this is a document-routing and app-layer filter regression gate — not a live Gemini semantic eval or live PostgreSQL forced-RLS test.
- **Run:** `.\.venv\Scripts\python.exe scripts\eval_rag.py`

## Documentation

- [AGENTS.md](./AGENTS.md) — Architecture map, coding conventions, and contributor verification rules
- [SECURITY.md](./SECURITY.md) — Security policy, data-handling rules, AI egress controls, and remediation notes
- [docs/](./docs/) — Extended technical documentation:
  - [docs/architecture.md](./docs/architecture.md) — Auth/BFF flow, tenant boundaries, and AI data flow
  - [docs/agent-workforce.md](./docs/agent-workforce.md) — Isolated Workforce database, handler registry, and safety ceilings
  - [docs/database-and-recovery.md](./docs/database-and-recovery.md) — Database topology, Alembic guidance, backups, and restore drills
