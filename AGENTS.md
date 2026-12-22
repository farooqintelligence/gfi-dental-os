# GFI Dental OS contributor guide

## Architecture map

- `frontend/` contains the Next.js application and frontend API client.
- `app/api/v1/` contains FastAPI routes. Route handlers should validate input and enforce tenant and role boundaries on the server.
- `app/services/` contains business operations and integrations.
- `app/models/` and `app/schemas/` define SQLAlchemy persistence and Pydantic request/response shapes.
- `app/core/` owns shared configuration, database and security utilities.
- `app/workforce/` is a separate workforce subsystem and database.

The application is an advanced prototype. Do not imply that all routes, modules, or AI paths are production-ready. Never use real patient information in fixtures or demos.

## Coding conventions

- Keep changes inside the relevant domain and follow existing FastAPI, SQLAlchemy, Pydantic, React and TypeScript patterns.
- Derive the clinic/tenant from the authenticated principal, not from an untrusted request body or path parameter.
- Validate API inputs at the boundary, return explicit errors, and avoid logging secrets or patient data.
- Keep audit events in the same transaction as the mutation when possible.
- Mark simulated AI output clearly; never present deterministic fallback output as a live model result or completed clinical action.
- Add focused tests for changed behavior and preserve existing user changes.

## Verification before commit

Run all applicable checks from the repository root:

```bash
npm run lint
npm run typecheck
npm test
npm run build
```

Do not claim a check passed unless it was run and completed successfully. If a command is unavailable, report that limitation.
