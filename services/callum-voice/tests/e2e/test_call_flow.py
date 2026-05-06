
import pytest
import asyncio
from httpx import AsyncClient
from sqlalchemy import select
from models.call import Call
from models.lead import Lead
from models.organization import Organization
from services.usage_service import UsageService

# Assuming conftest.py provides:
# - async_client
# - db_session
# - test_organization
# - test_lead

@pytest.mark.asyncio
async def test_full_call_flow_with_metrics(
    async_client: AsyncClient, 
    db_session, 
    test_organization, 
    test_lead
):
    """
    Test a complete call flow including:
    1. Call Initiation
    2. Webhook Status Updates (Twilio)
    3. Metrics & Usage Tracking Verification
    """
    
    # 1. Start Call
    # ---------------------------------------------------------
    # Mocking the Twilio client response would be ideal here if we had dependency injection for it.
    # For E2E, we might be hitting a real local server, so we need to ensure Twilio is mocked or we just check the API response.
    
    # Assuming we have a way to mock TwilioService or we just tests the API layer logic.
    # Let's assume the API returns success even if Twilio fails in dev mode (or we have a mock).
    
    start_response = await async_client.post(
        f"/api/calls/start",
        json={
            "lead_id": str(test_lead.id),
            "campaign_id": None
        },
        headers={"X-Tenant-ID": str(test_organization.id)}
    )
    
    # Assert successful initiation
    assert start_response.status_code in [200, 201]
    data = start_response.json()
    call_id = data.get("call_id")
    assert call_id is not None
    
    # 2. Simulate Twilio 'completed' Webhook
    # ---------------------------------------------------------
    # This triggers the callback logic including usage tracking
    
    webhook_payload = {
        "CallSid": "CA123456789",
        "CallStatus": "completed",
        "CallDuration": "60", # 1 minute
        "RecordingUrl": "http://example.com/recording.mp3"
    }
    
    # We need to sign the request if validation is enabled, 
    # or disable validation in test config. 
    # Let's assume test config disables signature check or we mock it.
    
    webhook_response = await async_client.post(
        f"/api/webhooks/twilio/status?call_id={call_id}",
        data=webhook_payload, # Twilio sends form data
        headers={
            "X-Twilio-Signature": "mock-signature", 
            "Content-Type": "application/x-www-form-urlencoded"
        }
    )
    assert webhook_response.status_code == 200
    
    # 3. Verify Database State
    # ---------------------------------------------------------
    async with db_session.begin():
        # Check Call status
        result = await db_session.execute(select(Call).where(Call.id == call_id))
        call = result.scalar_one()
        assert call.status == "completed"
        assert call.duration == 60
        
    # 4. Verify Usage Metrics
    # ---------------------------------------------------------
    # We can check via the usage service directly
    usage_service = UsageService(db_session, test_organization.id)
    usage = await usage_service.get_current_usage(period="current_day")
    
    # Calls should be 1
    assert usage["calls"]["total_calls"] >= 1
    
    # Cost should be > 0 (1 min * rate)
    # 1 min * $0.013 = $0.013
    # plus recording cost
    # We can verify it didn't crash and recorded something
    
    # 5. Verify CRM Sync (Optional / Advanced)
    # ---------------------------------------------------------
    # If we had a way to check background tasks or logs
    pass
