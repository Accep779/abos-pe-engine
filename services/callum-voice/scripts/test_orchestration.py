import requests
import json
import time

# Configuration
VOLTAGENT_URL = "http://localhost:3002/api/orchestrate"

def test_orchestration():
    print(f"Testing VoltAgent Orchestration at {VOLTAGENT_URL}")
    
    # Mock data
    payload = {
        "call_id": "test-call-id-123",
        "lead_data": {
            "name": "John Doe",
            "phone": "+15550000000",
            "email": "john@example.com",
            "status": "new",
            "qualification_data": {}
        },
        "context": {
            "previous_calls": 0
        }
    }
    
    try:
        start_time = time.time()
        response = requests.post(VOLTAGENT_URL, json=payload)
        end_time = time.time()
        
        print(f"Status Code: {response.status_code}")
        print(f"Time Taken: {end_time - start_time:.2f}s")
        
        if response.status_code == 200:
            data = response.json()
            print("Response Data:")
            print(json.dumps(data, indent=2))
            
            if data.get("success"):
                print("✅ PASSED: Orchestration successful")
            else:
                print("❌ FAILED: Orchestration returned success=false")
        else:
            print(f"❌ FAILED: API Error {response.text}")
            
    except Exception as e:
        print(f"❌ FAILED: Connection error: {e}")

if __name__ == "__main__":
    test_orchestration()
