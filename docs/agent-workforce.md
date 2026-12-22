# GFI Agent Workforce (local foundation)

The Workforce uses its own SQLite database and SQLAlchemy metadata. It stores
agents, tasks, approvals, permissions, and execution history; it does not store
patient or clinical records. Workforce rows use the authenticated clinic ID as
a tenant boundary, without foreign keys to the Dental OS database.

## Local startup

From the repository root in PowerShell:

```powershell
if ([string]::IsNullOrWhiteSpace($env:DATABASE_URL)) {
    throw "Set DATABASE_URL to a development-only dental database first."
}
if ([string]::IsNullOrWhiteSpace($env:JWT_SECRET_KEY) -or $env:JWT_SECRET_KEY.Length -lt 32) {
    throw "Set JWT_SECRET_KEY securely to at least 32 characters first."
}
$env:APP_ENV = "development"
$env:GFI_INIT_DATABASE = "false"
$env:GFI_WORKFORCE_DATABASE_URL = "sqlite:///./gfi_workforce.db"
$env:GFI_INIT_WORKFORCE_DATABASE = "true"
$env:GFI_WORKFORCE_WORKER_ENABLED = "true"
python run.py
```

The first local run creates only the Workforce schema in `gfi_workforce.db`.
Keep `GFI_INIT_DATABASE=false` to prevent dental schema initialization. The
Workforce API uses GFI Dental OS authentication to obtain the verified user's
clinic ID; Workforce persistence remains on its separate database. Set
`DATABASE_URL` to a development-only dental database; do not use either
protected GFI Dental database if you require zero access to those files.

The schema-creation flag is supported only in development and test. Staging and
production startup reject it and never call `create_all()` for Workforce data.
Staging and production also require an explicit `GFI_WORKFORCE_DATABASE_URL`,
and the local worker is disabled in those environments.
This phase does not include a Workforce production migration path, so production
schema provisioning is not supported yet.

## Safety controls

- The Workforce URL must use SQLite and cannot resolve to the configured
  `DATABASE_URL` SQLite file.
- Each agent, task, parent lookup, approval, and task listing is clinic-scoped.
- Workforce endpoints require verified clinic membership. Dentists and clinic
  administrators can request and review clinic-scoped tasks; agent creation,
  enablement, and permission management require a clinic, tenant, or super
  administrator. The API derives clinic scope from the authenticated user
  rather than request input.
- Delegation is available only through the registered `local.delegate` handler,
  which requires the `tasks.delegate` capability and permission. An operator
  may require human approval for each such task.
- Delegation configuration can lower but not raise these hard ceilings:
  recursion depth 3, 20 descendants per root, and 5 children per parent.
- Only handlers explicitly registered in application code can execute. No
  shell, filesystem, Git, dynamic module loading, or external AI API is exposed.
- The worker is off by default and processes one task at a time when enabled.
  Run one application process only; cross-process worker leasing is not part of
  this local foundation.
  Running synchronous handlers cannot be forcibly interrupted; cancellation is
  recorded and their results are discarded when they return.
- Task input and result payloads are capped at 16 KiB. Handler exception text
  is not returned or persisted.
- Do not put credentials, secrets, or patient/clinical information in agent
  instructions or task input. The foundation has no PHI classification or
  redaction layer.

## API outline

All endpoints are under `/api/v1/workforce` and require verified authentication:

- `GET /handlers`
- `GET|POST /agents`, `PATCH /agents/{id}`
- `PUT|DELETE /agents/{id}/permissions`
- `GET|POST /tasks`, `GET /tasks/{id}`
- `GET /tasks/{id}/approvals`, `POST /tasks/{id}/approval`
- `GET /tasks/{id}/executions`, `POST /tasks/{id}/cancel`

The initial built-in task handlers are `local.echo` and `local.delegate`.
`local.echo` is safe for local verification and requires no privileged
permission. Additional behavior requires an explicitly registered handler and
should be covered by isolated tests before registration.
