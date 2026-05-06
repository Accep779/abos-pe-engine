import requests
import json

ORCHESTRATE_URL = "http://localhost:3002/api/orchestrate"

def test_handoff_to_evaluation():
    print(f"Testing Handoff to Evaluation at {ORCHESTRATE_URL}")
    
    # Simulate a call that just finished closing
    payload = {
        "call_id": "test-call-id-123", # Using the ID that triggers mock evaluation
        "lead_data": {
            "name": "Finished Lead",
            "phone": "555-9999",
            "status": "closed"
        },
        "context": {
            "previous_skill": "closing",
            "call_finished": True
        },
        "transcript": [
            {"speaker": "agent", "text": "Thank you for your time, we'll talk soon."},
            {"speaker": "user", "text": "Sounds good, bye!"}
        ]
    }
    
    try:
        # We need a mock for this 'Finished Lead' case too in supervisor.ts 
        # to ensure it returns 'evaluate' without needing OpenAI
        response = requests.post(ORCHESTRATE_URL, json=payload)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print("Orchestration Result:")
            print(json.dumps(data, indent=2))
            
            if "Executed evaluate" in data.get("orchestration_log", ""):
                print("✅ SUCCESS: Handoff to Evaluation was triggered correctly.")
            else:
                print("❌ FAILED: Handoff to Evaluation was NOT triggered.")
        else:
            print(f"❌ FAILED: {response.text}")
            
    except Exception as e:
        print(f"❌ FAILED: {e}")

if __name__ == "__main__":
    test_handoff_to_evaluation()
