# Security policy

GFI Dental OS is an advanced prototype and is not approved for production use or for storing real patient information. Demo records and accounts are synthetic and local-only. Demo passwords are generated per installation and stored in the ignored `.env` file; no reusable demo password is committed.

## Reporting a vulnerability

Please do not publish exploitable details in a public issue. Use GitHub's private vulnerability reporting for this repository when it is enabled. If private reporting is unavailable, contact the repository maintainers privately through GitHub before disclosure.

Include affected versions or commit references, impact, and safe reproduction details. Do not include real patient records, credentials, or other sensitive data.

## Deployment and data handling

- Never commit `.env`, private keys, tokens, database files or patient information.
- Configure strong, unique secrets and a production database before any deployment.
- Demo mode is blocked by configuration in staging/production and must not be used to process real data.
- External AI data egress is disabled unless `ALLOW_EXTERNAL_AI_DATA_EGRESS=true` is explicitly set. Enabling it sends prompts to the configured provider; it does not de-identify data or establish consent, provider approval, retention limits, or contractual protections. Do not enable it for real patient data until those controls have been independently reviewed.
- This project has not received a complete security, privacy, clinical-safety or compliance certification.
- Reported fixes must include regression tests where practical; do not test against systems or data you do not own.

## Historical database credential

A database URL containing a credential was removed from the current `alembic.ini`; Alembic now obtains `DATABASE_URL` from the environment. The URL remains in public Git history and was confirmed in the live `main` branch when last checked. The Supabase project is paused, but the password has not been rotated; treat it as compromised. Rotate it through the provider, update every deployment secret store that supplies `DATABASE_URL`, verify application and migration connectivity with the replacement, then revoke the old credential. Never paste credential values into issues, logs, source code, or this document.

The repository is private according to its owner. Privacy does not undo prior exposure, remove copies from forks/clones/caches, or invalidate the credential. History has not been rewritten, and no push has been made. History cleanup must use a separate isolated mirror after credential rotation, preserve a restricted backup, and be coordinated with collaborators. Any force-push requires separate approval.

The browser-shared license-review key has been replaced in application code by authenticated `SUPER_ADMIN` sessions with reviewer user-ID attribution. After deploying this change, remove any old `LICENSE_REVIEWER_API_KEY` and `LICENSE_REVIEWER_ID` values from deployment secret stores. No production settings were changed here.

## Local demo credentials

Run `npm run quickstart` or `npm run seed` to create a per-install demo password in the ignored `.env` file. The seed command does not print the password and refreshes the local read-only demo account password from that file. Do not publish `.env` or use the demo account in a deployed environment.

## Repository data exposure

The repository is private according to its owner and was previously public. `gfi_dental.db` and `gfi_dental_v2.db` remain tracked at the repository root and in Git history. Read-only metadata inspection found populated account/clinic tables in the first file and populated patient-, clinical-audit-, claims-, treatment-plan-, account-, and clinic-related tables in the second. No record values were read. The provenance of either database cannot be established from metadata; treat both as potentially sensitive and the exposure as unresolved.

The local database files must be preserved unless their owner separately approves otherwise. Removing them from the Git index for future releases will not erase copies already in history. Do not publish, reuse, or seed from either artifact until their provenance is established. If real patient, account, or credential data is confirmed, handle it as an exposure incident. `.gitignore` does not stop Git from publishing files that are already tracked.

## Authentication notes

The API signs JWTs with HS256, verifies token expiry, and resolves the user and clinic membership from the database rather than trusting role claims as authorization. Clinic and role checks are present on core routes, but route-wide authorization completeness is not established. License-review endpoints now require a verified active `SUPER_ADMIN` session and record the authenticated user ID as reviewer attribution. The browser now uses a same-origin Next.js backend-for-frontend (BFF); the BFF stores the API JWT in an HttpOnly, SameSite=Lax cookie, forwards it server-side, and checks both the configured frontend origin and a CSRF token for state-changing requests. Production requires `APP_ORIGIN` and `API_INTERNAL_URL`. Legacy `access_token` localStorage values are removed at frontend startup.

The cookie lifetime matches the current 24-hour API JWT expiry. Logout clears the browser cookie, but the backend does not yet maintain a revocation list or refresh-token session store; a token copied from the server-side cookie before logout can remain usable until expiry. Session renewal and server-side revocation therefore remain incomplete and require a durable session store and a verified migration baseline.

## AI data flow

The Gemini workflow, call-triage, claims, and multi-agent paths can send their supplied workflow context to Google. The OpenAI-compatible service sends its system and user prompts to the configured endpoint. Requests may include clinical notes, caller transcripts, treatment descriptions, clinic context, or patient-linked identifiers, depending on the path. External provider calls are blocked by default and require explicit `ALLOW_EXTERNAL_AI_DATA_EGRESS=true`; enabling the switch does not remove identifiers or make a provider appropriate for patient data. Remote OpenAI-compatible endpoints must use HTTPS; HTTP is accepted only for loopback development. Treat model output as untrusted decision support and require human review. Insurance, recall, and inventory outputs are drafts only; no payer submission, patient message, or supplier order is performed. Prompt-injection resilience and provider retention/contract controls have not been independently validated.
