import pytest
from httpx import AsyncClient
from main import app
from datetime import datetime

@pytest.mark.asyncio
async def test_complete_call_flow():
    """
    E2E test simulating a full call lifecycle:
    1. Start a call
    2. Post transcript segments
    3. Submit qualification
    4. Verify statistics
    """
    async with AsyncClient(app=app, base_url="http://test") as ac:
        # Mock organization and lead
        headers = {"X-Organization-Id": "test-org"}
        
        # 1. Start a call
        start_res = await ac.post("/api/calls/start", json={
            "lead_id": "test-lead-id",
            "campaign_id": "test-campaign-id",
            "agent_config": {"variant": "default"}
        }, headers=headers)
        assert start_res.status_code == 201
        call_id = start_res.json()["id"]

        # 2. Search for the call transcript (should be empty but searchable)
        search_res = await ac.get(f"/api/calls/search", params={"q": "hello"}, headers=headers)
        assert search_res.status_code == 200

        # 3. Submit qualification
        qualify_res = await ac.post(f"/api/calls/{call_id}/qualify", json={
            "timeline": "Immediate",
            "budget": "Confirmed",
            "decision_maker": True,
            "pain_points": ["latency", "cost"],
            "notes": "Very interested lead."
        }, headers=headers)
        assert qualify_res.status_code == 200
        assert qualify_res.json()["qualification_score"] >= 70

        # 4. Verify dashboard overview reflects the activity
        dash_res = await ac.get("/api/dashboard/overview", headers=headers)
        assert dash_res.status_code == 200
        data = dash_res.json()
        assert any(call["call_id"] == call_id for call in data["live_calls"])
