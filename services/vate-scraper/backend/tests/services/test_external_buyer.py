import pytest
from unittest.mock import AsyncMock, MagicMock
from services.external_buyer_service import ExternalBuyerService

@pytest.mark.asyncio
async def test_find_potential_buyers():
    # 1. Setup Mock Provider
    mock_provider = AsyncMock()
    mock_provider.embed_query.return_value = [0.1, 0.2, 0.3]
    
    service = ExternalBuyerService(provider=mock_provider)
    
    # 2. Setup Mock DB
    mock_conn = AsyncMock()
    mock_ctx = AsyncMock()
    mock_ctx.__aenter__.return_value = mock_conn
    mock_connect = MagicMock(return_value=mock_ctx)
    
    # Mock row data
    mock_row = {
        "id": 1,
        "name": "PE Firm A",
        "buyer_type": "PE_FIRM",
        "website": "example.com",
        "contact_email": "contact@example.com",
        "investment_thesis": "SaaS focus",
        "match_score": 0.95,
        "enrichment_confidence": 0.8
    }
    
    # Configure execute result
    mock_result = MagicMock()
    mock_result.mappings.return_value = [mock_row]
    mock_conn.execute.return_value = mock_result
    
    # Patch engine
    with pytest.MonkeyPatch.context() as m:
        from services import external_buyer_service
        
        # Mock engine object
        mock_engine = MagicMock()
        mock_engine.connect = mock_connect
        m.setattr(external_buyer_service, "engine", mock_engine)
        
        # 3. Execute
        results = await service.find_potential_buyers(
            seller_profile_text="SaaS Company", 
            seller_revenue=5000000, 
            limit=1
        )
        
        # 4. Assert
        assert len(results) == 1
        assert results[0]["name"] == "PE Firm A"
        assert results[0]["match_score"] == 0.95
        
        # Verify SQL params
        args, kwargs = mock_conn.execute.call_args
        params = args[1] if len(args) > 1 else kwargs
        assert params["revenue"] == 5000000
        assert params["limit"] == 1
