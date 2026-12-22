"""Opt-in local enterprise authentication smoke check; no tenant data is written."""

import os


def run_enterprise_auth_smoke_test() -> None:
    if os.environ.get("GFI_RUN_LOCAL_SMOKE_TESTS") != "1":
        raise SystemExit("Set GFI_RUN_LOCAL_SMOKE_TESTS=1 to opt in.")

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        response = client.get("/api/v1/enterprise/tenants")
        assert response.status_code == 401


if __name__ == "__main__":
    run_enterprise_auth_smoke_test()
