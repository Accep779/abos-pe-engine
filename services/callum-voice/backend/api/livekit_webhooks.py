"""
LiveKit Webhook Handler for Call Status Events
Phase 1.2: Call Status Webhooks

Handles webhook events from LiveKit for:
- room_started: Call room created
- participant_joined: Seller connected
- participant_left: Call ended (check if skill completed)
- room_finished: Room destroyed

Maps events to Temporal workflow signals for deal progression.
"""

import json
import hmac
import hashlib
from datetime import datetime
from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Dict, Any

from models.call_session import CallSession, CallStatus
from core.logging import get_logger
from core.config import settings

router = APIRouter()
logger = get_logger(__name__)

# ============================================================================
# Webhook Payload Models
# ============================================================================

class LiveKitWebhookEvent(BaseModel):
    """LiveKit webhook event structure."""
    event: str
    room: Optional[Dict[str, Any]] = None
    participant: Optional[Dict[str, Any]] = None
    timestamp: Optional[int] = None


class RoomPayload(BaseModel):
    """Room event payload."""
    name: str
    sid: Optional[str] = None
    metadata: Optional[str] = None
    creation_time: Optional[int] = None
    empty_timeout: Optional[int] = None


class ParticipantPayload(BaseModel):
    """Participant event payload."""
    identity: str
    sid: Optional[str] = None
    name: Optional[str] = None
    metadata: Optional[str] = None
    state: Optional[str] = None


# ============================================================================
# Signature Verification
# ============================================================================

def verify_webhook_signature(body: bytes, auth_header: str) -> bool:
    """
    Verify LiveKit webhook signature using HMAC-SHA256.

    LiveKit signs the webhook body with the API secret.
    """
    if not auth_header:
        return False

    # Extract the signature from the header
    # Format: "v1,signature_hex"
    try:
        # LiveKit uses: v1,{hex_signature}
        parts = auth_header.split(",")
        if len(parts) != 2 or parts[0] != "v1":
            return False

        expected_signature = parts[1]

        # Compute HMAC-SHA256 of the body
        api_secret = settings.LIVEKIT_API_SECRET
        computed = hmac.new(
            api_secret.encode(),
            body,
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(expected_signature, computed)

    except Exception as e:
        logger.error(f"Error verifying webhook signature: {e}")
        return False


# ============================================================================
# Event Handlers
# ============================================================================

async def handle_room_started(event: LiveKitWebhookEvent):
    """
    Handle room_started event.

    Creates or updates the CallSession record with INITIATED status.
    """
    room = event.room
    if not room:
        logger.warning("room_started event missing room data")
        return

    room_name = room.get("name")
    metadata = json.loads(room.get("metadata", "{}"))
    deal_id = metadata.get("deal_id")

    logger.info(f"Room started: {room_name} for deal {deal_id}")

    # The CallSession should already exist (created by initiateOutboundCall)
    # Just update the room_sid if present
    # TODO: Update database
    # await db.update_call_session(
    #     {"room_name": room_name},
    #     {"room_sid": room.get("sid"), "status": CallStatus.INITIATED.value}
    # )


async def handle_participant_joined(event: LiveKitWebhookEvent):
    """
    Handle participant_joined event.

    Updates CallSession to CONNECTED status.
    """
    room = event.room
    participant = event.participant

    if not room or not participant:
        logger.warning("participant_joined event missing data")
        return

    room_name = room.get("name")
    identity = participant.get("identity")
    sid = participant.get("sid")

    logger.info(f"Participant joined: {identity} in room {room_name}")

    # Check if this is the seller (not the AI agent)
    # AI agent identity is typically "ai-agent"
    if identity and not identity.startswith("ai-agent"):
        # TODO: Update database
        # await db.update_call_session(
        #     {"room_name": room_name},
        #     {
        #         "status": CallStatus.CONNECTED.value,
        #         "participant_identity": identity,
        #         "participant_sid": sid,
        #         "connected_at": datetime.utcnow()
        #     }
        # )


async def handle_participant_left(event: LiveKitWebhookEvent):
    """
    Handle participant_left event.

    CRITICAL: If skill not completed, this indicates call failure.
    Must signal call_failed to Temporal workflow.
    """
    room = event.room
    participant = event.participant

    if not room or not participant:
        logger.warning("participant_left event missing data")
        return

    room_name = room.get("name")
    identity = participant.get("identity")
    metadata = json.loads(room.get("metadata", "{}"))
    deal_id = metadata.get("deal_id")

    logger.info(f"Participant left: {identity} from room {room_name}")

    # Check if this is the seller (not the AI agent)
    if identity and not identity.startswith("ai-agent"):
        # TODO: Check if skill completed
        # call_session = await db.get_call_session({"room_name": room_name})
        # if call_session and call_session.skill_completed != "true":
        #     # Skill did not complete - signal failure to Temporal
        #     await signal_call_failed(deal_id, room_name, "participant_left_early")

        # Update status
        # await db.update_call_session(
        #     {"room_name": room_name},
        #     {"status": CallStatus.DISCONNECTED.value, "ended_at": datetime.utcnow()}
        # )
        pass


async def handle_room_finished(event: LiveKitWebhookEvent):
    """
    Handle room_finished event.

    Final cleanup and allow Cephly callback to proceed.
    """
    room = event.room

    if not room:
        logger.warning("room_finished event missing room data")
        return

    room_name = room.get("name")
    metadata = json.loads(room.get("metadata", "{}"))
    deal_id = metadata.get("deal_id")

    logger.info(f"Room finished: {room_name} for deal {deal_id}")

    # TODO: Update final status
    # call_session = await db.get_call_session({"room_name": room_name})
    # if call_session:
    #     if call_session.status == CallStatus.CONNECTED.value:
    #         # Call was connected - mark as completed
    #         await db.update_call_session(
    #             {"room_name": room_name},
    #             {"status": CallStatus.COMPLETED.value, "ended_at": datetime.utcnow()}
    #         )
    #     elif call_session.status == CallStatus.RINGING.value:
    #         # Never connected - no answer
    #         await db.update_call_session(
    #             {"room_name": room_name},
    #             {"status": CallStatus.NO_ANSWER.value, "ended_at": datetime.utcnow()}
    #         )


# ============================================================================
# Temporal Signaling
# ============================================================================

async def signal_call_failed(deal_id: str, room_name: str, reason: str):
    """
    Signal the Temporal workflow that the call failed.

    This triggers the call_failed signal in the AcquisitionWorkflow,
    allowing the workflow to handle the failure gracefully.
    """
    import httpx

    cephly_url = settings.CEPHLY_URL
    signal_url = f"{cephly_url}/api/deals/temporal/signal"

    payload = {
        "workflow_id": f"Acquire-{deal_id}",
        "signal_name": "call_failed",
        "signal_input": {
            "deal_id": deal_id,
            "room_name": room_name,
            "reason": reason,
            "timestamp": datetime.utcnow().isoformat()
        }
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(signal_url, json=payload, timeout=10.0)
            response.raise_for_status()
            logger.info(f"Signaled call_failed for deal {deal_id}: {reason}")
    except Exception as e:
        logger.error(f"Failed to signal call_failed for deal {deal_id}: {e}")
        # Don't raise - we don't want to crash the webhook handler


# ============================================================================
# Webhook Endpoint
# ============================================================================

@router.post("/livekit")
async def handle_livekit_webhook(
    request: Request,
    background_tasks: BackgroundTasks
):
    """
    Handle LiveKit webhook events.

    LiveKit sends webhooks for room and participant events.
    We use these to track call status and signal the Temporal workflow.
    """
    # Get raw body for signature verification
    body = await request.body()
    auth_header = request.headers.get("Authorization", "")

    # Verify signature
    if not verify_webhook_signature(body, auth_header):
        logger.warning("Invalid webhook signature")
        raise HTTPException(status_code=401, detail="Invalid signature")

    # Parse event
    try:
        event_data = json.loads(body)
        event = LiveKitWebhookEvent(**event_data)
    except Exception as e:
        logger.error(f"Failed to parse webhook event: {e}")
        raise HTTPException(status_code=400, detail="Invalid event data")

    event_type = event.event
    logger.info(f"Received LiveKit webhook: {event_type}")

    # Route to appropriate handler
    handlers = {
        "room_started": handle_room_started,
        "participant_joined": handle_participant_joined,
        "participant_left": handle_participant_left,
        "room_finished": handle_room_finished,
    }

    handler = handlers.get(event_type)
    if handler:
        # Run in background to respond quickly to LiveKit
        background_tasks.add_task(handler, event)
    else:
        logger.warning(f"Unhandled event type: {event_type}")

    # Always respond with 200 to acknowledge receipt
    return {"status": "received", "event": event_type}


# ============================================================================
# Health Check
# ============================================================================

@router.get("/livekit/health")
async def webhook_health():
    """Health check for webhook endpoint."""
    return {
        "status": "healthy",
        "webhook_url": "/webhooks/livekit",
        "events_handled": [
            "room_started",
            "participant_joined",
            "participant_left",
            "room_finished"
        ]
    }


# ============================================================================
# Export
# ============================================================================

__all__ = [
    "router",
    "verify_webhook_signature",
    "handle_room_started",
    "handle_participant_joined",
    "handle_participant_left",
    "handle_room_finished",
    "signal_call_failed"
]