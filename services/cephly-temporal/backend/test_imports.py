import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))

print("Step 1: Importing app.models...")
try:
    from app.models import Deal, Merchant, Customer, Campaign, AgentThought, LLMUsageLog
    print("✅ Step 1 Success!")
except Exception as e:
    print(f"❌ Step 1 Failed: {e}")

print("Step 2: Importing MatchmakerAgent...")
try:
    from app.agents.matchmaker import MatchmakerAgent
    print("✅ Step 2 Success!")
except Exception as e:
    print(f"❌ Step 2 Failed: {e}")
