import pytest
import respx
from httpx import Response
from integrations.salesforce.client import SalesforceClient

# Mock data
MOCK_INSTANCE_URL = "https://mock-instance.salesforce.com"
MOCK_ACCESS_TOKEN = "mock_access_token"

@pytest.fixture
async def salesforce_client():
    # Mock token manager to avoid real auth
    client = SalesforceClient()
    client._instance_url = MOCK_INSTANCE_URL
    
    class AsyncMockTokenManager:
        async def get_valid_access_token(self):
            return MOCK_ACCESS_TOKEN
            
    client._token_manager = AsyncMockTokenManager()
    return client

@pytest.mark.asyncio
async def test_create_lead(salesforce_client):
    async with respx.mock(base_url=MOCK_INSTANCE_URL) as respx_mock:
        # Mock lead creation endpoint
        respx_mock.post("/services/data/v59.0/sobjects/Lead").mock(
            return_value=Response(201, json={"id": "00Q5g000003b4eUEAQ", "success": True, "errors": []})
        )

        lead_data = {
            "name": "John Doe",
            "email": "john@example.com",
            "company": "Example Corp"
        }
        
        result = await salesforce_client.create_lead(lead_data)
        
        assert result["success"] is True
        assert result["id"] == "00Q5g000003b4eUEAQ"

@pytest.mark.asyncio
async def test_create_opportunity(salesforce_client):
    async with respx.mock(base_url=MOCK_INSTANCE_URL) as respx_mock:
        # Mock opportunity creation endpoint
        respx_mock.post("/services/data/v59.0/sobjects/Opportunity").mock(
            return_value=Response(201, json={"id": "0065g000003b4eUEAQ", "success": True, "errors": []})
        )
        
        # Mock association endpoint
        respx_mock.post("/services/data/v59.0/sobjects/OpportunityContactRole").mock(
            return_value=Response(201, json={"success": True})
        )

        opp_data = {
            "opportunity_name": "Big Deal",
            "stage": "Prospecting",
            "estimated_value": 50000
        }
        
        result = await salesforce_client.create_opportunity(contact_id="0035g000003b4eUEAQ", opp_data=opp_data)
        
        assert result["success"] is True
        assert result["id"] == "0065g000003b4eUEAQ"
