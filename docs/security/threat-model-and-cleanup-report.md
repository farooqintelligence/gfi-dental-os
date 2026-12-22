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

## 3. Cleanup Status & Static Scan Notes

### Completed Cleanup Batch (`upgrade/pitchbook-phase0-phase1`)
| Candidate | Resolution | Notes |
|---|---|---|
| `frontend/freellmapi/` | **Removed** (`git rm --cached`) | Broken orphaned gitlink with no `.gitmodules` mapping |
| `app/app/` (`database.py`, `__init__.py`) | **Removed** | Updated `deploy_enterprise_saas.py:12` to import `app.core.database` first |
| `app/database.py` | **Removed** | Zero internal imports remaining |
| `app/agents/staff/` | **Removed** | Empty package (`__init__.py` only) |
| `frontend/public/{file,globe,next,vercel,window}.svg` | **Removed** | Unused Next.js starter assets |
| `frontend/test_api.py` | **Removed** | Misplaced stale React dashboard TSX copy saved as `.py` |
| `e2e_test.py`, `test_agent.py`, `test_api.py`, `test_ecah_mesh.py`, `test_enterprise_api.py`, `test_model_discovery.py`, `test_quick_models.py` | **Moved to `scripts/manual/`** | Opt-in manual smoke scripts; excluded from automated `pytest tests` |
| `frontend/public/LOGO.png` | **Optimized (`1,623,620` -> `79,578` bytes)** | Resized to crisp `256x256` RGBA PNG (`-95.1%`) |

### Intentionally Retained / Deferred Items
| Candidate | Status | Reason |
|---|---|---|
| `app/api/v1/ai.py` | **Retained (unmounted)** | Still imported by `tests/test_phase1_security.py:56` (`get_ai_calls`, `get_ai_metrics`, `simulate_call`); refactor tests before deleting |
| Overlapping routers: `ecah.py` vs `ecah_engine.py`, `agents.py` vs `agent_swarm.py` | **Retained for Phase 2** | Mounted endpoints intentionally preserved until Phase 2 service consolidation |

### Bandit Low-Severity Baseline (`bandit -r app/ -l`)
`bandit -r app/ -ll` reports **0 High / 0 Medium** issues across `7,579` LOC. The **3 Low** findings (down from 4 after renaming `ALLOWED_JWT_KIND` in `deps.py`) are all `B105` false positives on standard OAuth2/JWT literal claim values:
1. `app/api/v1/auth.py:302` — `"token_type": "bearer"` (OAuth2 login response field)
2. `app/api/v1/auth.py:379` — `"token_type": "bearer"` (OAuth2 refresh response field)
3. `app/core/security.py:122` — `"token_type": "refresh"` (JWT claim discriminator)
