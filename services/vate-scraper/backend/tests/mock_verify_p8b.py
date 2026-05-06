import asyncio
import json
from unittest.mock import MagicMock, patch, AsyncMock
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.getcwd(), 'backend'))

# 1. Mock problematic modules before they are imported by the code
mock_logger_manager = MagicMock()
sys.modules["services.subsystem_logger"] = mock_logger_manager
mock_logger_manager.get_logger.return_value = MagicMock()

# Create a mock engine module
mock_database = MagicMock()
mock_engine = MagicMock()
mock_database.engine = mock_engine
mock_database.Base = MagicMock()
sys.modules["database"] = mock_database

# 2. Now import the matcher (it will use our mocks)
from intelligence.matcher import DealMatcher

async def test_hybrid_matching():
    print("--- Starting Phase 8b Hybrid Matching Mock Test (Isolated) ---")
    
    # Setup Matcher Mocks
    matcher = DealMatcher()
    matcher.provider = MagicMock()
    matcher.provider.generate_embedding = AsyncMock(return_value=MagicMock(tolist=lambda: [0.1]*768))
    matcher.search_manager = MagicMock()
    
    # Scenario: No Internal Matches -> Trigger External Fallback
    matcher.search_manager.search_companies = AsyncMock(return_value=[])
    
    # Mock database connection for the matcher
    mock_conn = AsyncMock()
    
    # External result: One tech aggregator
    mock_external_row = {
        "id": 99,
        "name": "Global Tech Aggregators",
        "buyer_type": "AGGREGATOR",
        "website": "https://global-agg.com",
        "vector_score": 0.85
    }
    
    mock_res = MagicMock()
    mock_res.mappings.return_value = [mock_external_row]
    
    # Seller info (Internal query)
    mock_seller_res = MagicMock()
    mock_seller_res.mappings.return_value.fetchone.return_value = {
        "name": "Test SaaS",
        "profile_data": json.dumps({"narrative": "AI SaaS"}),
        "revenue": 5000000
    }
    
    # First execute is seller lookup, second is external buyers
    mock_conn.execute.side_effect = [mock_seller_res, mock_res]
    
    # Set up the engine mock to return our connected mock
    mock_engine.connect.return_value = mock_engine_connect = MagicMock()
    mock_engine_connect.__aenter__.return_value = mock_conn

    print("Testing Fallback to External Network...")
    results = await matcher.find_matches("CLIENT_001", limit=1)
    
    print(f"Results Found: {len(results)}")
    if results:
        print(f"Top Match: {results[0]['buyer_name']} (External: {results[0].get('is_external')})")
        print(f"Match Score: {results[0]['match_score']}")
        
        if results[0]['is_external'] is True:
            print("\n✅ PHASE 8b VERIFICATION SUCCESS: System correctly fell back to external network.")
        else:
            print("\n❌ PHASE 8b VERIFICATION FAILED: External hub not triggered or identified.")
    else:
        print("\n❌ PHASE 8b VERIFICATION FAILED: No matches returned.")

if __name__ == "__main__":
    asyncio.run(test_hybrid_matching())
