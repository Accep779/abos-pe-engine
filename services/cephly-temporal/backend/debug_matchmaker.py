import asyncio
import os
import sys
import time
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parent))

async def test_matchmaker():
    print("Starting Extremely Verbose Matchmaker Test...")
    
    from app.agents.matchmaker import MatchmakerAgent
    
    # Mock merchant (e.g., HVAC business we just 'bought')
    merchant_id = "m_hvac_test_001"
    agent = MatchmakerAgent(merchant_id=merchant_id)
    
    # Mock 'Acquisition' context
    product_data = {
        "id": "deal_hvac_2024",
        "title": "Comfort Air HVAC Services",
        "type": "SERVICE_ACQUISITION",
        "valuation": "$2.4M"
    }
    
    print(f"Reasoning about growth for: {product_data['title']}...")
    
    # MOCKING DB CALLS
    from unittest.mock import MagicMock
    mock_session = MagicMock()
    
    # Patch the agent's segment stats and memory to avoid DB
    async def mock_stats(session):
        return {"champions": 150, "loyal": 300, "at_risk": 450, "lapsed": 120, "lost": 80, "potential": 1000}
    agent._get_segment_stats = mock_stats
    
    async def mock_recall(product_id=None, limit=5):
        return [{"strategy": "intro_deal", "status": "completed", "metrics": {"open_rate": 22.5, "click_rate": 4.1}}]
    agent.memory.recall_campaign_outcomes = mock_recall
    
    # Path _log_thought to avoid internal API calls
    async def mock_log(*args, **kwargs): pass
    agent._log_thought = mock_log
    
    try:
        print("Running LLM Strategic Matching (This may take a moment)...")
        # LLM Router still needs keys. If they aren't there, it uses deterministic fallback.
        analysis = await agent.get_optimal_audience(
            product_data=product_data,
            strategy="INITIAL_GROWTH_LEVERAGE",
            session=mock_session
        )
        
        print("\nMATCHMAKER RESULTS:")
        print(f"Target Segments: {analysis.get('target_segments')}")
        print(f"Reasoning: {analysis.get('reasoning')}")
        print(f"Confidence: {analysis.get('confidence')}")
        print(f"Estimated Reach: {analysis.get('estimated_reach')}")
        
    except Exception as e:
        print(f"Test Failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_matchmaker())
