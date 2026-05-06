#!/usr/bin/env python3
"""
Webhook handlers for Twilio and CRMs
Includes signature verification, AMD handling, call transfers, and more
"""
import os
from datetime import datetime
from fastapi import APIRouter, Request, HTTPException, status, Depends, BackgroundTasks
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from dependencies.db import get_db
from models.call import Call
from models.crm_sync import CRMWebhookLog
from services.usage_service import UsageService
from twilio_security import verify_twilio_signature
from services.transcript_service import TranscriptService
from services.evaluation_service import EvaluationService
from websocket_server import (
    broadcast_call_started,
    broadcast_call_ended,
    broadcast_agent_status,
    redis_client
)

router = APIRouter()


async def verify_twilio_request(request: Request) -> dict:
    """Verify Twilio webhook signature and return form data."""
    # Get signature from header
    signature = request.headers.get("X-Twilio-Signature", "")

    # Get full URL
    url = str(request.url)

    # Get form data
    form_data = await request.form()
    data = dict(form_data)

    # Verify signature (skip in development)
    if os.getenv("ENV", "production") != "development":
        if not verify_twilio_signature(url, data, signature):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid Twilio signature"
            )

    return data


@router.post("/twilio/voice")
async def twilio_voice_webhook(request: Request):
    """
    Handle incoming Twilio voice webhook.
    Returns TwiML to connect to LiveKit.
    """
    # Verify request
    data = await verify_twilio_request(request)

    from_number = data.get("From", "unknown")
    to_number = data.get("To", "unknown")
    call_sid = data.get("CallSid")

    print(f"📞 Incoming call: {from_number} -> {to_number} (SID: {call_sid})")

    # Get LiveKit configuration
    livekit_url = os.getenv("LIVEKIT_URL", "wss://your-livekit-server.livekit.cloud")
    livekit_token = os.getenv("LIVEKIT_TOKEN", "")

    # Generate TwiML response
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Connecting you to our AI sales representative. Please hold.</Say>
    <Connect>
        <Stream url="{livekit_url}/twilio" />
    </Connect>
</Response>"""

    return Response(
        content=twiml,
        media_type="application/xml"
    )


@router.post("/twilio/status/{call_id}")
async def twilio_status_webhook(
    call_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Handle Twilio call status updates.
    Includes AMD (Answering Machine Detection) handling.
    """
    # Verify request
    data = await verify_twilio_request(request)

    # Find the call
    result = await db.execute(
        select(Call).where(Call.id == call_id)
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    # Map Twilio status to our status
    twilio_status = data.get("CallStatus", "")
    status_map = {
        "queued": "queued",
        "initiated": "initiating",
        "ringing": "ringing",
        "in-progress": "in_progress",
        "completed": "completed",
        "busy": "failed",
        "failed": "failed",
        "no-answer": "no_answer",
        "canceled": "failed"
    }

    old_status = call.status
    call.status = status_map.get(twilio_status, call.status)

    # Handle AMD (Answering Machine Detection)
    amd_status = data.get("AnsweredBy")
    if amd_status:
        call.provider_metadata = call.provider_metadata or {}
        call.provider_metadata["answered_by"] = amd_status

        if amd_status == "machine_start":
            # Answering machine detected
            call.status = "voicemail"
            call.outcome = "voicemail"
            call.outcome_reason = "Answering machine detected"

            # Check if voicemail drop is enabled
            voicemail_url = os.getenv("VOICEMAIL_DROP_URL")
            if voicemail_url:
                # Play voicemail drop message
                await db.commit()
                return Response(
                    content=f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Play>{voicemail_url}</Play>
</Response>""",
                    media_type="application/xml"
                )

        elif amd_status == "human":
            # Human answered
            call.answered_at = datetime.utcnow()

    # Handle call events
    if twilio_status == "in-progress" and old_status != "in_progress":
        call.started_at = datetime.utcnow()
        call.answered_at = datetime.utcnow()

        # Broadcast call started event
        background_tasks.add_task(
            broadcast_call_started,
            call.organization_id,
            {
                "call_id": call_id,
                "lead_id": call.lead_id,
                "status": "in_progress",
                "started_at": call.started_at.isoformat() if call.started_at else None
            }
        )

    elif twilio_status == "completed":
        # Calculate duration
        duration = data.get("CallDuration", 0)
        call.duration = int(duration)
        call.ended_at = datetime.utcnow()

        # Get recording URL if available
        recording_url = data.get("RecordingUrl")
        if recording_url:
            call.recording_url = recording_url
            call.recording_duration = int(data.get("RecordingDuration", 0))

        # Determine outcome
        if call.qualification_complete:
            if call.qualification_score >= 70:
                call.outcome = "qualified"
            else:
                call.outcome = "not_qualified"
        elif call.duration < 30:
            call.outcome = "no_answer"

        # Broadcast call ended event
        background_tasks.add_task(
            broadcast_call_ended,
            call.organization_id,
            {
                "call_id": call_id,
                "lead_id": call.lead_id,
                "duration": call.duration,
                "outcome": call.outcome,
                "ended_at": call.ended_at.isoformat() if call.ended_at else None
            }
        )

        # Update campaign progress if applicable
        if call.campaign_id:
            await update_campaign_progress(call.campaign_id, db)

        # Track usage and costs
        try:
            usage_service = UsageService(db, call.organization_id)
            await usage_service.track_call_costs(
                call_id=call_id,
                duration_seconds=call.duration,
                has_recording=bool(call.recording_url),
                recording_duration_seconds=call.recording_duration
            )
        except Exception as e:
            print(f"❌ Failed to track usage for call {call_id}: {e}")

        # Trigger Call Evaluation (VoltAgent)
        background_tasks.add_task(
            run_call_evaluation,
            call_id,
            call.organization_id
        )

    await db.commit()

    return {"status": "success"}


@router.post("/twilio/recording/{call_id}")
async def twilio_recording_webhook(
    call_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """Handle Twilio recording webhook."""
    # Verify request
    data = await verify_twilio_request(request)

    result = await db.execute(
        select(Call).where(Call.id == call_id)
    )
    call = result.scalar_one_or_none()

    if call:
        call.recording_url = data.get("RecordingUrl")
        call.recording_duration = int(data.get("RecordingDuration", 0))
        call.recording_downloaded = False

        await db.commit()

        # Trigger background task to download recording
        background_tasks.add_task(
            download_recording,
            call_id,
            call.recording_url,
            call.organization_id
        )

    return {"status": "success"}


@router.post("/twilio/transfer/{call_id}")
async def twilio_transfer_webhook(
    call_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Handle call transfer to human agent.
    Returns TwiML to transfer the call.
    """
    # Verify request
    data = await verify_twilio_request(request)

    # Get transfer number from request or environment
    transfer_number = data.get("TransferNumber") or os.getenv("TRANSFER_PHONE_NUMBER")

    if not transfer_number:
        return Response(
            content="""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Unable to transfer at this time. Please try again later.</Say>
</Response>""",
            media_type="application/xml"
        )

    # Find the call
    result = await db.execute(
        select(Call).where(Call.id == call_id)
    )
    call = result.scalar_one_or_none()

    if call:
        call.outcome = "transferred"
        call.outcome_reason = f"Transferred to {transfer_number}"
        await db.commit()

    # Generate transfer TwiML
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Please hold while I transfer you to a representative.</Say>
    <Dial>
        <Number>{transfer_number}</Number>
    </Dial>
</Response>"""

    return Response(
        content=twiml,
        media_type="application/xml"
    )


@router.post("/twilio/conference/{call_id}")
async def twilio_conference_webhook(
    call_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Add manager to conference call.
    Returns TwiML to add to conference.
    """
    # Verify request
    data = await verify_twilio_request(request)

    # Get manager number
    manager_number = data.get("ManagerNumber") or os.getenv("MANAGER_PHONE_NUMBER")
    conference_name = f"conf_{call_id}"

    if manager_number:
        # Add manager to conference using Twilio API
        # This would require Twilio client initialization
        # For now, return conference TwiML
        pass

    # Generate conference TwiML
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Adding your manager to the call.</Say>
    <Dial>
        <Conference startConferenceOnEnter="true" endConferenceOnExit="false">
            {conference_name}
        </Conference>
    </Dial>
</Response>"""

    return Response(
        content=twiml,
        media_type="application/xml"
    )


@router.post("/twilio/recording-consent")
async def twilio_recording_consent_webhook(request: Request):
    """
    Handle recording consent.
    Plays a message explaining recording and asks for consent.
    """
    # Verify request
    data = await verify_twilio_request(request)

    # Get digits pressed (1 for consent, 2 for decline)
    digits = data.get("Digits", "")

    if digits == "1":
        # User consented
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Thank you for your consent. This call will be recorded for quality assurance.</Say>
    <Connect>
        <Stream url="wss://your-livekit-server.livekit.cloud/twilio" />
    </Connect>
</Response>"""
    else:
        # User declined - continue without recording
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Understood. This call will not be recorded.</Say>
    <Connect>
        <Stream url="wss://your-livekit-server.livekit.cloud/twilio" />
    </Connect>
</Response>"""

    return Response(
        content=twiml,
        media_type="application/xml"
    )


@router.post("/hubspot")
async def hubspot_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Handle HubSpot webhook events.
    Processes contact and deal changes in real-time.
    """
    from integrations.hubspot.webhooks import HubSpotWebhookHandler

    # Get signature for verification
    signature = request.headers.get("X-HubSpot-Signature")

    # Read raw body for verification
    body_bytes = await request.body()
    try:
        import json
        body = json.loads(body_bytes)
    except json.JSONDecodeError:
        return {"status": "error", "message": "Invalid JSON"}

    events = body if isinstance(body, list) else [body]

    # Process events in background
    handler = HubSpotWebhookHandler(db)

    # Process events with raw payload for verification
    # We pass the raw string because signature is calculated on it
    results = await handler.process_webhook_batch(events, signature, body_bytes.decode("utf-8"))

    return {
        "status": "success",
        "processed": len(results),
        "results": results
    }


@router.post("/hubspot/install")
async def hubspot_install_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Handle HubSpot app installation/authorization.
    This is called when a user installs the app from HubSpot marketplace.
    """
    data = await request.json()

    # Extract installation info
    portal_id = data.get("portalId")
    user_id = data.get("userId")
    auth_code = data.get("code")

    # Store installation pending OAuth completion
    # The actual OAuth flow will complete via /integrations/hubspot/callback

    return {
        "status": "success",
        "message": "Installation initiated. Please complete OAuth flow."
    }


@router.post("/pipedrive")
async def pipedrive_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Handle Pipedrive webhook events.
    Processes person, deal, and activity changes in real-time.
    """
    from integrations.pipedrive.webhooks import PipedriveWebhookHandler

    body = await request.json()

    # Get signature if provided (custom header)
    signature = request.headers.get("X-Pipedrive-Signature")

    # Process the webhook event
    handler = PipedriveWebhookHandler(db)
    result = await handler.process_webhook_event(body, signature)

    return {
        "status": "success",
        "processed": 1,
        "result": result
    }


@router.post("/salesforce")
async def salesforce_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Handle Salesforce Platform Event webhooks.
    Requires custom setup as Salesforce uses CometD/Pub/Sub API.
    """
    from integrations.salesforce.webhooks import SalesforceWebhookHandler

    body = await request.json()

    # Get signature if provided
    signature = request.headers.get("X-Salesforce-Signature")

    # Process the Platform Event
    handler = SalesforceWebhookHandler(db)
    result = await handler.process_platform_event(body, signature)

    return {
        "status": "success",
        "processed": 1,
        "result": result
    }


@router.get("/health")
async def webhook_health():
    """Webhook health check."""
    return {"status": "healthy", "service": "webhooks"}


# Background tasks
async def download_recording(call_id: str, recording_url: str, organization_id: str):
    """Download recording from Twilio to S3-compatible storage."""
    import httpx
    from urllib.parse import urlparse

    try:
        # Get recording with authentication
        account_sid = os.getenv("TWILIO_ACCOUNT_SID")
        auth_token = os.getenv("TWILIO_AUTH_TOKEN")

        async with httpx.AsyncClient() as client:
            response = await client.get(
                recording_url + ".mp3",  # Get MP3 format
                auth=(account_sid, auth_token)
            )
            response.raise_for_status()

        # Upload to S3-compatible storage
        s3_endpoint = os.getenv("S3_ENDPOINT")
        s3_bucket = os.getenv("S3_BUCKET", "call-recordings")

        if s3_endpoint:
            import boto3

            s3_client = boto3.client(
                "s3",
                endpoint_url=s3_endpoint,
                aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
                aws_secret_access_key=os.getenv("S3_SECRET_KEY")
            )

            key = f"{organization_id}/{call_id}/recording.mp3"
            s3_client.put_object(
                Bucket=s3_bucket,
                Key=key,
                Body=response.content,
                ContentType="audio/mpeg"
            )

            # Update call record
            await redis_client.hset(
                f"call:{organization_id}:{call_id}",
                mapping={
                    "recording_s3_key": key,
                    "recording_downloaded": "true",
                    "recording_downloaded_at": datetime.utcnow().isoformat()
                }
            )

            print(f"✅ Recording downloaded for call {call_id}")

    except Exception as e:
        print(f"❌ Failed to download recording for call {call_id}: {e}")


async def update_campaign_progress(campaign_id: str, db: AsyncSession):
    """Update campaign progress and broadcast to WebSocket."""
    from models.campaign import Campaign

    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id)
    )
    campaign = result.scalar_one_or_none()

    if campaign:
        # Update stats
        campaign.calls_completed += 1
        campaign.leads_processed += 1

        # Calculate progress
        progress = campaign.calculate_progress()

        await db.commit()

        # Broadcast progress
        await broadcast_campaign_progress(
            campaign.organization_id,
            campaign_id,
            {
                "total_leads": campaign.total_leads,
                "leads_processed": campaign.leads_processed,
                "calls_completed": campaign.calls_completed,
                "hot_leads_generated": campaign.hot_leads_generated,
                "progress_percentage": progress
            }
        )


async def broadcast_campaign_progress(organization_id: str, campaign_id: str, progress: dict):
    """Broadcast campaign progress update."""
    await redis_client.publish(
        f"campaign:{campaign_id}:progress",
        str(progress)
    )


async def run_call_evaluation(call_id: str, organization_id: str):
    """
    Background task to evaluate a call using VoltAgent EvaluationService.
    """
    from database import async_session_factory
    
    print(f"🔍 Starting evaluation for call {call_id}...")
    
    async with async_session_factory() as db:
        try:
            # 1. Get Transcript
            transcript_service = TranscriptService(db, organization_id)
            summary = await transcript_service.generate_summary(call_id)
            
            # 2. Evaluate
            evaluation_service = EvaluationService(db)
            evaluation = await evaluation_service.evaluate_call(call_id, summary, organization_id)
            
            if evaluation:
                print(f"✅ Call {call_id} evaluated. Score: {evaluation.overall_score}")
                
        except Exception as e:
            print(f"❌ Evaluation failed for call {call_id}: {e}")
