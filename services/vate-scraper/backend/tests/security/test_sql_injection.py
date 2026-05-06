import pytest
from sqlalchemy import text
from services.hybrid_search import HybridSearchManager
from unittest.mock import AsyncMock, MagicMock

@pytest.mark.asyncio
async def test_hybrid_search_sql_injection(test_db):
    """
    Verifies that malicious SQL input in the search query is treated as a literal string
    and does not alter the SQL structure.
    """
    # Mock the embedding provider to avoid external calls
    mock_provider = AsyncMock()
    mock_provider.embed_query.return_value = [0.1, 0.2, 0.3] # Fake vector
    
    manager = HybridSearchManager(provider=mock_provider)
    
    # Payload designed to break out of a string literal or WHERE clause
    # If vulnerable: might return all rows or error with syntax
    malicious_inputs = [
        "' OR '1'='1",
        "'; DROP TABLE companies; --",
        "admin' --",
        "UNION SELECT 1, 'hacked', '{}', 0, 0, 0, 0, 0 --"
    ]
    
    for payload in malicious_inputs:
        # We assume the database fixture is mocked or real. 
        # If mocked (MockSession from conftest), we need to ensure it checks 'execute' args.
        # But `HybridSearchManager` creates its own connection via `engine.connect()`.
        # So we relying on the fact that `database.engine` is used.
        # In our test environment, `engine` might be real (asyncpg) or mocked.
        # Given `conftest.py`, `engine` is likely pointing to the real DB URL provided in env?
        # Or we should patch `engine.connect` to inspect the call.
        
        # Let's verify by Inspection using a Mock Engine if possible, 
        # OR run against the test DB if it's set up. 
        # Since we want to verify the CODE constructs the query correctly, mocking engine.connect is best.
        
        with pytest.MonkeyPatch.context() as m:
            # Create the mock connection that processes queries
            mock_conn = AsyncMock()
            
            # Configure execute result to avoid iteration error
            mock_result = MagicMock()
            mock_result.mappings.return_value = [] # Empty result set
            mock_conn.execute.return_value = mock_result

            # Create the context manager returned by connect()
            # It must be an AsyncMock so 'async with' works
            mock_ctx = AsyncMock()
            mock_ctx.__aenter__.return_value = mock_conn
            
            # engine.connect() is synchronous, returns the context manager
            mock_connect = MagicMock(return_value=mock_ctx)
            
            # Create a mock engine
            mock_engine = MagicMock()
            mock_engine.connect = mock_connect
            
            # Patch the engine OBJECT in hybrid_search module to use our mock
            from services import hybrid_search
            m.setattr(hybrid_search, "engine", mock_engine)
            
            # Run the search
            await manager.search_companies(query=payload)
            
            # INSPECTION: Ensure the query was executed with text() and bound params
            assert mock_conn.execute.called
            
            # args[0] is the SQL statement (text object or string)
            # args[1] (or kwargs) are the params
            call_args = mock_conn.execute.call_args
            stmt = call_args[0][0]
            params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1]
            
            # 1. Verify params contain the payload exactly (not sanitized/stripped, but passed as value)
            assert params['query'] == payload
            
            # 2. Verify SQL text relies on :query placeholder, NOT the payload string literal
            sql_str = str(stmt)
            assert ":query" in sql_str
            assert payload not in sql_str # The payload should NOT be in the raw SQL string
            
            print(f"Verified safety for payload: {payload}")
