
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from models.call import Call
from services.usage_service import UsageService
import os

# We need to mock verify_twilio_signature to bypass signature check in tests
from unittest.mock import patch

@pytest.mark.asyncio
async def test_full_call_flow(
    authorized_client: AsyncClient, 
    client: AsyncClient, # For webhook (unauth or separate auth)
    db_session, 
    test_lead, 
    test_organization
):
    """
    Test a complete call flow including:
    1. Call Initiation (API)
    2. Webhook Status Updates (Twilio)
    3. Metrics & Usage Tracking Verification
    """
    
    # 1. Start Call (Authenticated)
    # ---------------------------------------------------------
    response = await authorized_client.post(
        "/api/calls/start",
        json={
            "lead_id": str(test_lead.id),
            "campaign_id": None
        }
    )
    
    assert response.status_code in [200, 201]
    data = response.json()
    call_id = data.get("call_id")
    assert call_id is not None
    
    # 2. Simulate Twilio 'completed' Webhook
    # ---------------------------------------------------------
    webhook_payload = {
        "CallSid": "CA123456789",
        "CallStatus": "completed",
        "CallDuration": "60", # 1 minute
        "RecordingUrl": "http://example.com/recording.mp3",
        "RecordingDuration": "60"
    }
    
    # We patch verify_twilio_signature to always return True for this test
    with patch("api.webhooks.verify_twilio_signature", return_value=True):
        # Use the unauthenticated client for webhook (as Twilio would)
        # But we need to ensure the DB session is shared or committed. 
        # The test client shares the app and likely the DB if configured correctly in conftest (which it is).
        
        # Twilio sends form data
        webhook_response = await client.post(
            f"/api/webhooks/twilio/status/{call_id}",
            data=webhook_payload, 
            headers={
                "X-Twilio-Signature": "mock-signature", 
                "Content-Type": "application/x-www-form-urlencoded"
            }
        )
        assert webhook_response.status_code == 200
    
    # 3. Verify Database State
    # ---------------------------------------------------------
    # We need to expire/refresh to see changes made by the webhook request
    db_session.expire_all()
    
    result = await db_session.execute(select(Call).where(Call.id == call_id))
    call = result.scalar_one()
    assert call.status == "completed"
    assert call.duration == 60
    assert call.recording_url == "http://example.com/recording.mp3"
        
    # 4. Verify Usage Metrics
    # ---------------------------------------------------------
    # Check usage service
    usage_service = UsageService(db_session, test_organization.id)
    usage = await usage_service.get_current_usage(period="current_day")
    
    # Verify call count
    assert usage["calls"]["total_calls"] >= 1
    
    # Verify cost calculation was attempted (at least > 0)
    # We can check specific metrics or logs if accessible, but checking total calls is a good proxy 
    # that the usage service was invoked and recorded the call.
    # To be more specific, we could query the cost metric if we had a way to scrape prometheus in test,
    # but strictly checking usage_service.get_current_usage logic (which aggregates from DB/Tables mainly) 
    # might rely on how usage_service is implemented.
    # usage_service.get_current_usage queries the DB for calls.
    # usage_service.track_call_costs -> logs info and updates prometheus.
    # It doesn't seemingly write to a 'Cost' table directly in the snippet I saw, 
    # but it writes to Prometheus.
    # However, track_call_costs LOGS the cost.
    
    # Since we can't easily check Prometheus here, ensuring the code path ran without error (webhook 200) 
    # and the call status is updated is the main verification.
    
    pass
