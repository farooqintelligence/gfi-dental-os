"""Opt-in local smoke test for mutating agent APIs; never run as part of pytest."""

import os


def run_agent_api_smoke_test() -> None:
    if os.environ.get("GFI_RUN_MUTATING_SMOKE_TESTS") != "1":
        raise SystemExit("Set GFI_RUN_MUTATING_SMOKE_TESTS=1 to opt in.")
    if os.environ.get("APP_ENV", "development").lower() in {"production", "prod"}:
        raise SystemExit("Mutating smoke tests are disabled in production.")

    token = os.environ.get("GFI_TEST_ACCESS_TOKEN")
    if not token:
        raise SystemExit("GFI_TEST_ACCESS_TOKEN is required.")

    import requests

    base_url = os.environ.get("GFI_TEST_API_URL", "http://127.0.0.1:8000/api/v1")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }
    requests_to_run = [
        ("Clinical audit", "POST", "/clinical/audit-tooth", {
            "patient_id": 1,
            "tooth_number": 18,
            "proposed_condition": "Root Canal",
        }),
        ("Insurance pre-auth", "POST", "/agents/insurance/process/1/1", None),
        ("Retention scan", "POST", "/agents/retention/scan/1", None),
        ("Inventory monitor", "POST", "/agents/inventory/monitor/1", None),
    ]

    for label, method, path, payload in requests_to_run:
        response = requests.request(
            method,
            f"{base_url}{path}",
            headers=headers,
            json=payload,
            timeout=15,
        )
        print(f"{label}: HTTP {response.status_code}")
        response.raise_for_status()


if __name__ == "__main__":
    run_agent_api_smoke_test()
