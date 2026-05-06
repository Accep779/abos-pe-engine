import requests
import json

VOLTAGENT_URL = "http://localhost:3002/api/evaluate/test-call-id-123"

def test_evaluation():
    print(f"Testing VoltAgent Evaluation at {VOLTAGENT_URL}")
    
    payload = {
        "transcript": [
            {"speaker": "agent", "text": "Hello, this is VoltAgent. How can I help you today?"},
            {"speaker": "lead", "text": "I'm interested in your solar panels."},
            {"speaker": "agent", "text": "Great! Do you have a budget in mind?"},
            {"speaker": "lead", "text": "Yes, about $20,000."},
            {"speaker": "agent", "text": "Are you the decision maker for this purchase?"},
            {"speaker": "lead", "text": "Yes, I own the house."},
            {"speaker": "agent", "text": "When are you looking to install?"},
            {"speaker": "lead", "text": "In the next 2 months."},
            {"speaker": "agent", "text": "Perfect. I'll have a setter call you to schedule a visit."}
        ]
    }
    
    try:
        response = requests.post(VOLTAGENT_URL, json=payload)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print("Evaluation Result:")
            print(json.dumps(data, indent=2))
        else:
            print(f"❌ FAILED: {response.text}")
            
    except Exception as e:
        print(f"❌ FAILED: {e}")

if __name__ == "__main__":
    test_evaluation()
