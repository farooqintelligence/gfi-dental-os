# GFI Dental OS - Comprehensive Technical Audit

> **Status Addendum (2026-12-22):** This document is a historical read-only audit snapshot from **2026-11-21**. Many defects noted below have since been remediated and verified (`113` passing pytest tests, `1` warning; `0` ESLint errors/warnings; `0` TypeScript errors; Next.js Webpack build passing): server-side JWT revocation & refresh-token rotation with replay detection (`app/api/v1/auth.py`, `app/core/security.py`), BFF `HttpOnly` cookies & CSRF protection, sliding-window per-process rate limiting, OWASP security headers, structured JSON request logging, egress-gated `clinical/audit-tooth`, JSON-body ECAH routes, audited `GET /api/v1/treatments/`, fixed `/api/v1/agents/*` routes, hardened non-root `Dockerfile` + `.dockerignore`, `scripts/backup_db.py`, `docs/database-and-recovery.md`, `tests/test_agent_evals.py`, and dashboard/odontogram fixes. Remaining deferred items (full PostgreSQL Alembic baseline, `TreatmentPlan.cost` `Float` -> `Numeric(12, 2)`, Redis-backed rate limiter, single-flight refresh lock for future auto-refresh, historical Git cleanup in `SECURITY.md`) are tracked in [README.md](./README.md).

> **Status Addendum (2026-12-22 — Phase 1B DB Foundation):** On branch `feat/phase1-db-foundation`, `TreatmentPlan.cost` was converted to `Numeric(12, 2)` (`Decimal`), transactional `OutboxEvent` (`outbox_events` + `app/services/outbox.py`) was added, a complete 3-revision Alembic baseline chain (`20260101_baseline_core` → `20260201_add_audit_logs` → `20261222_phase1b_outbox_and_rls`) was built for all 25 core/enterprise tables (with `render_as_batch=True` on SQLite and strict Workforce DB separation), and PostgreSQL-only `ENABLE/FORCE ROW LEVEL SECURITY` policies + `set_postgres_tenant_context()` + `docs/sql/postgres_rls.sql` were added. Live PostgreSQL/Supabase rollout remains pending credential rotation (see [SECURITY.md](./SECURITY.md) and [docs/architecture/db-baseline-plan.md](./docs/architecture/db-baseline-plan.md)).

**Audit date:** 2026-11-21

This was a read-only source audit. No source files, databases, dependencies, deployment scripts, or test suites were modified or executed.

## Executive Summary

GFI Dental OS is an ambitious, partially implemented dental SaaS prototype with a FastAPI backend and Next.js frontend. It has real-looking implementations for clinic registration, login, license review, patient/appointment/treatment CRUD, telephony call logging, claims pre-audit, ECAH-style AI workflows, agent orchestration, and signed offline fleet synchronization.

It is **not yet a commercially releasable dental SaaS product**:

- Several startup/database paths are internally inconsistent and appear unsafe or broken.
- Authentication bypass is enabled by default in backend and frontend code.
- Tenant isolation exists in some core models/endpoints but is absent or bypassable in several legacy endpoints.
- No real clinic-aware patient operations UI or full dental practice-management workflow is complete.
- Major dashboards use hard-coded demo metrics and local React state.
- Supabase/PostgreSQL and SQLite configurations point to two incompatible database stacks.
- The claims, prescribing, billing, appointment, inventory, and agent features are largely advisory or draft-only.
- No Alembic migration revisions exist, and deployment configuration contains a committed database credential.
- Test coverage is mainly live-server scripts and demo assertions, not a maintained automated regression suite.

## Audit Scope

The audit inspected:

- `app/` backend source
- `frontend/app/`, `frontend/components/`, and `frontend/lib/`
- API, agent, core, model, schema, and service modules
- Alembic configuration
- Existing test scripts
- Docker, Procfile, runtime, and deployment files

No test was executed because several scripts send live API requests, connect to external services, seed or mutate databases, or write reports.

## 1. Application Functionality

### Implemented code surfaces

| Area | Implementation status | Evidence |
|---|---|---|
| Clinic registration | **Implemented** | [app/api/v1/auth.py](/C:/Users/Farooq/GFI-working/app/api/v1/auth.py), [frontend/app/register/page.tsx](/C:/Users/Farooq/GFI-working/frontend/app/register/page.tsx) |
| Clinic login/JWT | **Partially implemented** | Login works as coded, but verification and role restrictions depend on seeded/updated database state |
| License review | **Implemented for a separate reviewer key workflow** | [app/api/v1/license_reviews.py](/C:/Users/Farooq/GFI-working/app/api/v1/license_reviews.py), [frontend/app/license-review/page.tsx](/C:/Users/Farooq/GFI-working/frontend/app/license-review/page.tsx) |
| Patients | **Implemented CRUD subset** | Create/list/get only |
| Appointments | **Implemented CRUD subset** | Create/list only |
| Treatment plans | **Implemented creation** | Create only; no update/cancel/complete workflow |
| Odontogram | **Demo plus partial backend integration** | Local React state and a treatment-plan endpoint; no dedicated odontogram model/API |
| Claims audit | **Implemented as advisory AI review** | No payer submission or clearinghouse integration |
| ECAH workflows | **Implemented in one newer and one legacy path** | Gemini-backed with deterministic fallbacks |
| Agent swarm | **Implemented with Redis context/circuit breakers** | Requires Redis and Gemini configuration |
| Legacy insurance/retention/inventory/audit agents | **Implemented as database-writing demos** | Local OpenAI-compatible gateway or simulated fallback |
| Telephony | **Implemented as a triage webhook** | No actual telephony provider, booking engine, or speech provider integration |
| Fleet/offline sync | **Implemented browser and backend prototype** | Ed25519 branch signatures, AES-GCM queue encryption, conflict handling |
| Enterprise tenants/contracts | **Partially implemented** | Separate PostgreSQL database class, no clinic relationship or authentication |

### Dashboard/pages

- Login and registration pages communicate with the backend.
- Dashboard navigation includes:
  - AI Copilot
  - Professional odontogram
  - Patient diagnostics
  - Scheduling
  - Call activity
  - ECAH
  - Claims
  - Fleet sync
  - Agent command center
  - 32-tooth odontogram
  - Practice analytics
  - Architecture matrix
- Only a subset is genuinely backed by APIs; most are static presentation or demo interactions.

## 2. Dental Management

### Patient management

**Partial/real:**

- Patient fields: clinic, name, age, gender, phone, medical history.
- Create, list, and get-by-ID operations.
- Phone uniqueness is scoped to a clinic.
- Seed logic also attempts to add allergy, blood group, emergency contact, and surgical notes fields.

**Missing:**

- Patient update/delete
- Search/filtering
- Date of birth
- Addresses
- Emergency/contact relationships
- Consent records
- Insurance members
- Photos/documents
- Patient merging
- Audit history

### Appointments

**Partial/real:**

- Create and list appointments.
- Clinic-scoped patient validation.
- Doctor name, time, status, and notes.

**Missing:**

- Update/cancel/reschedule endpoints
- Calendar availability
- Provider schedules
- Waiting room
- Appointment types
- Recurrence
- Reminders
- No-show logic
- Conflict prevention
- Check-in/checkout

The dashboard scheduling tab is hard-coded demo content, not a schedule connected to the appointment API.

### Clinical records and odontograms

- Clinical notes exist only as free text in prompts and some demo state.
- Two frontend odontogram implementations exist, but they are mostly React/local state.
- The 32-tooth component attempts to create treatment plans and trigger audits.
- It uses hard-coded clinic ID `1` and patient ID `1`, bypassing real dashboard patient selection.
- No dental chart record model, tooth surface history model, radiograph record model, or chart synchronization model exists.

### Treatment planning

- Treatment plans contain patient, diagnosis, procedure, cost, status, and timestamps.
- Create endpoint exists and is clinic-scoped.
- There is no update, approval, versioning, phased planning, estimate acceptance, or completed-treatment workflow.

### Prescriptions

**Missing.** No prescription model, API, print workflow, drug interaction engine, or e-prescribing integration exists.

### Billing

**Missing as real operational billing.**

- No invoice model, payments, line items, ledgers, refunds, statements, or payment provider.
- Claims only produce advisory audit records.

### Insurance/claims

**Partial:**

- CDT code validation
- Supplied tariff calculations
- Gemini-based pre-submission assessment
- Claim audit log
- Legacy insurance packet simulation

**Missing:**

- Insurer/ERA/EOB integration
- Real payer submission
- Eligibility checks
- Attachments
- Authorization lifecycle
- Denials and remittance posting

### Inventory

**Partial:**

- Inventory model
- Clinic/SKU uniqueness
- Purchase order draft model
- Offline quantity-delta sync
- Legacy inventory agent

**Missing:**

- Inventory CRUD UI/API
- Supplier catalog
- Receiving
- Returns
- Lot/expiry tracking
- Real purchasing

### Staff and operations

**Partial:**

- Clinic-scoped users
- Free-text roles
- License review
- Branch/fleet entities

**Missing:**

- Invitations
- Clinic staff CRUD
- Granular permissions
- Provider schedules
- Staff offboarding
- Two-factor authentication
- Time/attendance

### Analytics

**Mock/demo only:** [frontend/app/dashboard/page.tsx](/C:/Users/Farooq/GFI-working/frontend/app/dashboard/page.tsx) hard-codes record counts and diagnostic accuracy.

## 3. AI System

### Models and integrations

- Google Gemini 2.5 Flash is the primary current Gemini integration.
- An OpenAI-compatible gateway is used by legacy monopoly agents.
- Default local gateway: `localhost:8000/v1`.
- Default legacy model: `llama3`.
- Legacy model names in test scripts include invalid/future placeholder names and are not dependable runtime verification.

### Workflows

**Connected and implemented:**

- `appointment_triage` and `treatment_summary` via [app/services/ai_service.py](/C:/Users/Farooq/GFI-working/app/services/ai_service.py)
- Claims audit via Gemini structured output
- Telephony inbound intent triage
- ECAH four-agent sweep
- Agent swarm with five agents
- Legacy insurance, retention, inventory, and audit agents

**Fallback mechanisms:**

- Legacy OpenAI-compatible agents fall back to clearly simulated responses.
- ECAH class has deterministic emergency/compliance heuristic fallbacks.
- Claims and current ECAH engine routes generally return errors or partial status instead of unsafe demos.
- Redis circuit breakers exist for current Gemini workflows and the swarm.

**Redis requirements:**

- Claims, telephony, workflow, ECAH, and swarm use paths that require Redis for resilience or context storage.
- [app/services/resilience.py](/C:/Users/Farooq/GFI-working/app/services/resilience.py) requires `REDIS_URL`.
- [app/core/agent_supervisor.py](/C:/Users/Farooq/GFI-working/app/core/agent_supervisor.py) requires Redis and a 32-byte hex context encryption key.

### Reliability assessment

- Prompts explicitly reduce diagnosis and booking claims, but outputs are still advisory and require clinician review.
- Structured validation exists for several newer Gemini workflows.
- Legacy agent endpoints accept arbitrary clinic IDs and are not authenticated.
- LLM output does not establish clinical or insurance correctness.
- No prompt versioning, evaluation dataset, trace storage/UI, model cost limits, or human approval workflow.
- The `test_*` scripts expose API key prefixes/suffixes in some console output and are unsafe for routine use.

## 4. SaaS Architecture

### Multi-tenancy that exists

- `Clinic` has a primary tenant-like boundary.
- `User`, `Patient`, `Appointment`, `TreatmentPlan`, `TelephonyCall`, inventory, claims, branches, and audit models carry `clinic_id`.
- Core patient/appointment/treatment and claims/ECAH/telephony/fleet endpoints query by current user's clinic.
- JWT includes `clinic_id`.

### Missing or weak boundaries

- Legacy `/api/v1/agents/*` routes accept `clinic_id` directly and have no auth dependency.
- Legacy `/api/v1/clinical/audit-tooth` queries a patient globally and has no authentication or clinic filter.
- Telephony routes use destination number to find a clinic.
- Enterprise tenant endpoints are unauthenticated.
- Enterprise tenant model is unrelated to `Clinic`, `User`, and no subscription/billing relationship.
- No organization-to-clinic hierarchy.
- No clinic membership model.
- Roles are free strings without enforced role definitions.
- No user invitation or staff membership lifecycle.
- No row-level security because runtime models use SQLAlchemy, and no Supabase RLS policies are present.
- Master bypass can create/return a mock super-admin attached to the first clinic.

### Subscriptions

`subscription_status` exists on `Clinic`, and login/current-user checks require `active`, but there is no real billing lifecycle, plan model, payment provider, invoice, entitlement, grace period, or downgrade workflow.

## 5. Database

### Actual runtime paths

There are **two competing database implementations**:

1. [app/core/database.py](/C:/Users/Farooq/GFI-working/app/core/database.py)
   - Defaults to SQLite `gfi_dental_v2.db`.
   - Used by core models, auth, CRUD, agents, telephony, claims, swarm, fleet, and license review.

2. [app/app/database.py](/C:/Users/Farooq/GFI-working/app/app/database.py)
   - Requires `DATABASE_URL`.
   - Creates a Supabase/PostgreSQL SQLAlchemy engine.
   - Used only by the enterprise model/router/deployment script.

This is not a single consistent database architecture.

### Static startup defects

- [app/core/database.py](/C:/Users/Farooq/GFI-working/app/core/database.py) seeds mock patients/treatment/inventory data and also contains startup schema alterations.
- The patient seeding block updates a `table_name` loop variable rather than the patients table.
- `get_db()` references `seed_tables` outside `ensure_multitenant_schema()`, where it appears undefined.
- Both issues can break startup or request teardown in the SQLite path.
- The enterprise model inherits from a separate Base, so it is not included reliably in the core `create_all()` metadata.
- No migration revision files or version directory exist.
- Alembic `target_metadata` is `None`.
- Alembic configuration contains a hard-coded database credential and must be rotated/removed.

### SQLite

- SQLite is the fallback and two database files exist at the root.
- Seeded mock patient Jane Doe and a mock treatment plan/inventory item exist.
- Core startup mutates the schema at runtime instead of using migrations.
- SQLite is unsuitable as the primary production multi-clinic database without major migration and concurrency changes.

### Supabase

- Frontend Supabase utilities exist, but no application feature uses them for application data.
- Middleware imports a missing `@/utils/supabase/middleware` module.
- No RLS policies are represented in source.
- Supabase is not the source of truth for core clinic data in the default runtime.

### Relationships

Major foreign keys and relationships exist, but there are gaps:

- Insurance claims, recalls, purchase orders, and clinical audits have tenant fields but limited or no relationships.
- Patient delete cascades treatments/appointments only.
- No tenant enterprise relation to clinics.
- No unique constraints for several logically unique records.

## 6. Security

### Authentication

**Present:**

- Email/password login
- PBKDF2/SHA256 and bcrypt passlib configuration
- HS256 JWT
- 24-hour access-token lifetime
- License and subscription verification checks
- Some role checks
- License reviewer API-key and telephony webhook secret checks
- Ed25519 fleet signatures

**Weaknesses:**

- Master admin bypass has a hard-coded default key in backend and frontend.
- The frontend's `requireAccessToken()` treats the presence of a default environment value as a reason to use bypass mode, so an unauthenticated caller can request fleet APIs with the bypass token.
- Backend bypass creates an admin attached to the first clinic if it is absent.
- Several APIs are completely unauthenticated.
- JWT is stored in `localStorage`, exposing it to XSS.
- No refresh token, revocation, logout server state, MFA, session rotation, password reset, or account lockout.
- Login event auditing is not broadly applied.
- License review key is sent to a browser and used as a secret directly.

### Authorization

- Core CRUD endpoints use `verify_active_dentist`.
- Some newer ECAH, claims, swarm, fleet, and AI workflow endpoints enforce this dependency.
- Legacy agents, clinical audit, and enterprise endpoints do not.
- Role values are not centrally modelled and no staff permission matrix exists.

### Secrets and configuration

- A Supabase PostgreSQL connection credential is committed in `alembic.ini` and must be treated as compromised.
- Test scripts print portions of Gemini credentials.
- `.env.example` is not a real environment template and contains Python code.
- JWT development fallback is predictable.
- Several default and demo secrets are in source.

### CORS

- `allow_origins=["*"]` is configured.
- Wildcard CORS with credential-bearing middleware is not a production-safe configuration.

### Validation and SQL

- Pydantic schemas validate many inputs.
- SQLAlchemy ORM queries avoid obvious SQL-string injection.
- Runtime schema alterations use interpolated table and column names in SQL, but values are from fixed allowlists.
- File upload validates PDF/PNG/JPEG magic bytes and 5 MB size.
- Certificate path containment is checked for reviewer downloads.

### Data protection

- Password hashes are persisted, not passwords.
- Fleet queue uses AES-GCM in IndexedDB.
- Agent Redis context uses AES-GCM with tenant-bound associated data.
- There is no patient-field encryption, backup encryption verification, secret vault integration, or RLS.
- Certificate uploads are local filesystem files, not durable object storage.
- Security audit log tracks limited events only.

### RLS

No Supabase RLS policies or application-equivalent database-level tenant policies are present. Tenant isolation is enforced only in application query code.

## 7. Frontend-Backend Integration

### Real backend integrations

- Login/register
- License review
- Call logs
- ECAH full sweep
- Claims audit
- Agent swarm
- Fleet registration/list/sync
- Telephony call retrieval

### Partial integrations

- Legacy agent command center calls real legacy endpoints, but uses clinic/treatment IDs `1`.
- Interactive odontogram writes treatment plans and triggers the audit agent, but uses fixed clinic/patient IDs and local state.

### Broken integrations

- AI Copilot posts to `/api/clinical-chat`, which is absent from backend routes.
- Diagnostics and legacy chart upload posts to `/api/analyze-scan`, which is absent.
- Dashboard uses hard-coded `127.0.0.1:8000` URLs that bypass `NEXT_PUBLIC_API_URL`.
- Middleware imports the missing `utils/supabase/middleware`.
- Next config ignores frontend TypeScript build errors.

### Demo/mock screens

- Smart scheduling uses static appointment cards.
- Practice analytics uses hard-coded metrics.
- Professional odontogram uses hard-coded patient and chart state.
- Architecture matrix is static descriptive content.
- Legacy test dashboard uses static metrics and unimplemented controls.
- AI Copilot has a chat UI but no patient-context selection or real protected workflow.

### Unfinished/broken

- No patient search/list/selection screen.
- No appointment CRUD screen.
- No treatment-plan management screen.
- No real odontogram persistence API.
- No prescription or invoice UI.
- No staff management UI.
- No subscription/billing UI.
- No Supabase authentication UI despite Supabase utilities.

## 8. Production Readiness

### Deployment

- Dockerfile provides a Python 3.11 Uvicorn image.
- Procfile provides Uvicorn for PaaS.
- `master_orchestrator.py` starts FastAPI and Next.js locally.
- Runtime is Python 3.11.11.

**Missing or defective:**

- No CI/CD workflow files.
- No migration step in Docker startup.
- No frontend deployment configuration documented.
- No Redis provisioning.
- No secret manager.
- No non-development database provisioning.
- No backups or restore procedure.
- No health/readiness endpoints beyond `/`.
- No metrics or tracing integration.
- No structured application logging configuration.
- No reverse-proxy/rate-limit configuration.
- No worker queue or durable job system.

### Dependencies

`requirements.txt` does not include obvious runtime imports, including:

- `google-genai`
- `redis`
- `cryptography`
- `python-dotenv`
- `email-validator`

This creates a high probability of Docker/runtime import failures even where source looks correct.

The requirements use fixed but plausible versions for FastAPI-era dependencies. The frontend is on Next.js 16/React 19 and has a separate lockfile.

### Error handling

- Many endpoints use typed HTTP errors and logging.
- Some treatments expose exception text to clients.
- Legacy endpoints return success-shaped fallback payloads.
- The clinical chat/radiograph frontend endpoints are absent.
- No global exception policy, request ID, or centralized telemetry.

### Performance/reliability

- Redis circuit breakers and bounded retries exist for some workflows.
- Fleet sync uses nested database transactions and conflict audit logs.
- Idempotency keys exist for several mutations.
- No pagination for some business APIs.
- No caching, query index review, connection pooling configuration, or load testing.
- SQLite and runtime `create_all()` mutations are unsuitable for reliable deployment.

## 9. Tests

### Existing tests

- [test_api.py](/C:/Users/Farooq/GFI-working/test_api.py): manual HTTP script for four legacy agents.
- [test_agent.py](/C:/Users/Farooq/GFI-working/test_agent.py): live Gemini API connection script.
- [test_enterprise_api.py](/C:/Users/Farooq/GFI-working/test_enterprise_api.py): FastAPI TestClient enterprise tests that can create or conflict-create database records.
- [test_ecah_mesh.py](/C:/Users/Farooq/GFI-working/test_ecah_mesh.py): live Gemini/fallback ECAH assertions.
- [test_model_discovery.py](/C:/Users/Farooq/GFI-working/test_model_discovery.py): model discovery script.
- [test_quick_models.py](/C:/Users/Farooq/GFI-working/test_quick_models.py): model availability script.
- [e2e_test.py](/C:/Users/Farooq/GFI-working/e2e_test.py): live HTTP end-to-end agent script that writes `e2e_results.json`.
- [frontend/test_api.py](/C:/Users/Farooq/GFI-working/frontend/test_api.py): static/demo Next.js dashboard page, not an API test.

### Coverage

- Basic API smoke tests
- Legacy agent endpoint presence
- ECAH triage/compliance/fallback behavior
- Enterprise tenant creation/listing
- Gemini connectivity/model discovery
- Some no-assertion live scripts

### Missing coverage

- Unit tests for models/services
- Authentication and authorization matrix
- Tenant isolation cross-clinic tests
- Password and license review tests
- Idempotency replay/conflict tests
- Fleet signature and conflict tests
- Frontend component tests
- Frontend-backend contract tests
- Database migration tests
- Backup/restore tests
- Production build tests
- Python type/lint checks

### Current pass status

**Not determined.** Tests were not executed because the request restricted database/data changes and test execution. Static review shows several test scripts are live-integration scripts and not safe, isolated unit tests.

## 10. Commercial Readiness

### What must exist before selling

1. One database architecture with migrations.
2. Secure, verified tenant isolation and RLS-equivalent protections.
3. Remove all bypass/development authentication defaults.
4. Staff roles and clinic membership lifecycle.
5. Full patient, appointment, clinical chart, treatment, prescription, billing, insurance, and inventory workflows.
6. Real provider/supplier/payer integrations.
7. Billing and subscription engine.
8. Data retention, consent, privacy, encryption, and backup policy.
9. Legal/compliance review and claims of HIPAA/DPDP certification removed or verified.
10. Observability, incident response, support, SLA, and disaster recovery.
11. Automated CI/CD and deployment verification.
12. Regression/security tests with isolated test databases.

## Prioritized 10 Improvements

1. **Remove master bypass and close unauthenticated APIs.**
2. **Establish one PostgreSQL/Supabase runtime database and implement migrations.**
3. **Fix startup/schema bugs and add a real readiness check.**
4. **Implement tenant/organization/clinic/staff membership and RBAC.**
5. **Build the core dental workflow end-to-end: patients, appointments, chart, treatment, billing.**
6. **Fix frontend integration, missing API routes, middleware, and TypeScript build quality.**
7. **Secure secrets, rotate the committed database credential, and add secret management.**
8. **Replace demo/fixed-ID dashboard data with authenticated clinic-specific APIs.**
9. **Create isolated automated tests and CI with no live-data mutation.**
10. **Add production deployment, Redis provisioning, monitoring, backups, and disaster recovery.**

## Recommended Development Sequence

1. Stabilize and secure the backend startup.
2. Choose PostgreSQL as the production database and implement tenant-aware migrations.
3. Remove bypasses and enforce authentication/RBAC on every mutation and patient/clinic read.
4. Implement clinic, organization, user membership, subscriptions, and audit foundations.
5. Complete patient, appointment, chart, treatment, and staff APIs first.
6. Replace dashboard demo panels and fixed IDs with real resource selection and CRUD.
7. Integrate Gemini/Redis behind a consistent gateway with quotas, tracing, and approval workflows.
8. Implement billing, claims, inventory, prescriptions, and patient communications as real workflows.
9. Build test coverage and CI, including tenant isolation and security cases.
10. Add deployment automation, backups, monitoring, and commercial operations.

# A. What Is Already Built

- FastAPI API structure with many domain routers.
- Next.js dashboard and authentication pages.
- Clinic, user, patient, appointment, treatment, inventory, telephony, audit, fleet, and enterprise models.
- JWT login plus clinic/license/subscription gates.
- Gemini and local OpenAI-compatible LLM integrations.
- ECAH-style agent engines and an agent supervisor.
- Claims, license review, call logging, and offline fleet sync prototypes.
- Docker and PaaS process configuration.
- Static test/demo scripts.

# B. What Is Genuinely Functional

Subject to correct environment/configuration and database startup, these implementations appear structurally real:

- Pydantic-validated license and claims payloads.
- Clinic-scoped patient/appointment/treatment SQLAlchemy operations.
- JWT validation and active clinic checks for protected routes.
- License reviewer queue/download/decision APIs.
- Telephony inbound webhook validation and clinic-scoped call logs.
- Claims projection and structured ECAH output with persistence/audit logs.
- Ed25519 fleet branch registration and signed fleet batch processing.
- Legacy agent database-writing code with simulated fallback responses.

Runtime success is **not verified** because no tests or services were executed.

# C. What Is Incomplete or Broken

- Competing SQLite/PostgreSQL database implementations.
- Apparent startup bugs in multitenancy schema seeding and `get_db()`.
- Missing `frontend/utils/supabase/middleware.ts`.
- Missing `/api/clinical-chat` and `/api/analyze-scan` backend routes.
- Master bypass enabled by default.
- No RBAC/staff membership/clinic hierarchy.
- No prescriptions, invoices, payments, real claims submission, or payer integration.
- Odontogram and clinical history remain demo/local state.
- Scheduling, analytics, and architecture panels are static.
- Hard-coded clinic/patient IDs in key frontend components.
- Missing Alembic revisions and production migration workflow.
- Missing several Python dependencies in `requirements.txt`.
- Committed database credential.
- No isolated passing test suite.

# D. The 10 Most Important Improvements

1. Remove master bypass and authenticate every protected endpoint.
2. Consolidate to PostgreSQL and repair migrations/startup.
3. Implement authoritative tenant isolation and database/RLS boundaries.
4. Fix all startup and dependency defects.
5. Complete patient/appointment/treatment/odontogram CRUD.
6. Replace demo dashboard metrics and fixed IDs.
7. Add role-based staff and clinic management.
8. Secure secrets and certificate storage.
9. Add CI, isolated tests, and production build checks.
10. Add billing, monitoring, backups, and reliability operations.

# E. Recommended Development Sequence

1. Security and startup stabilization.
2. Database consolidation and migrations.
3. Tenant, staff, and subscription foundations.
4. Core dental patient-management workflows.
5. Replace and complete frontend screens.
6. Real AI workflow governance and provider integrations.
7. Billing/insurance/inventory/prescription workflows.
8. Automated testing and CI.
9. Production deployment and observability.
10. Commercial operational readiness and external compliance review.
