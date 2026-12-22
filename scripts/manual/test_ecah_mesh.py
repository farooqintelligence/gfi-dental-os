"""Opt-in local ECAH authentication smoke check; automated coverage is in tests/."""

import os


def run_ecah_auth_smoke_test() -> None:
    if os.environ.get("GFI_RUN_LOCAL_SMOKE_TESTS") != "1":
        raise SystemExit("Set GFI_RUN_LOCAL_SMOKE_TESTS=1 to opt in.")

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        status_response = client.get("/api/v1/ecah/status")
        status_response.raise_for_status()
        assert status_response.json()["status"] in {"configured", "simulated"}

        protected_response = client.post(
            "/api/v1/ecah/execute",
            json={
                "workflow_type": "emergency_triage",
                "payload": "Synthetic smoke-test scenario only.",
            },
        )
        assert protected_response.status_code == 401


if __name__ == "__main__":
    run_ecah_auth_smoke_test()
