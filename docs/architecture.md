# Architecture notes

GFI currently combines a Next.js frontend with a FastAPI API and SQLAlchemy persistence. The principal backend entry point is `app/main.py`; routers live in `app/api/v1/`, shared database/security configuration in `app/core/`, and ORM models in `app/models/`. Frontend screens live in `frontend/app/`, with HTTP calls in `frontend/lib/api.ts`.

The core patient, appointment and treatment operations are clinic-scoped through the authenticated user. `READ_ONLY_DEMO` is accepted only when `DEMO_MODE=true`; dentists and clinic administrators can make clinical changes, while clinic staff can schedule appointments and view appointment lists with notes redacted. Staff patient views omit medical history, and staff cannot create clinical records. Workforce configuration and fleet branch management are restricted to clinic, tenant, and super administrators. The `audit_logs` model records sensitive patient and appointment reads without storing search terms or record contents, and write events are committed with their mutations; audit coverage remains incomplete for other domains.

`DEMO_MODE=true` provides deterministic, clearly labeled service responses for the implemented AI workflow paths. It does not stub every integration, guarantee every UI screen works, or prove model-provider connectivity. External AI requests are blocked unless `ALLOW_EXTERNAL_AI_DATA_EGRESS=true` is explicitly configured. This is only an egress switch: it does not redact or de-identify prompt data, establish patient consent, or verify provider retention and contractual controls. External AI and vendor behavior must be verified separately with synthetic test data and approved provider settings.

The local quickstart uses SQLite and synthetic fixtures. A complete deployment migration strategy, uniform route-by-route authorization audit, comprehensive test suite, operational monitoring and production privacy/security controls remain future work.

The initial Alembic revision in this branch adds the audit log table. It is not a baseline migration for the rest of the existing schema; operators must verify their database's migration history and schema before applying it.

## Authentication and tenant boundaries

The browser sends API calls to a same-origin Next.js BFF. The BFF stores the FastAPI access JWT in an HttpOnly, SameSite=Lax cookie, forwards it as a bearer token server-side, and requires a matching CSRF cookie/header plus the configured frontend origin for state-changing requests. Production deployments must configure `APP_ORIGIN` and a private `API_INTERNAL_URL`. The API resolves the user and clinic membership from the database; route dependencies enforce roles and clinic status where configured. The BFF clears the session cookie on logout and when the API rejects a session. The current JWT is valid for 24 hours; durable token revocation and refresh-token renewal are not implemented and remain blocked on a verified session-store/database migration baseline.

## AI workflow data flow

AI entry points are FastAPI routes that build workflow prompts from request fields and clinic-scoped database records. Gemini paths include appointment/treatment context, inbound caller transcript and clinic scheduling context, claims context, and multi-agent workflow context. OpenAI-compatible paths receive the prompts composed by clinical and administrative agent services. No general purpose model tool executor is exposed in the reviewed paths, but prompt content can contain untrusted user or record text and model outputs still require validation and human review.

External AI requests are blocked unless `ALLOW_EXTERNAL_AI_DATA_EGRESS=true` is explicitly configured. The setting is an opt-in gate, not a de-identification pipeline, consent mechanism, or provider-contract validation. The OpenAI-compatible remote endpoint must use HTTPS; HTTP is accepted only for loopback development. Keep egress disabled unless the provider, data handling, and lawful-use requirements have been independently reviewed.

## Repository and release caveats

The repository is currently private according to the owner, but it was previously public. The live `main` branch was confirmed to contain a credential-bearing database URL in Git history, and root-level SQLite database artifacts remain tracked in the current branch. Metadata-only inspection found populated sensitive-category tables; record values were not read and provenance is unresolved. The Supabase project is paused, but the exposed password has not been rotated. No history rewrite or push has been performed. Do not make the repository public or use it for real patient information or production deployment until these risks are resolved.
