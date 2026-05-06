import pytest
import respx
from httpx import Response
from integrations.pipedrive.client import PipedriveClient

# Mock data
MOCK_API_TOKEN = "mock_api_token"
PIPEDRIVE_API_BASE = "https://api.pipedrive.com/v1"

@pytest.fixture
async def pipedrive_client():
    client = PipedriveClient(api_token=MOCK_API_TOKEN)
    return client

@pytest.mark.asyncio
async def test_create_person(pipedrive_client):
    async with respx.mock(base_url=PIPEDRIVE_API_BASE) as respx_mock:
        # Mock person creation endpoint
        respx_mock.post("/persons").mock(
            return_value=Response(201, json={"success": True, "data": {"id": 123, "name": "Jane Doe"}})
        )

        lead_data = {
            "name": "Jane Doe",
            "email": "jane@example.com",
            "phone": "555-0123"
        }

        result = await pipedrive_client.create_person(lead_data)
        
        assert result["id"] == 123
        assert result["name"] == "Jane Doe"

@pytest.mark.asyncio
async def test_create_deal(pipedrive_client):
    async with respx.mock(base_url=PIPEDRIVE_API_BASE) as respx_mock:
        respx_mock.post("/deals").mock(
            return_value=Response(201, json={"success": True, "data": {"id": 456, "title": "Big Deal"}})
        )

        deal_data = {
            "deal_name": "Big Deal",
            "estimated_value": 1000,
            "currency": "USD"
        }

        result = await pipedrive_client.create_deal(person_id=123, deal_data=deal_data)
        
        assert result["id"] == 456
        assert result["title"] == "Big Deal"
