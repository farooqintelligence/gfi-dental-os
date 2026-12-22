# Threat Model & Cleanup Candidates Report

**Snapshot Date:** 2026-12-22
**Branch:** `upgrade/pitchbook-phase0-phase1` (base `main` @ `5a5b61e`)

## 1. Trust Boundaries

```text
[Browser / Untrusted Client]
        |  HTTPS + Origin check + Double-submit CSRF (gfi_csrf)
        v
[Next.js 16 BFF (/api/backend/[...path])]  -- 6 MB cap, HttpOnly cookies (gfi_session, gfi_refresh)
        |  Server-side Bearer JWT + X-Request-ID
        v
[FastAPI API (app/main.py)]  -- Security headers, sliding-window rate limit, DB principal resolution
   |          |           |            |
   v          v           v            v
[Core SQL]  [Workforce] [Redis]   [External LLM APIs]
(clinic_id) (isolated   (AES-GCM  (Gemini / OpenAI-compat;
             SQLite/PG)  AAD=cid)  blocked by default via
                                   ALLOW_EXTERNAL_AI_DATA_EGRESS=false)
```

## 2. Top Threats & Current Posture

| Threat | Current Mitigation | Remaining Gap / Risk | Priority |
|---|---|---|---|
| **Cross-tenant IDOR** | DB-backed `current_user.clinic_id` filtering on core routers; `agents.py` verifies path `clinic_id == current_user.clinic_id`; `RedisContextStore` binds AES-GCM AAD to `clinic_id` | No PostgreSQL RLS defense-in-depth yet; no composite `(id, clinic_id)` FKs yet | High (Phase 2) |
| **Token Replay & Session Fixation** | HS256 JWT with `jti` denylist (`RevokedToken`); hashed refresh rotation (`RefreshSession`) with family-wide replay revocation; BFF rotates `gfi_csrf` on login | No single-flight refresh lock / grace window for concurrent direct `/refresh` calls; `JWT_SECRET_KEY` rotation runbook is manual | Medium |
| **Prompt Injection & Data Egress** | `ALLOW_EXTERNAL_AI_DATA_EGRESS=false` default; `system_instruction` boundary in `ai_service.py` & `llm.py`; Pydantic post-validation; no autonomous tool execution | `ecah_service.py`, `claims_service.py`, `agent_supervisor.py`, and `process_inbound_call` use inline boundaries in user prompt; `ECAHMultiAgentMesh` checks egress flag at import time | High |
| **File Upload / Download Abuse** | Magic-byte check (PDF/PNG/JPEG), 5 MB cap, `uuid4().hex` filename, `0o700` dir / `0o600` file, `relative_to` traversal guard, `X-Content-Type-Options: nosniff` | No AV/malware scan or PDF/image re-encoding; local filesystem storage instead of private object storage | Medium (Phase 2) |
| **SSRF via OpenAI-Compatible Endpoint** | `validate_openai_api_base()` enforces HTTPS externally (HTTP loopback only) and blocks embedded creds, query params, and fragments | DNS rebinding / private RFC-1918 IP pinning not implemented | Medium |
| **DoS / Cost Amplification** | Per-process sliding-window rate limiter on `/login`, `/register`, `/refresh`, `/inbound-call-handler` | No rate limit on AI/swarm/ECAH/claims/agent routes; unbounded `.all()` in `retention_agent.py`, `inventory_agent.py`, `fleet_sync.py:117`, `workforce.py:228`; in-memory limiter resets per replica | High |
| **Webhook Spoofing** | `hmac.compare_digest` on `X-Telephony-Webhook-Secret` + idempotency key + `TELEPHONY_WEBHOOK_AUTH_FAILED` logging | Single global secret with no timestamp/HMAC body signature or per-clinic secret | High (Phase 2) |
| **Historical Git Exposure** | `gfi_dental.db`, `gfi_dental_v2.db`, `.continue/`, `GFI.code-workspace`, and `__pycache__/` removed from HEAD; `.gitignore` & `.dockerignore` hardened | Historical database credential & `.db` artifacts remain in Git history (`SECURITY.md`); credential rotation & history rewrite still pending owner action | **Critical (External)** |

## 3. Cleanup & Deletion Candidates (Awaiting Approval — Nothing Deleted)

| Candidate | Type / Size | Finding | Recommendation |
|---|---|---|---|
| `frontend/freellmapi/` | **Broken orphaned gitlink** | `git submodule status` reports: `fatal: no submodule mapping found in .gitmodules for path 'frontend/freellmapi'` | Remove orphaned gitlink index entry (`git rm --cached frontend/freellmapi`) after owner confirmation |
| `app/app/` (`database.py`, `__init__.py`) | Legacy compatibility bridge | Zero internal imports found across `app/`; only `deploy_enterprise_saas.py` references it | Keep until `deploy_enterprise_saas.py` is updated or retired, then remove |
| `app/database.py` | Legacy compatibility bridge | Zero internal imports found across `app/` | Safe deletion candidate after verifying external scripts |
| `app/agents/staff/` | Empty package | Contains only `__init__.py` | Safe deletion candidate |
| `app/api/v1/ai.py` | **Unmounted router** (3 routes) | Uses weaker `get_current_user` and unbounded query params into prompts; never mounted in `app/main.py` | Archive or delete to prevent accidental mounting |
| `e2e_test.py`, `test_agent.py`, `test_api.py`, `test_ecah_mesh.py`, `test_enterprise_api.py`, `test_model_discovery.py`, `test_quick_models.py` | Root manual smoke scripts | Opt-in scripts outside `tests/` (not run by `pytest tests`) | Move into `scripts/smoke/` or delete obsolete model-discovery scripts |
| `frontend/test_api.py` | Misplaced file | Exists in `frontend/` (not a JS/TS test) | Inspect & remove or relocate |
| `frontend/public/file.svg`, `globe.svg`, `next.svg`, `vercel.svg`, `window.svg` | Starter assets (2.9 KB total) | Default Next.js boilerplate SVGs | Confirm unused via grep, then remove |
| `frontend/public/LOGO.png` | Large image (**1,623,620 bytes / 1.62 MB**) | Unoptimized PNG served on dashboard/login | Compress/convert to WebP or resized PNG (~30–80 KB) for faster LCP |
| Overlapping routers: `ecah.py` vs `ecah_engine.py`, `agents.py` vs `agent_swarm.py` | Architectural duplication | Two parallel ECAH implementations and two agent execution models (`llm.py` vs `agent_supervisor.py`) | Consolidate behind single versioned service boundary in Phase 2 (do **not** delete before migration) |
