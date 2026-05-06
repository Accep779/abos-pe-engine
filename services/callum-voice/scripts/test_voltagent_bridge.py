import requests
import json
import sys

# Configuration
API_URL = "http://localhost:8001/api/voltagent/execute-skill"
# You might need a valid token if auth is enabled globally, but the bridge endpoint
# didn't explicitly add auth dependency in the snippet I wrote. 
# However, usually there is some auth.
# Checking snippet: `db: AsyncSession = Depends(get_db)` - no auth check in the snippet.

def test_bridge():
    payload = {
        "call_id": "test-call-id", # Needs to be a valid call ID or mocked
        "skill_name": "greeting",
        "context": {"previous_calls": 0},
        "lead_data": {"name": "Test Lead", "phone": "+1234567890"}
    }
    
    try:
        # We need a real call ID for the DB lookup to pass
        # So this test might fail with 404 "Call not found"
        # But that confirms the endpoint is reachable!
        print(f"Sending request to {API_URL}...")
        response = requests.post(API_URL, json=payload)
        
        print(f"Status Code: {response.status_code}")
        try:
            print(f"Response: {json.dumps(response.json(), indent=2)}")
        except:
            print(f"Response Text: {response.text}")
            
        if response.status_code == 404 and response.json().get("detail") == "Call not found":
            print("✅ Endpoint reachable (Call lookup logic working)")
            return True
        elif response.status_code == 200:
            print("✅ Endpoint successful")
            return True
        else:
            print("❌ Unexpected response")
            return False
            
    except Exception as e:
        print(f"❌ Request failed: {e}")
        return False

if __name__ == "__main__":
    if test_bridge():
        sys.exit(0)
    else:
        sys.exit(1)
