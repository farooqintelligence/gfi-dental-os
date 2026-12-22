# Copilot instructions for GFI Dental OS

Treat this repository as an advanced prototype, not a production-ready dental SaaS product. Never place real patient information, credentials, or secrets in source code, fixtures, logs, prompts, or documentation.

Before changing a route or service, inspect its callers, models and tests. Enforce clinic/tenant scope and role authorization on the server; never trust a client-supplied tenant identifier. Validate inputs at API boundaries. Keep audit events transactional with the corresponding mutation where possible. Label deterministic demo or fallback output and do not present it as a live AI result or completed clinical action.

Follow established FastAPI, SQLAlchemy, Pydantic, React and TypeScript patterns. Make narrow changes, add focused tests for changed behavior, and preserve unrelated worktree edits.

Before committing, run `npm run lint`, `npm run typecheck`, `npm test`, and `npm run build`. Report commands that were not run or failed; do not claim verification without evidence.
