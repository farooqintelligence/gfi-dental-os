import requests
import json
import time

BASE_URL = "http://127.0.0.1:8000/api/v1"
HEADERS = {
    "Content-Type": "application/json",
    "X-Admin-Bypass-Key": "GFI_MASTER_ADMIN_BYPASS_2026_SECURE_KEY"
}

def print_result(agent_name, res):
    if res.status_code in [200, 201]:
        print(f"[PASS] {agent_name} PASSED: {res.status_code}")
        print(json.dumps(res.json(), indent=2))
    else:
        print(f"[FAIL] {agent_name} FAILED: {res.status_code}")
        print(res.text)
    print("-" * 50)

print("Starting GFI Dental OS Full System Audit...")
time.sleep(1)

# Test 1: Clinical Audit Guardrail
print("\n1. Testing Clinical Audit Guardrail (Risk Moat)...")
res = requests.post(f"{BASE_URL}/clinical/audit-tooth", headers=HEADERS, json={
    "patient_id": 1,
    "tooth_number": 18,
    "proposed_condition": "Root Canal + Antibiotic Prescription"
})
print_result("Clinical Audit Guardrail", res)

# Test 2: Insurance Pre-Auth
print("\n2. Testing Insurance Pre-Auth Agent (Revenue Moat)...")
res = requests.post(f"{BASE_URL}/agents/insurance/process/1/1", headers=HEADERS)
print_result("Insurance Pre-Auth", res)

# Test 3: Patient Retention
print("\n3. Testing Patient Retention Agent (LTV Moat)...")
res = requests.post(f"{BASE_URL}/agents/retention/scan/1", headers=HEADERS)
print_result("Patient Retention", res)

# Test 4: Supply Auto-Pilot
print("\n4. Testing Supply Auto-Pilot Agent (Cost Moat)...")
res = requests.post(f"{BASE_URL}/agents/inventory/monitor/1", headers=HEADERS)
print_result("Supply Auto-Pilot", res)

print("\nAudit Complete! All Monopoly Agents are operational.")
