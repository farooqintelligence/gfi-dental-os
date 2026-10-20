"""Comprehensive test suite for ECAH Multi-Agent Mesh service and endpoints."""
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_ecah_mesh():
    print("Beginning ECAH Multi-Agent Mesh verification...")

    # 1. Test Status
    res = client.get("/api/v1/ecah/status")
    assert res.status_code == 200, f"Status failed: {res.text}"
    status_data = res.json()
    assert status_data["model"] == "gemini-2.5-flash"
    assert status_data["status"] == "operational"
    print(f"[PASS] GET /api/v1/ecah/status (Model: {status_data['model']})")

    # 2. Test Emergency Triage - RED Priority (Airway threat / severe cellulitis)
    red_payload = {
        "workflow_type": "emergency_triage",
        "payload": "Patient presents with rapidly spreading submandibular facial swelling, high fever, and difficulty breathing and swallowing after a lower molar toothache."
    }
    res = client.post("/api/v1/ecah/execute", json=red_payload)
    assert res.status_code == 200, f"Execute Red failed: {res.text}"
    data = res.json()
    assert data["status"] == "success"
    result = data["result"]
    assert result["triage_level"] == "Red"
    assert result["priority_score"] >= 80
    assert len(result["triage_actions"]) > 0
    print(f"[PASS] Emergency Triage RED: Score={result['priority_score']}, Urgency='{result['clinical_urgency']}'")

    # 3. Test Emergency Triage - YELLOW Priority (Pulpitis / Localized Abscess)
    yellow_payload = {
        "workflow_type": "emergency_triage",
        "payload": "Patient reports severe throbbing pain in tooth #30 that keeps them awake at night. Tooth is tender to percussion with localized swelling near the gumline."
    }
    res = client.post("/api/v1/ecah/execute", json=yellow_payload)
    assert res.status_code == 200, f"Execute Yellow failed: {res.text}"
    data = res.json()
    result = data["result"]
    assert result["triage_level"] == "Yellow"
    assert 50 <= result["priority_score"] <= 85
    print(f"[PASS] Emergency Triage YELLOW: Score={result['priority_score']}, Urgency='{result['clinical_urgency']}'")

    # 4. Test Statutory Compliance Audit - HIPAA PHI Exposure (Unmasked SSN & Direct Phone)
    hipaa_notes = (
        "Patient John Doe (SSN: 123-45-6789, Phone: +1-555-0199) presented for emergency evaluation. "
        "Diagnosed with irreversible pulpitis on tooth #19. Completed root canal therapy (CDT D3330) and placed composite restoration."
    )
    hipaa_payload = {
        "workflow_type": "compliance_audit",
        "payload": hipaa_notes
    }
    res = client.post("/api/v1/ecah/execute", json=hipaa_payload)
    assert res.status_code == 200, f"Execute HIPAA failed: {res.text}"
    data = res.json()
    result = data["result"]
    assert result["compliance_status"] == "FLAGGED_RISK"
    assert result["hipaa_audit"]["status"] == "FLAGGED"
    assert any("SSN" in p for p in result["pii_phi_detected"])
    assert result["diagnostic_justification"]["valid"] is True
    print(f"[PASS] Compliance Audit HIPAA Flagged: PII detected={result['pii_phi_detected']}")
    print(f"       Diagnostic Justification Score: {result['diagnostic_justification']['substantiation_score']}")

    # 5. Test Statutory Compliance Audit - India DPDP Act 2023 (Unmasked Aadhaar ID)
    dpdp_notes = (
        "Patient Ramesh Kumar, Aadhaar 2345 6789 0123, visited clinic for deep caries restoration. "
        "Excavated decay on tooth #46 and restored with light cure composite."
    )
    dpdp_payload = {
        "workflow_type": "compliance_audit",
        "payload": dpdp_notes
    }
    res = client.post("/api/v1/ecah/execute", json=dpdp_payload)
    assert res.status_code == 200, f"Execute DPDP failed: {res.text}"
    data = res.json()
    result = data["result"]
    assert result["compliance_status"] == "FLAGGED_RISK"
    assert result["dpdp_audit"]["status"] == "FLAGGED"
    assert any("Aadhaar" in p for p in result["pii_phi_detected"])
    print(f"[PASS] Compliance Audit DPDP Flagged: PII detected={result['pii_phi_detected']}")

    # 6. Test Full Mesh Coordinated Workflow
    full_payload = {
        "workflow_type": "full_mesh",
        "payload": "Patient arrived with facial swelling and pain in lower left quadrant. Diagnosis: periapical abscess, procedure planned: root canal."
    }
    res = client.post("/api/v1/ecah/execute", json=full_payload)
    assert res.status_code == 200, f"Execute Full Mesh failed: {res.text}"
    data = res.json()
    result = data["result"]
    assert "emergency_triage" in result
    assert "compliance_audit" in result
    print(f"[PASS] Full Mesh Execution: Coordinated triage level={result['emergency_triage']['triage_level']}, Compliance={result['compliance_audit']['compliance_status']}")

    # 7. Test Error Handling for Invalid Workflow
    invalid_payload = {
        "workflow_type": "non_existent_workflow",
        "payload": "Some arbitrary payload."
    }
    res = client.post("/api/v1/ecah/execute", json=invalid_payload)
    assert res.status_code == 400, f"Invalid workflow should return 400, got {res.status_code}"
    print("[PASS] Error Handling: Invalid workflow_type rejected with HTTP 400")

    print("\n All ECAH Multi-Agent Mesh tests passed with 100% compliance & accuracy!")


if __name__ == "__main__":
    test_ecah_mesh()

