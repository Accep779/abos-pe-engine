#!/usr/bin/env python3
"""
Twilio Service with AMD (Answering Machine Detection)

Handles outbound calls with:
- Answering Machine Detection
- Voicemail drop capability
- Call status webhooks
- Recording management
"""
import os
import logging
from typing import Dict, Any, Optional
from urllib.parse import urlencode
from twilio.twiml.voice_response import VoiceResponse, Dial, Conference

from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

from services.call_queue_service import CallQueueService, CallOutcome, RetryReason
from core.metrics import track_call_outcome, calls_total, call_duration_seconds

logger = logging.getLogger(__name__)

# Twilio credentials
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER", "")

# Callback URL base (your API domain)
CALLBACK_BASE_URL = os.getenv("CALLBACK_BASE_URL", "https://your-api-domain.com")


class TwilioService:
    """Service for interacting with Twilio API."""

    def __init__(self):
        self.client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN) if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN else None
        self.from_number = TWILIO_PHONE_NUMBER

    async def make_call(
        self,
        to_number: str,
        call_id: str,
        organization_id: str,
        campaign_id: Optional[str] = None,
        enable_amd: bool = True,
        recording_enabled: bool = True,
        voicemail_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Initiate an outbound call via Twilio.

        Args:
            to_number: Phone number to call
            call_id: Internal call ID for tracking
            organization_id: Organization ID
            campaign_id: Campaign ID
            enable_amd: Enable Answering Machine Detection
            recording_enabled: Enable call recording
            voicemail_url: URL to voicemail message (for AMD machine detection)

        Returns:
            {"success": bool, "twilio_call_sid": str or None, "error": str or None}
        """
        if not self.client:
            logger.error("Twilio client not configured")
            return {"success": False, "twilio_call_sid": None, "error": "Twilio not configured"}

        # Build callback URL with call ID
        status_callback = f"{CALLBACK_BASE_URL}/webhooks/twilio/status?call_id={call_id}"
        if campaign_id:
            status_callback += f"&campaign_id={campaign_id}"

        # Build AMD callback URL
        amd_callback = f"{CALLBACK_BASE_URL}/webhooks/twilio/amd?call_id={call_id}"

        try:
            # Build call parameters
            call_params = {
                "to": to_number,
                "from": self.from_number,
                "url": f"{CALLBACK_BASE_URL}/api/calls/{call_id}/twiml",  # TwiML for call handling
                "status_callback": status_callback,
                "status_callback_event": ["initiated", "ringing", "answered", "completed"],
                "status_callback_method": "POST",
                "machine_detection": "Enable" if enable_amd else None,
                "machine_detection_timeout": 30 if enable_amd else None,
                "async_amd": "true" if enable_amd else None,  # Async AMD for faster call setup
                "machine_detection_speech_threshold": 3500 if enable_amd else None,
                "machine_detection_speech_end_threshold": 2500 if enable_amd else None,
                "machine_detection_silence_timeout": 5000 if enable_amd else None,
            }

            # Remove None values
            call_params = {k: v for k, v in call_params.items() if v is not None}

            # Make the call
            call = self.client.calls.create(**call_params)

            logger.info(
                f"Twilio call initiated",
                extra={
                    "call_id": call_id,
                    "twilio_call_sid": call.sid,
                    "to_number": to_number,
                    "organization_id": organization_id,
                    "amd_enabled": enable_amd,
                }
            )

            # Track in metrics
            calls_total.labels(
                status="initiated",
                tenant_id=organization_id,
                campaign_id=campaign_id or "none",
            ).inc()

            return {
                "success": True,
                "twilio_call_sid": call.sid,
                "error": None,
            }

        except TwilioRestException as e:
            logger.error(
                f"Twilio API error",
                extra={
                    "call_id": call_id,
                    "error_code": e.code,
                    "error_message": e.msg,
                }
            )
            return {"success": False, "twilio_call_sid": None, "error": f"Twilio error: {e.msg}"}

        except Exception as e:
            logger.error(f"Failed to initiate Twilio call: {e}")
            return {"success": False, "twilio_call_sid": None, "error": str(e)}

    async def handle_amd_callback(
        self,
        call_id: str,
        call_sid: str,
        amd_status: str,
        organization_id: str,
        queue_service: CallQueueService,
        voicemail_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Handle AMD (Answering Machine Detection) callback from Twilio.

        Args:
            call_id: Internal call ID
            call_sid: Twilio call SID
            amd_status: AMD result ("human", "machine", "unknown")
            organization_id: Organization ID
            queue_service: CallQueueService instance
            voicemail_url: URL to voicemail message

        Returns:
            Action to take (hangup, leave_voicemail, connect)
        """
        logger.info(
            f"AMD result received",
            extra={
                "call_id": call_id,
                "twilio_call_sid": call_sid,
                "amd_status": amd_status,
            }
        )

        # Update call with AMD result
        # This would update the database via queue_service

        if amd_status == "human":
            # Connect to AI agent
            return {
                "action": "connect",
                "message": "Connecting to AI agent",
            }

        elif amd_status == "machine":
            if voicemail_url:
                # Leave voicemail
                success = await queue_service.leave_voicemail(call_id, voicemail_url, beep_detected=True)

                if success:
                    await queue_service.process_call_result(
                        call_id=call_id,
                        outcome=CallOutcome.VOICEMAIL_LEFT,
                        amd_status="machine",
                    )
                    return {
                        "action": "leave_voicemail",
                        "voicemail_url": voicemail_url,
                    }
                else:
                    # Retry later
                    await queue_service.process_call_result(
                        call_id=call_id,
                        outcome=CallOutcome.NO_ANSWER,
                        amd_status="machine",
                    )
                    return {
                        "action": "hangup",
                        "message": "Will retry later",
                    }
            else:
                # No voicemail URL, schedule retry
                await queue_service.process_call_result(
                    call_id=call_id,
                    outcome=CallOutcome.NO_ANSWER,
                    amd_status="machine",
                )
                return {
                    "action": "hangup",
                    "message": "Machine detected, will retry",
                }

        else:  # unknown
            # Treat as human but with lower confidence
            return {
                "action": "connect",
                "message": "AMD uncertain, connecting to agent",
            }

    async def handle_status_callback(
        self,
        call_id: str,
        call_sid: str,
        status: str,
        organization_id: str,
        queue_service: CallQueueService,
        duration: int = 0,
        recording_url: Optional[str] = None,
    ) -> None:
        """
        Handle call status callback from Twilio.

        Args:
            call_id: Internal call ID
            call_sid: Twilio call SID
            status: Call status (completed, failed, busy, no-answer, etc.)
            organization_id: Organization ID
            queue_service: CallQueueService instance
            duration: Call duration in seconds
            recording_url: URL to call recording
        """
        logger.info(
            f"Call status update",
            extra={
                "call_id": call_id,
                "twilio_call_sid": call_sid,
                "status": status,
                "duration": duration,
            }
        )

        # Map Twilio status to our outcome
        outcome_map = {
            "completed": CallOutcome.SUCCESS,
            "failed": CallOutcome.FAILED,
            "busy": CallOutcome.BUSY,
            "no-answer": CallOutcome.NO_ANSWER,
            "canceled": CallOutcome.FAILED,
        }

        outcome = outcome_map.get(status, CallOutcome.FAILED)

        # Track metrics
        track_call_outcome(
            outcome=outcome,
            tenant_id=organization_id,
            duration=duration if status == "completed" else None,
        )

        # Process result (may trigger retry)
        await queue_service.process_call_result(
            call_id=call_id,
            outcome=outcome,
            duration=duration,
        )

    async def get_call_details(self, call_sid: str) -> Optional[Dict[str, Any]]:
        """Get call details from Twilio."""
        if not self.client:
            return None

        try:
            call = self.client.calls(call_sid).fetch()
            return {
                "sid": call.sid,
                "status": call.status,
                "duration": call.duration,
                "price": call.price,
                "price_unit": call.price_unit,
                "from": call.from_,
                "to": call.to,
                "start_time": call.start_time,
                "end_time": call.end_time,
            }
        except TwilioRestException as e:
            logger.error(f"Failed to fetch call details: {e}")
            return None

    async def cancel_call(self, call_sid: str) -> bool:
        """Cancel an in-progress or queued Twilio call."""
        if not self.client:
            return False

        try:
            self.client.calls(call_sid).update(status="canceled")
            logger.info(f"Cancelled Twilio call: {call_sid}")
            return True
        except TwilioRestException as e:
            logger.error(f"Failed to cancel call: {e}")
            return False

    def generate_twiml(
        self,
        call_id: str,
        livekit_room_url: str,
        enable_recording: bool = True,
    ) -> str:
        """
        Generate TwiML for connecting call to LiveKit room.

        Args:
            call_id: Internal call ID
            livekit_room_url: WebSocket URL for LiveKit room
            enable_recording: Whether to enable recording

        Returns:
            TwiML XML string
        """
        # Basic TwiML that streams to LiveKit
        # In production, this would use Twilio's Media Streams or SIP
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Connecting you to our sales team.</Say>
    <Connect>
        <Stream url="{livekit_room_url}" statusCallback="{CALLBACK_BASE_URL}/webhooks/twilio/stream-status?call_id={call_id}">
            <Parameter name="call_id" value="{call_id}" />
        </Stream>
    </Connect>
</Response>"""
        return twiml

    def generate_voicemail_twiml(self, voicemail_url: str) -> str:
        """
        Generate TwiML for leaving a voicemail.

        Args:
            voicemail_url: URL to pre-recorded voicemail audio

        Returns:
            TwiML XML string
        """
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Pause length="2" />
    <Play>{voicemail_url}</Play>
    <Hangup />
</Response>"""
        return twiml

    async def download_recording(
        self,
        recording_sid: str,
        destination_path: str,
    ) -> bool:
        """
        Download a call recording from Twilio.

        Args:
            recording_sid: Twilio recording SID
            destination_path: Local path to save recording

        Returns:
            True if download successful
        """
        if not self.client:
            return False

        try:
            recording = self.client.recordings(recording_sid).fetch()

            # Download recording
            # In production, this would stream to S3/R2
            # For now, just log
            logger.info(
                f"Recording available",
                extra={
                    "recording_sid": recording_sid,
                    "duration": recording.duration,
                    "uri": recording.uri,
                }
            )

            return True

        except TwilioRestException as e:
            logger.error(f"Failed to download recording: {e}")
            return False


    async def transfer_call(
        self,
        call_sid: str,
        target_number: str,
        call_id: str,
    ) -> bool:
        """
        Transfer an in-progress call to another number (Cold Transfer).
        
        Args:
            call_sid: Twilio call SID to transfer
            target_number: Phone number to transfer to
            call_id: Internal call ID
            
        Returns:
            True if transfer initiated successfully
        """
        if not self.client:
            return False
            
        try:
            # Update the call to redirect to our transfer TwiML
            # We pass the target number as a query param to the TwiML endpoint
            transfer_url = f"{CALLBACK_BASE_URL}/api/calls/{call_id}/transfer-twiml?target={target_number}"
            
            self.client.calls(call_sid).update(
                url=transfer_url,
                method="POST"
            )
            
            logger.info(
                f"Initiated call transfer",
                extra={
                    "call_id": call_id,
                    "call_sid": call_sid,
                    "target_number": target_number
                }
            )
            return True
            
        except TwilioRestException as e:
            logger.error(f"Failed to transfer call: {e}")
            return False

    def generate_transfer_twiml(self, target_number: str) -> str:
        """
        Generate TwiML for transferring a call.
        
        Args:
            target_number: Phone number to transfer to
            
        Returns:
            TwiML XML string
        """
        response = VoiceResponse()
        response.say("Transferring your call. Please hold.")
        response.dial(target_number)
        return str(response)

    def generate_conference_twiml(
        self, 
        conference_name: str, 
        wait_url: Optional[str] = None,
        start_on_enter: bool = True,
        end_on_exit: bool = False
    ) -> str:
        """
        Generate TwiML for joining a conference.
        
        Args:
            conference_name: Name of the conference room
            wait_url: URL to play while waiting
            start_on_enter: Whether to start conference when this participant joins
            end_on_exit: Whether to end conference when this participant leaves
            
        Returns:
            TwiML XML string
        """
        response = VoiceResponse()
        dial = Dial()
        dial.conference(
            conference_name,
            start_conference_on_enter=start_on_enter,
            end_conference_on_exit=end_on_exit,
            wait_url=wait_url or "",
            status_callback_event="start end join leave mute hold",
            status_callback=f"{CALLBACK_BASE_URL}/webhooks/twilio/conference-status"
        )
        response.append(dial)
        return str(response)

    async def add_participant_to_conference(
        self,
        conference_name: str,
        to_number: str,
        from_number: Optional[str] = None
    ) -> bool:
        """
        Dial a participant into a conference.
        
        Args:
            conference_name: Name of the conference
            to_number: Phone number to dial
            from_number: Caller ID (defaults to service number)
            
        Returns:
            True if participant added successfully
        """
        if not self.client:
            return False
            
        try:
            # We create a call that immediately joins the conference upon answer
            # This requires a TwiML URL that returns the conference XML
            conference_url = f"{CALLBACK_BASE_URL}/api/conferences/{conference_name}/twiml"
            
            self.client.calls.create(
                to=to_number,
                from_=from_number or self.from_number,
                url=conference_url,
                method="POST"
            )
            
            logger.info(
                f"Added participant to conference",
                extra={
                    "conference_name": conference_name,
                    "to_number": to_number
                }
            )
            return True
            
        except TwilioRestException as e:
            logger.error(f"Failed to add participant to conference: {e}")
            return False

# Singleton instance
twilio_service: Optional[TwilioService] = None


def get_twilio_service() -> TwilioService:
    """Get or create the Twilio service singleton."""
    global twilio_service
    if twilio_service is None:
        twilio_service = TwilioService()
    return twilio_service
