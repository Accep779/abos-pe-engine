import requests
import json

ORCHESTRATE_URL = "http://localhost:3002/api/orchestrate"

def test_setter_flow():
    print(f"Testing Setter Agent flow at {ORCHESTRATE_URL}")
    
    # Simulate a qualified lead (score > 70)
    payload = {
        "call_id": "test-call-id-123",
        "lead_data": {
            "name": "Qualified Lead",
            "phone": "555-5555",
            "status": "qualified",
            "qualification_data": {
                "score": 85
            }
        },
        "context": {
            "previous_skill": "qualification",
            "qualified": True
        }
    }
    
    try:
        response = requests.post(ORCHESTRATE_URL, json=payload)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print("Orchestration Result:")
            print(json.dumps(data, indent=2))
            
            if "Executed setter" in data.get("orchestration_log", ""):
                print("✅ SUCCESS: Setter Agent was triggered correctly.")
            else:
                print("❌ FAILED: Setter Agent was NOT triggered.")
        else:
            print(f"❌ FAILED: {response.text}")
            
    except Exception as e:
        print(f"❌ FAILED: {e}")

if __name__ == "__main__":
    test_setter_flow()
