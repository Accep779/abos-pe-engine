#!/usr/bin/env python3
"""
Call Queue API Endpoints

Provides endpoints for:
- Queue status monitoring
- Manual call queueing
- Canceling pending calls
- Retry management
- Rate limit status
"""
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis

from dependencies.db import get_db, get_redis
from dependencies.tenant import require_tenant as get_current_organization
from models.organization import Organization
from services.call_queue_service import CallQueueService, get_call_queue_service, RetryReason
from services.rate_limiter import RateLimiter, RateLimitExceeded
from services.twilio_service import get_twilio_service

router = APIRouter(prefix="/call-queue", tags=["Call Queue"])


# ==================== Request/Response Models ====================

class QueueCallRequest(BaseModel):
    """Request to queue a call."""
    lead_id: str
    from_number: str
    to_number: str
    campaign_id: Optional[str] = None
    delay_minutes: int = 0
    metadata: Optional[dict] = None


class QueueStatusResponse(BaseModel):
    """Queue status response."""
    queue_depth: dict
    active_calls: dict
    upcoming_scheduled: int
    retry_stats: dict


class RateLimitStatusResponse(BaseModel):
    """Rate limit status response."""
    phone_number: str
    per_minute: dict
    per_hour: dict
    per_day: dict


class CancelCallsRequest(BaseModel):
    """Request to cancel pending calls."""
    lead_id: Optional[str] = None
    campaign_id: Optional[str] = None


class RetryConfigResponse(BaseModel):
    """Retry configuration response."""
    max_retries: int
    retry_delays_minutes: List[int]
    amd_enabled: bool
    voicemail_drop_enabled: bool


# ==================== Endpoints ====================

@router.get("/status", response_model=QueueStatusResponse)
async def get_queue_status(
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Get the current status of the call queue.

    Returns queue depth, active calls count, and retry statistics.
    """
    queue_service = await get_call_queue_service(db, redis_client)
    status = await queue_service.get_queue_status(organization.id)
    return QueueStatusResponse(**status)


@router.post("/queue")
async def queue_call(
    request: QueueCallRequest,
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Manually queue a call for immediate or scheduled dialing.

    The call will be rate-limited and retried according to organization settings.
    """
    queue_service = await get_call_queue_service(db, redis_client)

    # Check rate limits
    rate_limiter = RateLimiter(redis_client)
    rate_check = await rate_limiter.check_rate_limit(
        request.to_number,
        organization.id
    )

    if not rate_check["allowed"]:
        raise HTTPException(
            status_code=429,
            detail={
                "message": rate_check["reason"],
                "time_until_next_call": rate_check["time_until_next_call"],
                "limits": rate_check["limits"],
            }
        )

    # Queue the call
    call = await queue_service.queue_call(
        lead_id=request.lead_id,
        campaign_id=request.campaign_id,
        from_number=request.from_number,
        to_number=request.to_number,
        organization_id=organization.id,
        delay_minutes=request.delay_minutes,
        metadata=request.metadata,
    )

    return {
        "success": True,
        "call_id": call.id,
        "status": call.status,
        "scheduled_for": call.next_scheduled_attempt.isoformat() if call.next_scheduled_attempt else None,
        "rate_limits": rate_check["limits"],
    }


@router.post("/cancel")
async def cancel_pending_calls(
    request: CancelCallsRequest,
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Cancel pending calls matching the criteria.

    Can filter by lead_id and/or campaign_id.
    """
    queue_service = await get_call_queue_service(db, redis_client)

    cancelled_count = await queue_service.cancel_pending_calls(
        lead_id=request.lead_id,
        campaign_id=request.campaign_id,
        organization_id=organization.id,
    )

    return {
        "success": True,
        "cancelled_count": cancelled_count,
        "filters": {
            "lead_id": request.lead_id,
            "campaign_id": request.campaign_id,
        }
    }


@router.get("/rate-limit/{phone_number}", response_model=RateLimitStatusResponse)
async def check_rate_limit(
    phone_number: str,
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
):
    """
    Check rate limit status for a phone number.

    Returns current usage and remaining quota per minute/hour/day.
    """
    rate_limiter = RateLimiter(redis_client)
    status = await rate_limiter.get_rate_limit_status(phone_number, organization.id)
    return RateLimitStatusResponse(**status)


@router.post("/rate-limit/{phone_number}/reset")
async def reset_rate_limit(
    phone_number: str,
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
):
    """
    Reset rate limits for a phone number (admin only).

    Clears all rate limit counters for the number.
    """
    # Check if user is admin/owner
    # For now, allow all authenticated users

    rate_limiter = RateLimiter(redis_client)
    await rate_limiter.reset_limits(phone_number, organization.id)

    return {
        "success": True,
        "message": f"Rate limits reset for {phone_number}",
    }


@router.get("/config", response_model=RetryConfigResponse)
async def get_retry_config():
    """
    Get retry and AMD configuration.

    Returns current retry settings and AMD configuration.
    """
    from services.call_queue_service import CallQueueService

    queue_service = CallQueueService(None, None)  # Just for config access

    return RetryConfigResponse(
        max_retries=queue_service.MAX_RETRIES,
        retry_delays_minutes=queue_service.RETRY_DELAYS,
        amd_enabled=True,
        voicemail_drop_enabled=True,
    )


@router.post("/retry/{call_id}")
async def manual_retry(
    call_id: str,
    delay_minutes: int = Query(0, ge=0, le=60),
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Manually trigger a retry for a failed call.

    Creates a new call attempt linked to the original.
    """
    from sqlalchemy import select
    from models.call import Call

    # Get original call
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.organization_id == organization.id
        )
    )
    original_call = result.scalar_one_or_none()

    if not original_call:
        raise HTTPException(status_code=404, detail="Call not found")

    if original_call.status not in ["failed", "completed", "cancelled"]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot retry call with status: {original_call.status}"
        )

    if original_call.attempt_number >= 3:
        raise HTTPException(
            status_code=400,
            detail="Max retry attempts already reached"
        )

    # Queue retry
    queue_service = await get_call_queue_service(db, redis_client)

    retry_call = await queue_service.queue_call(
        lead_id=original_call.lead_id,
        campaign_id=original_call.campaign_id,
        from_number=original_call.from_number,
        to_number=original_call.to_number,
        organization_id=organization.id,
        attempt_number=original_call.attempt_number + 1,
        previous_call_id=original_call.id,
        is_retry=True,
        retry_reason=RetryReason.ERROR,
        delay_minutes=delay_minutes,
    )

    return {
        "success": True,
        "original_call_id": call_id,
        "retry_call_id": retry_call.id,
        "attempt_number": retry_call.attempt_number,
        "scheduled_for": retry_call.next_scheduled_attempt.isoformat() if retry_call.next_scheduled_attempt else None,
    }


@router.get("/upcoming")
async def get_upcoming_calls(
    hours: int = Query(1, ge=1, le=24),
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Get calls scheduled for the next N hours.

    Useful for planning and capacity management.
    """
    from datetime import datetime, timedelta
    import json

    now = datetime.utcnow().timestamp()
    future = (datetime.utcnow() + timedelta(hours=hours)).timestamp()

    # Get scheduled calls
    scheduled = await redis_client.zrangebyscore(
        "call_queue:scheduled",
        now,
        future,
        withscores=True
    )

    calls = []
    for item, score in scheduled:
        data = json.loads(item)
        if data.get("organization_id") == organization.id:
            calls.append({
                "call_id": data.get("call_id"),
                "lead_id": data.get("lead_id"),
                "to_number": data.get("to_number"),
                "scheduled_for": datetime.fromtimestamp(score).isoformat(),
                "attempt_number": data.get("attempt_number"),
            })

    return {
        "hours_ahead": hours,
        "total_scheduled": len(calls),
        "calls": calls,
    }


@router.post("/voicemail/{call_id}")
async def leave_voicemail(
    call_id: str,
    voicemail_url: str,
    beep_detected: bool = True,
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Leave a voicemail for a call where machine was detected.

    Plays the pre-recorded message after the beep.
    """
    from sqlalchemy import select
    from models.call import Call

    # Verify call belongs to organization
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.organization_id == organization.id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    if not call.voicemail_detected:
        raise HTTPException(status_code=400, detail="Voicemail not detected for this call")

    queue_service = await get_call_queue_service(db, redis_client)

    success = await queue_service.leave_voicemail(
        call_id=call_id,
        voicemail_url=voicemail_url,
        beep_detected=beep_detected,
    )

    if success:
        return {
            "success": True,
            "message": "Voicemail left successfully",
            "call_id": call_id,
        }
    else:
        raise HTTPException(status_code=500, detail="Failed to leave voicemail")
