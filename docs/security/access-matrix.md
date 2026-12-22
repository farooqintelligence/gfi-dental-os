# API Access Matrix & Security Controls Inventory

**Snapshot Date:** 2026-12-22
**Branch:** `upgrade/pitchbook-phase0-phase1` (base `main` @ `5a5b61e`)

> **Count correction:** `app/api/v1/` currently contains **18 router files** (excluding `deps.py`; no `__init__.py` exists): **17 mounted** in `app/main.py` (**54 routes**) and **1 unmounted** (`app/api/v1/ai.py`, **3 routes**), plus **4 health routes** directly on `app` (`GET /`, `/health`, `/api/health`, `/ready`).

## Role Sets (`app/api/v1/deps.py`)

- `CLINIC_ADMIN_ROLES`: `SUPER_ADMIN`, `TENANT_ADMIN`, `CLINIC_ADMIN`
- `CLINICAL_WRITE_ROLES`: `CLINIC_ADMIN_ROLES | {"DENTIST"}`
- `APPOINTMENT_WRITE_ROLES`: `CLINICAL_WRITE_ROLES | {"STAFF"}`
- `verify_active_clinic_user`: verified `User` + verified `Clinic` + `subscription_status == "active"` + role allowlist (`READ_ONLY_DEMO` requires `DEMO_MODE=true`).
- `get_current_user`: JWT access-token signature + expiry + `RevokedToken` `jti` check + active clinic subscription; does **not** check `verification_status` or role allowlist (used only by unmounted `ai.py`).

## Complete Route Matrix

### Health Endpoints (`app/main.py`)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress Gate | Rate Limit | Audit Event | Notes |
|---|---|---|---|---|---|---|---|
| `GET /`, `/health`, `/api/health`, `/ready` | NONE | Public | N/A | N/A | NONE | N/A | `/api/health` returns env & `demo_mode` flag |

### 1. `auth.py` — `/api/v1/auth` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/auth/register` | NONE | Public | Created new `Clinic` | N/A | `10 / 60s` | `clinic_account.registered` (same tx) | Requires valid PDF/PNG/JPEG <= 5 MB |
| `POST /api/v1/auth/login` | NONE | Public (verified active) | DB `User.clinic_id` | N/A | `20 / 60s` | `LOGIN_SUCCESS` / `LOGIN_FAILED_*` / `LOGIN_BLOCKED_*` | Minor 403 detail differentiation post-password |
| `POST /api/v1/auth/refresh` | Refresh JWT | Active verified session | DB `RefreshSession.clinic_id` | N/A | `30 / 60s` | `REFRESH_TOKEN_REPLAY_DETECTED` | **Gap:** no grace window / single-flight lock; normal rotation unaudited |
| `POST /api/v1/auth/logout` | `verify_active_clinic_user` | Active verified | `current_user.clinic_id` | N/A | NONE | `LOGOUT` | Revokes `jti` + refresh family |
| `GET /api/v1/auth/session` | `verify_active_clinic_user` | Active verified | `current_user.clinic_id` | N/A | NONE | N/A | Returns own `{user_id, clinic_id, role}` |

### 2. `patients.py` — `/api/v1/patients` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/patients/` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | N/A | NONE | `patient.created` (same tx) | `Idempotency-Key` length-36 only |
| `GET /api/v1/patients/` | `verify_active_clinic_user` | Active verified (`STAFF` masked) | `current_user.clinic_id` | N/A | NONE | `patient.listed` (fail-closed) | Bounded `limit 1..200` |
| `GET /api/v1/patients/search` | `verify_active_clinic_user` | Active verified (`STAFF` masked) | `current_user.clinic_id` | N/A | NONE | `patient.searched` (fail-closed) | `q` 1..100, LIKE escaped |
| `GET /api/v1/patients/{patient_id}` | `verify_active_clinic_user` | Active verified (`STAFF` masked) | `current_user.clinic_id` | N/A | NONE | `patient.viewed` (fail-closed) | Path `patient_id` lacks `gt=0` |

### 3. `appointments.py` — `/api/v1/appointments` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/appointments/` | `verify_active_appointment_writer` | `APPOINTMENT_WRITE_ROLES` | `current_user.clinic_id` | N/A | NONE | `appointment.created` (same tx) | No conflict/double-booking check yet |
| `GET /api/v1/appointments/` | `verify_active_clinic_user` | Active verified (`STAFF` notes masked) | `current_user.clinic_id` | N/A | NONE | `appointment.listed` (fail-closed) | Bounded `limit 1..200` |

### 4. `treatments.py` — `/api/v1/treatments` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `GET /api/v1/treatments/` | `verify_active_clinic_user` | Active verified | `current_user.clinic_id` | N/A | NONE | `treatment_plan.listed` (fail-closed) | Bounded `limit 1..200`, `patient_id>0` |
| `POST /api/v1/treatments/` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | N/A | NONE | `treatment_plan.created` (same tx) | `TreatmentPlan.cost` is `Float` (deferred) |

### 5. `ai_workflows.py` — `/api/v1/ai` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/ai/workflows` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | YES (`create_gemini_client`) | NONE | **MISSING** | Uses `system_instruction` boundary; add audit + rate limit |

### 6. `ecah_engine.py` — `/api/v1/ecah` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/ecah/execute-workflow` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | YES (`create_gemini_client`) | NONE | `ECAHAuditLog` (domain table) | Inline prompt boundary; overlaps `ecah.py` |

### 7. `ecah.py` — `/api/v1/ecah` (mounted — **audit logging added in Phase 1**)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/ecah/execute` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` (audit only) | YES (init-time check) | NONE | `ecah.mesh.executed` | `workflow_type` unbounded; move egress check per-call |
| `POST /api/v1/ecah/triage` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` (audit only) | YES (init-time check) | NONE | `ecah.triage.executed` | JSON body enforced (no query PHI) |
| `POST /api/v1/ecah/audit` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` (audit only) | YES (init-time check) | NONE | `ecah.compliance_audit.executed` | JSON body enforced (no query PHI) |
| `GET /api/v1/ecah/status` | `verify_active_clinic_user` | Active verified | N/A | N/A | NONE | N/A | Reports `demo` / `live` / `unavailable` |

### 8. `claims_clearinghouse.py` — `/api/v1/claims` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/claims/audit-and-submit` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | YES (`create_gemini_client`) | NONE | `ClaimsAuditLog` (domain table) | Draft/advisory only; no live payer EDI |

### 9. `license_reviews.py` — `/api/v1/admin/license-reviews` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `GET /pending`, `GET /verified`, `GET /audit` | `verify_license_reviewer` | `SUPER_ADMIN` | Cross-tenant | N/A | NONE | **MISSING** on reads | Bounded `limit 1..200` |
| `GET /{user_id}/certificate` | `verify_license_reviewer` | `SUPER_ADMIN` | Cross-tenant | N/A | NONE | `LICENSE_CERTIFICATE_VIEWED` (reviewer) | Path traversal blocked + `nosniff` |
| `POST /{user_id}/decision` | `verify_license_reviewer` | `SUPER_ADMIN` | Cross-tenant | N/A | NONE | `LicenseReviewAuditLog` (same tx) | `with_for_update()` lock on Postgres |

### 10. `fleet_sync.py` — `/api/v1/fleet` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `GET /api/v1/fleet/branches` | `verify_active_clinic_admin` | `CLINIC_ADMIN_ROLES` | `current_user.clinic_id` | N/A | NONE | **MISSING** | **Gap:** unbounded `.all()` |
| `POST /api/v1/fleet/branches/register` | `verify_active_clinic_admin` | `CLINIC_ADMIN_ROLES` | `current_user.clinic_id` | N/A | NONE | **MISSING** | Add central audit event |
| `POST /api/v1/fleet/sync-batch` | `verify_active_dentist` + Ed25519 sig | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` + branch match | N/A | NONE | `BranchSyncAuditLog` + `FLEET_SYNC_SIGNATURE_INVALID` | Replay blocked via `(branch_id, batch_id)` |

### 11. `agent_swarm.py` — `/api/v1/swarm` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/swarm/execute-comprehensive-case` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | YES (`create_gemini_client`) | NONE | `AgentExecutionTraceLog` | AES-256-GCM Redis context (`clinic_id` AAD) |

### 12. `telephony_mesh.py` — `/api/v1/telephony` (mounted — **audit/security events added in Phase 1**)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `GET /api/v1/telephony/calls` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | N/A | NONE | **MISSING** | Bounded `limit 1..100` |
| `POST /api/v1/telephony/inbound-call-handler` | HMAC webhook secret | Shared secret | Phone lookup (`registered_mobile`) | YES (`create_gemini_client`) | `60 / 60s` | `telephony.call.processed` (same tx) + `TELEPHONY_WEBHOOK_AUTH_FAILED` | Single global webhook secret; add per-clinic HMAC + timestamp in Phase 2 |

### 13. `agents.py` — `/api/v1/agents` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /insurance/process/{clinic_id}/{treatment_plan_id}` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | Path `== current_user.clinic_id` | YES (`llm.py`) | NONE | `agent.insurance.drafted` | Separate tx after commit; derive from session in refactor |
| `POST /retention/scan/{clinic_id}` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | Path `== current_user.clinic_id` | YES (`llm.py`) | NONE | `agent.retention.scanned` | Unbounded `.all()` + sequential LLM loop |
| `POST /inventory/monitor/{clinic_id}` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | Path `== current_user.clinic_id` | YES (`llm.py`) | NONE | `agent.inventory.po_drafted` | Unbounded `.all()` low-stock items |
| `POST /audit/check/{clinic_id}/{treatment_plan_id}` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | Path `== current_user.clinic_id` | YES (`llm.py`) | NONE | `agent.clinical_audit.completed` | Separate tx after commit |

### 14. `clinical.py` — `/api/v1/clinical` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /api/v1/clinical/audit-tooth` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | YES (router + `llm.py`) | NONE | `clinical.tooth_audit.requested`, `.completed` | Bounded `tooth_number 1..32`; omits `patient.name` |

### 15. `enterprise.py` — `/api/v1/enterprise` (mounted — **audit logging added in Phase 1**)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `POST /tenants` | `require_enterprise_admin` | `SUPER_ADMIN` | Cross-tenant | N/A | NONE | `enterprise.tenant.created` (same tx) | Add `max_length` on `enterprise_saas.py` |
| `GET /tenants`, `GET /tenants/{tenant_id}` | `require_enterprise_admin` | `SUPER_ADMIN` | Cross-tenant | N/A | NONE | **MISSING** on reads | `contracts` child list unbounded |
| `POST /tenants/{tenant_id}/contracts` | `require_enterprise_admin` | `SUPER_ADMIN` | Cross-tenant | N/A | NONE | `enterprise.contract.created` (same tx) | Add `max_length` on `sla_terms`/`status` |

### 16. `workforce.py` — `/api/v1/workforce` (mounted — **audit logging added in Phase 1**)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `GET /handlers`, `GET /agents`, `GET /tasks*` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | N/A | NONE | **MISSING** on reads | `GET /agents` unbounded `.all()` |
| `POST /agents`, `PATCH /agents/{id}`, `PUT/DELETE /agents/{id}/permissions*` | `verify_active_dentist` + `_require_clinic_admin` | `CLINIC_ADMIN_ROLES` | `current_user.clinic_id` | N/A | NONE | `workforce.agent.*`, `workforce.permission.*` (`workforce_audit` JSON log) | Keeps Workforce DB strictly isolated from Dental DB |
| `POST /tasks`, `POST /tasks/{id}/approval`, `POST /tasks/{id}/cancel` | `verify_active_dentist` | `CLINICAL_WRITE_ROLES` | `current_user.clinic_id` | N/A | NONE | `workforce.task.*`, `workforce.approval.decided` (`workforce_audit` JSON log) | Self-approval blocked; exact permission match enforced |

### 17. `audit_logs.py` — `/api/v1/audit-logs` (mounted)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `GET /api/v1/audit-logs` | `verify_active_clinic_user` + admin check | `CLINIC_ADMIN_ROLES` | `current_user.clinic_id` | N/A | NONE | **MISSING** on read | Bounded `limit 1..200` |

### 18. `ai.py` — `/ai-agent` (**UNMOUNTED**)
| Method & Path | Auth | Roles | `clinic_id` | AI Egress | Rate Limit | Audit Event | Notes / Gaps |
|---|---|---|---|---|---|---|---|
| `GET /metrics`, `GET /calls`, `POST /simulate-call` | `get_current_user` / `verify_active_dentist` | Unverified allowed on GET | N/A / `current_user.clinic_id` | YES on POST | NONE | **MISSING** | Cleanup candidate — do **not** mount |
