import requests
import json

BASE_URL = "http://localhost:3002"

def test_analytics_and_rollout():
    print("=== Testing Analytics & Rollout Endpoints ===\n")

    # 1. Rollout Config GET
    print("1. GET /api/rollout/config")
    r = requests.get(f"{BASE_URL}/api/rollout/config")
    print(f"   Status: {r.status_code}")
    data = r.json()
    print(f"   Enabled: {data.get('enabled')}, Percentage: {data.get('percentage')}%")
    assert r.status_code == 200, "Expected 200"
    print("   ✅ OK\n")

    # 2. Rollout Config PUT
    print("2. PUT /api/rollout/config (set to 75%)")
    r = requests.put(f"{BASE_URL}/api/rollout/config", json={"percentage": 75})
    print(f"   Status: {r.status_code}")
    data = r.json()
    assert data.get("percentage") == 75, "Expected percentage=75"
    print("   ✅ OK\n")

    # 3. Reset to 100%
    print("3. PUT /api/rollout/config (reset to 100%)")
    r = requests.put(f"{BASE_URL}/api/rollout/config", json={"percentage": 100})
    assert r.json().get("percentage") == 100
    print("   ✅ OK\n")

    # 4. Analytics Distribution
    print("4. GET /api/analytics/distribution")
    r = requests.get(f"{BASE_URL}/api/analytics/distribution")
    print(f"   Status: {r.status_code}")
    print(f"   Buckets: {json.dumps(r.json(), indent=2)}")
    assert r.status_code == 200
    print("   ✅ OK\n")

    # 5. Analytics Criteria
    print("5. GET /api/analytics/criteria")
    r = requests.get(f"{BASE_URL}/api/analytics/criteria")
    print(f"   Status: {r.status_code}")
    print(f"   Data: {json.dumps(r.json(), indent=2)}")
    assert r.status_code == 200
    print("   ✅ OK\n")

    # 6. Analytics Trends
    print("6. GET /api/analytics/trends?days=7")
    r = requests.get(f"{BASE_URL}/api/analytics/trends?days=7")
    print(f"   Status: {r.status_code}")
    print(f"   Points: {len(r.json())}")
    assert r.status_code == 200
    print("   ✅ OK\n")

    # 7. Analytics Performers
    print("7. GET /api/analytics/performers")
    r = requests.get(f"{BASE_URL}/api/analytics/performers?limit=3")
    print(f"   Status: {r.status_code}")
    data = r.json()
    print(f"   Top: {len(data.get('top', []))}, Bottom: {len(data.get('bottom', []))}")
    assert r.status_code == 200
    print("   ✅ OK\n")

    print("=== All Analytics & Rollout Tests Passed ===")

if __name__ == "__main__":
    test_analytics_and_rollout()
