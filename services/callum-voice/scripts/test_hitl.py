import requests
import json

BASE_URL = "http://localhost:3002"

def test_hitl():
    print("=== Testing HITL Controls ===\n")
    test_call_id = "test-hitl-call-001"
    
    # 1. Pause
    print(f"1. Pausing call {test_call_id}...")
    r = requests.post(f"{BASE_URL}/api/hitl/pause/{test_call_id}")
    print(f"   Status: {r.status_code}")
    data = r.json()
    print(f"   Response: {json.dumps(data, indent=2)}")
    assert data.get("status") == "paused", "Expected status=paused"
    print("   ✅ Pause OK\n")
    
    # 2. Orchestrate while paused — should be skipped
    print(f"2. Orchestrating while paused...")
    r = requests.post(f"{BASE_URL}/api/orchestrate", json={
        "call_id": test_call_id,
        "lead_data": {"name": "Test Lead", "phone": "555-0000"},
        "context": {}
    })
    print(f"   Status: {r.status_code}")
    data = r.json()
    print(f"   Log: {data.get('orchestration_log')}")
    assert "paused" in data.get("orchestration_log", "").lower(), "Expected paused response"
    print("   ✅ Paused orchestration correctly blocked\n")

    # 3. Resume
    print(f"3. Resuming call {test_call_id}...")
    r = requests.post(f"{BASE_URL}/api/hitl/resume/{test_call_id}")
    print(f"   Status: {r.status_code}")
    data = r.json()
    assert data.get("status") == "active", "Expected status=active"
    print("   ✅ Resume OK\n")

    # 4. Escalate
    print(f"4. Escalating call {test_call_id}...")
    r = requests.post(f"{BASE_URL}/api/hitl/escalate/{test_call_id}")
    print(f"   Status: {r.status_code}")
    data = r.json()
    assert data.get("status") == "escalated", "Expected status=escalated"
    print("   ✅ Escalate OK\n")

    # 5. Orchestrate while escalated — should return escalate
    print(f"5. Orchestrating while escalated...")
    r = requests.post(f"{BASE_URL}/api/orchestrate", json={
        "call_id": test_call_id,
        "lead_data": {"name": "Test Lead", "phone": "555-0000"},
        "context": {}
    })
    data = r.json()
    print(f"   Log: {data.get('orchestration_log')}")
    assert "escalat" in data.get("orchestration_log", "").lower(), "Expected escalated response"
    print("   ✅ Escalated orchestration correctly blocked\n")

    print("=== All HITL Tests Passed ===")

if __name__ == "__main__":
    test_hitl()
