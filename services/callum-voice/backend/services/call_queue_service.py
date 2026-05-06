#!/usr/bin/env python3
"""
Call Queue Service with Retry Logic

Manages outbound call retries with:
- Exponential backoff (1min, 5min, 15min delays)
- Answering Machine Detection (AMD)
- Voicemail drop capability
- Rate limiting integration
- Scheduled retry queue

Uses Redis for queue management and scheduling.
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from enum import Enum

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from models.call import Call
from models.lead import Lead
from models.campaign import Campaign
from services.rate_limiter import RateLimiter, RateLimitExceeded
from websocket_server import broadcast_call_started, broadcast_call_ended

logger = logging.getLogger(__name__)


class RetryReason(str, Enum):
    """Reasons for call retry."""
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    VOICEMAIL = "voicemail"
    ERROR = "error"
    AMD_MACHINE = "amd_machine"
    AMD_UNKNOWN = "amd_unknown"


class CallOutcome(str, Enum):
    """Possible call outcomes."""
    SUCCESS = "success"
    VOICEMAIL_LEFT = "voicemail_left"
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    FAILED = "failed"
    RATE_LIMITED = "rate_limited"


class CallQueueService:
    """Service for managing outbound call queue with retries."""

    # Retry delays in minutes (exponential backoff: 1, 5, 15)
    RETRY_DELAYS = [1, 5, 15]
    MAX_RETRIES = 3

    # AMD configuration
    AMD_CONFIG = {
        "MachineDetection": "Enable",  # Enable AMD
        "MachineDetectionTimeout": 30,  # Wait up to 30 seconds
        "MachineDetectionSpeechThreshold": 3500,  # 3.5 seconds of speech
        "MachineDetectionSpeechEndThreshold": 2500,  # 2.5 seconds silence after speech
        "MachineDetectionSilenceTimeout": 5000,  # 5 seconds of initial silence
    }

    def __init__(self, db: AsyncSession, redis_client: redis.Redis):
        self.db = db
        self.redis = redis_client
        self.rate_limiter = RateLimiter(redis_client)
        self._running = False
        self._worker_task: Optional[asyncio.Task] = None

    async def start(self):
        """Start the call queue worker."""
        if self._running:
            return

        self._running = True
        self._worker_task = asyncio.create_task(self._queue_worker())
        logger.info("Call queue service started")

    async def stop(self):
        """Stop the call queue worker."""
        self._running = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        logger.info("Call queue service stopped")

    async def queue_call(
        self,
        lead_id: str,
        campaign_id: Optional[str],
        from_number: str,
        to_number: str,
        organization_id: str,
        attempt_number: int = 1,
        previous_call_id: Optional[str] = None,
        is_retry: bool = False,
        retry_reason: Optional[str] = None,
        delay_minutes: int = 0,
        metadata: Optional[Dict] = None
    ) -> Call:
        """
        Add a call to the queue.

        Args:
            lead_id: Lead to call
            campaign_id: Campaign this call belongs to
            from_number: From phone number
            to_number: To phone number
            organization_id: Organization ID
            attempt_number: Which attempt this is (1-3)
            previous_call_id: Previous call attempt ID (for retries)
            is_retry: Whether this is a retry call
            retry_reason: Why we're retrying
            delay_minutes: Delay before placing call
            metadata: Additional call metadata

        Returns:
            Call record
        """
        # Create call record
        call = Call(
            organization_id=organization_id,
            lead_id=lead_id,
            campaign_id=campaign_id,
            from_number=from_number,
            to_number=to_number,
            status="queued",
            direction="outbound",
            attempt_number=attempt_number,
            max_attempts=self.MAX_RETRIES,
            previous_call_id=previous_call_id,
            is_retry=is_retry,
            retry_reason=retry_reason,
            provider_metadata=metadata or {},
        )

        if delay_minutes > 0:
            call.next_scheduled_attempt = datetime.utcnow() + timedelta(minutes=delay_minutes)
            call.status = "scheduled"

        self.db.add(call)
        await self.db.flush()

        # Add to Redis queue
        queue_item = {
            "call_id": call.id,
            "lead_id": lead_id,
            "campaign_id": campaign_id,
            "to_number": to_number,
            "from_number": from_number,
            "organization_id": organization_id,
            "attempt_number": attempt_number,
            "scheduled_for": call.next_scheduled_attempt.isoformat() if call.next_scheduled_attempt else None,
            "queued_at": datetime.utcnow().isoformat(),
        }

        if delay_minutes > 0:
            # Schedule for later
            score = int((datetime.utcnow() + timedelta(minutes=delay_minutes)).timestamp())
            await self.redis.zadd("call_queue:scheduled", {json.dumps(queue_item): score})
            logger.info(f"Call scheduled for retry in {delay_minutes} minutes: {call.id}")
        else:
            # Add to immediate queue
            await self.redis.lpush("call_queue:immediate", json.dumps(queue_item))
            logger.info(f"Call queued immediately: {call.id}")

        return call

    async def process_call_result(
        self,
        call_id: str,
        outcome: str,
        amd_status: Optional[str] = None,
        amd_confidence: Optional[int] = None,
        voicemail_detected: bool = False,
        duration: int = 0,
        error_message: Optional[str] = None
    ) -> Optional[Call]:
        """
        Process the result of a call and determine if retry is needed.

        Args:
            call_id: The call ID
            outcome: Call outcome (success, no_answer, busy, etc.)
            amd_status: AMD result (human, machine, unknown)
            amd_confidence: AMD confidence (0-100)
            voicemail_detected: Whether voicemail was detected
            duration: Call duration in seconds
            error_message: Error message if call failed

        Returns:
            Retry call if scheduled, None otherwise
        """
        # Get the call record
        result = await self.db.execute(select(Call).where(Call.id == call_id))
        call = result.scalar_one_or_none()

        if not call:
            logger.error(f"Call not found: {call_id}")
            return None

        # Update call with results
        call.status = "completed" if outcome == CallOutcome.SUCCESS else "failed"
        call.outcome = outcome
        call.duration = duration
        call.ended_at = datetime.utcnow()

        if amd_status:
            call.amd_status = amd_status
            call.amd_confidence = amd_confidence
            call.voicemail_detected = voicemail_detected

        if error_message:
            call.outcome_reason = error_message

        await self.db.flush()

        # Determine if retry is needed
        should_retry = self._should_retry(outcome, amd_status, call.attempt_number)

        if should_retry and call.attempt_number < call.max_attempts:
            # Calculate next attempt delay
            delay_index = min(call.attempt_number - 1, len(self.RETRY_DELAYS) - 1)
            delay_minutes = self.RETRY_DELAYS[delay_index]

            retry_reason = self._get_retry_reason(outcome, amd_status)

            # Schedule retry
            retry_call = await self.queue_call(
                lead_id=call.lead_id,
                campaign_id=call.campaign_id,
                from_number=call.from_number,
                to_number=call.to_number,
                organization_id=call.organization_id,
                attempt_number=call.attempt_number + 1,
                previous_call_id=call.id,
                is_retry=True,
                retry_reason=retry_reason,
                delay_minutes=delay_minutes,
                metadata={"previous_error": error_message} if error_message else {}
            )

            logger.info(
                f"Scheduled retry call",
                extra={
                    "original_call_id": call_id,
                    "retry_call_id": retry_call.id,
                    "attempt_number": retry_call.attempt_number,
                    "delay_minutes": delay_minutes,
                    "reason": retry_reason,
                }
            )

            return retry_call
        else:
            # No retry needed or max attempts reached
            if call.attempt_number >= call.max_attempts:
                logger.info(
                    f"Max retry attempts reached for call",
                    extra={"call_id": call_id, "attempts": call.attempt_number}
                )

            # Broadcast call ended
            await broadcast_call_ended(
                call.organization_id,
                {
                    "call_id": call.id,
                    "lead_id": call.lead_id,
                    "status": call.status,
                    "outcome": call.outcome,
                    "duration": call.duration,
                    "attempt_number": call.attempt_number,
                }
            )

            return None

    def _should_retry(
        self,
        outcome: str,
        amd_status: Optional[str],
        attempt_number: int
    ) -> bool:
        """Determine if a call should be retried based on outcome."""
        if attempt_number >= self.MAX_RETRIES:
            return False

        # Retry on no answer
        if outcome == CallOutcome.NO_ANSWER:
            return True

        # Retry on busy
        if outcome == CallOutcome.BUSY:
            return True

        # Retry if AMD detected machine (might catch human on retry)
        if amd_status == "machine":
            return True

        # Retry on failure
        if outcome == CallOutcome.FAILED:
            return True

        # Don't retry on success
        if outcome == CallOutcome.SUCCESS:
            return False

        # Don't retry if voicemail was left
        if outcome == CallOutcome.VOICEMAIL_LEFT:
            return False

        return False

    def _get_retry_reason(self, outcome: str, amd_status: Optional[str]) -> str:
        """Get the retry reason based on outcome."""
        if outcome == CallOutcome.NO_ANSWER:
            return RetryReason.NO_ANSWER
        elif outcome == CallOutcome.BUSY:
            return RetryReason.BUSY
        elif amd_status == "machine":
            return RetryReason.AMD_MACHINE
        elif outcome == CallOutcome.FAILED:
            return RetryReason.ERROR
        else:
            return RetryReason.ERROR

    async def get_queue_status(self, organization_id: Optional[str] = None) -> Dict[str, Any]:
        """Get the current status of the call queue."""
        # Get immediate queue length
        immediate_count = await self.redis.llen("call_queue:immediate")

        # Get scheduled queue length
        scheduled_count = await self.redis.zcard("call_queue:scheduled")

        # Get in-progress calls
        result = await self.db.execute(
            select(Call).where(
                and_(
                    Call.status.in_(["in_progress", "ringing", "queued", "scheduled"]),
                    Call.organization_id == organization_id if organization_id else True
                )
            )
        )
        active_calls = result.scalars().all()

        # Count by status
        status_counts = {}
        for call in active_calls:
            status_counts[call.status] = status_counts.get(call.status, 0) + 1

        # Get upcoming scheduled calls
        now = datetime.utcnow().timestamp()
        upcoming = await self.redis.zrangebyscore(
            "call_queue:scheduled",
            now,
            now + 3600,  # Next hour
            withscores=True
        )

        return {
            "queue_depth": {
                "immediate": immediate_count,
                "scheduled": scheduled_count,
                "total": immediate_count + scheduled_count,
            },
            "active_calls": {
                "total": len(active_calls),
                "by_status": status_counts,
            },
            "upcoming_scheduled": len(upcoming),
            "retry_stats": {
                "max_retries": self.MAX_RETRIES,
                "retry_delays_minutes": self.RETRY_DELAYS,
            }
        }

    async def cancel_pending_calls(
        self,
        lead_id: Optional[str] = None,
        campaign_id: Optional[str] = None,
        organization_id: Optional[str] = None
    ) -> int:
        """Cancel pending calls matching criteria."""
        # Build query
        query = select(Call).where(Call.status.in_(["queued", "scheduled"]))

        if lead_id:
            query = query.where(Call.lead_id == lead_id)
        if campaign_id:
            query = query.where(Call.campaign_id == campaign_id)
        if organization_id:
            query = query.where(Call.organization_id == organization_id)

        result = await self.db.execute(query)
        calls = result.scalars().all()

        cancelled_count = 0

        for call in calls:
            call.status = "cancelled"
            call.outcome_reason = "Manually cancelled"
            cancelled_count += 1

            # Remove from Redis queue
            # This is a simplified approach - in production you'd want more precise removal
            await self._remove_from_queue(call.id)

        await self.db.flush()

        logger.info(f"Cancelled {cancelled_count} pending calls")
        return cancelled_count

    async def _remove_from_queue(self, call_id: str):
        """Remove a call from the Redis queue."""
        # For immediate queue, we'd need to scan and remove
        # For scheduled queue, scan and remove
        # Simplified: just log for now
        logger.debug(f"Removing call {call_id} from queue")

    async def _queue_worker(self):
        """Background worker that processes the call queue."""
        while self._running:
            try:
                # Process immediate queue
                await self._process_immediate_queue()

                # Process scheduled queue
                await self._process_scheduled_queue()

                # Sleep briefly to avoid tight loop
                await asyncio.sleep(1)

            except Exception as e:
                logger.error(f"Error in queue worker: {e}")
                await asyncio.sleep(5)  # Longer sleep on error

    async def _process_immediate_queue(self):
        """Process calls from the immediate queue."""
        # Get next call from queue
        item = await self.redis.brpop("call_queue:immediate", timeout=1)

        if not item:
            return

        # item is (queue_name, data)
        queue_data = json.loads(item[1])

        call_id = queue_data["call_id"]
        to_number = queue_data["to_number"]
        organization_id = queue_data["organization_id"]

        # Check rate limits
        rate_limit_result = await self.rate_limiter.check_rate_limit(
            to_number,
            organization_id
        )

        if not rate_limit_result["allowed"]:
            logger.warning(
                f"Rate limit exceeded for call {call_id}",
                extra={
                    "call_id": call_id,
                    "phone_number": to_number,
                    "reason": rate_limit_result["reason"],
                }
            )

            # Re-queue with delay
            await self.redis.zadd(
                "call_queue:scheduled",
                {json.dumps(queue_data): int((datetime.utcnow() + timedelta(minutes=5)).timestamp())}
            )
            return

        # Place the call (would integrate with Twilio here)
        logger.info(f"Would place call: {call_id} to {to_number}")

        # Record rate limit usage
        await self.rate_limiter.record_call(to_number, organization_id)

    async def _process_scheduled_queue(self):
        """Process calls from the scheduled queue."""
        now = datetime.utcnow().timestamp()

        # Get calls that are due
        due_calls = await self.redis.zrangebyscore(
            "call_queue:scheduled",
            0,
            now,
            withscores=False
        )

        for item in due_calls:
            # Remove from scheduled queue
            await self.redis.zrem("call_queue:scheduled", item)

            # Add to immediate queue
            await self.redis.lpush("call_queue:immediate", item)

            queue_data = json.loads(item)
            logger.info(f"Moved scheduled call to immediate queue: {queue_data.get('call_id')}")

    def get_amd_config(self) -> Dict[str, Any]:
        """Get Twilio AMD configuration."""
        return self.AMD_CONFIG.copy()

    async def leave_voicemail(
        self,
        call_id: str,
        voicemail_url: str,
        beep_detected: bool = False
    ) -> bool:
        """
        Leave a voicemail message.

        Args:
            call_id: The call ID
            voicemail_url: URL to pre-recorded voicemail message
            beep_detected: Whether the beep was detected by AMD

        Returns:
            True if voicemail was left successfully
        """
        # Get call record
        result = await self.db.execute(select(Call).where(Call.id == call_id))
        call = result.scalar_one_or_none()

        if not call:
            logger.error(f"Call not found for voicemail: {call_id}")
            return False

        if not call.voicemail_detected:
            logger.warning(f"Voicemail not detected for call {call_id}")
            return False

        # In production, this would:
        # 1. Play the voicemail_url audio
        # 2. Wait for beep if not already detected
        # 3. Confirm delivery

        call.outcome = CallOutcome.VOICEMAIL_LEFT
        call.outcome_reason = f"Voicemail left (beep detected: {beep_detected})"
        call.voicemail_beep_detected = beep_detected

        await self.db.flush()

        logger.info(f"Voicemail left for call {call_id}")
        return True


# Singleton instance
call_queue_service: Optional[CallQueueService] = None


async def get_call_queue_service(db: AsyncSession, redis_client: redis.Redis) -> CallQueueService:
    """Get or create the call queue service singleton."""
    global call_queue_service
    if call_queue_service is None:
        call_queue_service = CallQueueService(db, redis_client)
        await call_queue_service.start()
    return call_queue_service
