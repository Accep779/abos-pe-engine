import asyncio
import os
import sys
import json
from pathlib import Path

# Add backend to sys.path
backend_path = str(Path(__file__).parent.parent.absolute())
if backend_path not in sys.path:
    sys.path.append(backend_path)

async def run_multi_agent_simulation():
    print("--- 🤖 Phase 19: Multi-Agent 'Anomaly Audit' Simulation ---")
    
    # Mock lead data with 'Audit Lead' trigger
    lead_data = {
        "id": "442",
        "name": "Audit Lead",
        "industry": "Software",
        "details": "Potential EBITDA discrepancy detected in Q4."
    }
    
    brief = {
        "target_id": "442",
        "objective": "Analyze OPEX spike in Q4 2023",
        "search_keys": ["EBITDA", "OPEX", "software_spends"]
    }
    
    print(f"\n[1] Strategic Manager (Hub) → Dispatched Targeted Brief for Deal {lead_data['id']}")
    print(json.dumps(brief, indent=2))
    
    # 2. Specialist Execution (Spoke)
    print("\n[2] Financial Specialist (VATE) → Executing reasoning loop with Interactive Discovery...")
    
    try:
        from app.agents.financial_agent import FinancialSpecialistAgent
        agent = FinancialSpecialistAgent()
        result = await agent.execute_brief(brief)
        
        print("\n[3] Simulation Success! Final Analysis Result:")
        print(json.dumps(result, indent=2))
        
    except Exception as e:
        print(f"\nSimulation failure: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(run_multi_agent_simulation())
