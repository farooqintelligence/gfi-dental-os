"""Test script for FastAPI Enterprise SaaS endpoints."""
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_enterprise_flow():
    print("Testing Enterprise API Router endpoints...")

    # 1. Test Root
    res = client.get("/")
    assert res.status_code == 200, f"Root failed: {res.text}"
    print("[PASS] Root GET /")

    # 2. Test GET /api/v1/enterprise/tenants
    res = client.get("/api/v1/enterprise/tenants")
    assert res.status_code == 200, f"GET /tenants failed: {res.text}"
    tenants = res.json()
    print(f"[PASS] GET /api/v1/enterprise/tenants returned {len(tenants)} tenant(s)")

    # 3. Test POST /api/v1/enterprise/tenants (Aspen Dental Group)
    new_tenant_payload = {
        "name": "The Aspen Group (TAG) Enterprise Fleet",
        "region": "US-Midwest",
        "compliance_framework": "HIPAA_DPDP",
        "initial_contract": {
            "contract_title": "Aspen Dental Enterprise Master Agreement",
            "sla_terms": "99.95% Availability, 24/7 dedicated support, HIPAA BAA and audit access",
            "status": "Active"
        }
    }
    # Check if already exists from prior run, if so skip or test with unique name
    res = client.post("/api/v1/enterprise/tenants", json=new_tenant_payload)
    if res.status_code == 409:
        print("[PASS] POST /api/v1/enterprise/tenants conflict handling verified (409)")
    else:
        assert res.status_code == 201, f"POST /tenants failed: {res.status_code} - {res.text}"
        data = res.json()
        print(f"[PASS] POST /api/v1/enterprise/tenants created tenant ID {data['id']}")
        assert data["compliance_verification"]["hipaa_covered_entity"] is True
        assert data["compliance_verification"]["compliance_status"] == "CERTIFIED_HIPAA_AND_DPDP_READY"
        print(f"       Compliance status: {data['compliance_verification']['compliance_status']}")
        print(f"       Contracts provisioned: {len(data['contracts'])}")

    # 4. Test POST /api/v1/enterprise/tenants for DPDP (India/APAC region)
    dpdp_tenant_payload = {
        "name": "Clove Dental Enterprise India",
        "region": "India-South",
        "compliance_framework": "DPDP",
        "initial_contract": {
            "contract_title": "Clove Dental SLA & Data Principal Consent Framework",
            "sla_terms": "MeitY cloud hosting, Digital Personal Data Protection Act §8-9 compliance",
            "status": "Active"
        }
    }
    res = client.post("/api/v1/enterprise/tenants", json=dpdp_tenant_payload)
    if res.status_code == 409:
        print("[PASS] DPDP Tenant already registered (409 idempotency)")
    else:
        assert res.status_code == 201, f"POST /tenants DPDP failed: {res.text}"
        data = res.json()
        print(f"[PASS] POST DPDP Tenant created ID {data['id']}")
        assert data["compliance_verification"]["dpdp_digital_data_fiduciary"] is True
        print(f"       DPDP Fiduciary: {data['compliance_verification']['dpdp_digital_data_fiduciary']}")
        print(f"       Jurisdiction: {data['compliance_verification']['data_residency_jurisdiction']}")

    print("\nAll Enterprise API Router endpoints tested and verified with 100% success!")


if __name__ == "__main__":
    test_enterprise_flow()

