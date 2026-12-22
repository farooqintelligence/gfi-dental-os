# Contributing to GFI Dental OS

Thank you for contributing to GFI Dental OS. Please read [AGENTS.md](./AGENTS.md) and [SECURITY.md](./SECURITY.md) before opening a pull request.

## Non-Negotiable Rules

1. **Synthetic Data Only:** Never use real patient information (PHI), production credentials, or live payer/telephony data in tests, demos, fixtures, screenshots, or issues.
2. **Server-Enforced Tenant Isolation:** Always derive `clinic_id` and role authorization from the authenticated database-resolved principal (`app/api/v1/deps.py`), never from untrusted request bodies or path parameters.
3. **Audit Sensitive Reads & Writes:** Record PHI-safe audit events via `app/services/audit_log.py` in the same transaction as mutations when possible. Never log secrets, raw prompts, search queries, or record bodies.
4. **External AI Safety Defaults:** Keep `ALLOW_EXTERNAL_AI_DATA_EGRESS=false` and `DEMO_MODE=true` as safe defaults. Mark simulated or deterministic fallback outputs clearly.
5. **Human-in-the-Loop:** Consequential clinical, billing, messaging, and supplier actions remain draft/advisory only and require explicit human approval.

## Development Workflow

1. Create a feature branch from `main` (never commit directly to `main`).
2. Keep changes focused inside the relevant domain (`app/`, `frontend/`, `alembic/`, `tests/`).
3. Add or update focused automated tests in `tests/` for changed behavior.
4. Run all verification checks from the repository root before submitting a PR:

```bash
npm run lint
npm run typecheck
npm test
npm run build --prefix frontend -- --webpack
```

If security tooling from `requirements-dev.txt` is installed, also run:

```bash
ruff check --select S app/ scripts/ tests/
bandit -r app/ -ll
pip-audit -r requirements.txt
```

## Security Reporting

Do not disclose exploitable vulnerabilities in public issues. Follow the private reporting instructions in [SECURITY.md](./SECURITY.md).
