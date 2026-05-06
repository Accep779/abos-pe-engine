#!/usr/bin/env python3
"""
Calls API routes with Twilio integration
Includes retry logic, rate limiting, and recording transcription
"""
import os
import json
import asyncio
import random
from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, status, Depends, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, desc, func
from sqlalchemy.orm import selectinload


from dependencies.db import get_db
from dependencies.tenant import require_tenant
from dependencies.rate_limit import rate_limit as rate_limit_check
from models.organization import Organization
from models.lead import Lead
from models.call import Call, CallTranscript
from models.campaign import Campaign
from websocket_server import (
    broadcast_call_started,
    broadcast_call_ended,
    broadcast_transcript,
    redis_client
)

router = APIRouter()


# Request/Response Models
class CallStartRequest(BaseModel):
    lead_id: str
    campaign_id: Optional[str] = None
    agent_config: Optional[dict] = None


class CallQualificationRequest(BaseModel):
    timeline: Optional[str] = None
    budget: Optional[str] = None
    decision_maker: Optional[bool] = None
    pain_points: List[str] = []
    next_steps: Optional[str] = None
    notes: Optional[str] = None


class CallResponse(BaseModel):
    id: str
    organization_id: str
    lead_id: str
    lead_name: Optional[str] = None
    lead_phone: Optional[str] = None
    status: str
    direction: str
    duration: int
    started_at: Optional[str]
    ended_at: Optional[str]
    outcome: Optional[str]
    qualification_score: int
    transcript: Optional[List[dict]] = None
    recording_url: Optional[str] = None

class TranscriptSearchResponse(BaseModel):
    call_id: str
    lead_name: Optional[str] = None
    text: str
    speaker: str
    timestamp: str
    rank: float


class CallRetryConfig:
    """Call retry configuration."""
    MAX_RETRIES = 3
    BASE_DELAY_SECONDS = 60  # 1 minute
    MAX_DELAY_SECONDS = 300  # 5 minutes


class RateLimitConfig:
    """Rate limiting configuration."""
    CALLS_PER_HOUR = 10  # Max calls per phone number per hour
    CALLS_PER_DAY = 50   # Max calls per phone number per day


async def check_rate_limit(phone_number: str, organization_id: str) -> tuple[bool, str]:
    """
    Check if phone number has exceeded rate limits.
    Returns (allowed, reason) tuple.
    """
    now = datetime.utcnow()

    # Check hourly limit
    hour_ago = now - timedelta(hours=1)
    hour_key = f"rate_limit:{organization_id}:{phone_number}:hour"
    hour_count = await redis_client.get(hour_key)

    if hour_count and int(hour_count) >= RateLimitConfig.CALLS_PER_HOUR:
        return False, f"Rate limit exceeded: {RateLimitConfig.CALLS_PER_HOUR} calls per hour"

    # Check daily limit
    day_ago = now - timedelta(days=1)
    day_key = f"rate_limit:{organization_id}:{phone_number}:day"
    day_count = await redis_client.get(day_key)

    if day_count and int(day_count) >= RateLimitConfig.CALLS_PER_DAY:
        return False, f"Rate limit exceeded: {RateLimitConfig.CALLS_PER_DAY} calls per day"

    return True, ""


async def increment_rate_limit(phone_number: str, organization_id: str):
    """Increment rate limit counters for phone number."""
    hour_key = f"rate_limit:{organization_id}:{phone_number}:hour"
    day_key = f"rate_limit:{organization_id}:{phone_number}:day"

    # Increment hour counter (expire after 1 hour)
    await redis_client.incr(hour_key)
    await redis_client.expire(hour_key, 3600)

    # Increment day counter (expire after 24 hours)
    await redis_client.incr(day_key)
    await redis_client.expire(day_key, 86400)


async def calculate_retry_delay(attempt: int) -> int:
    """
    Calculate retry delay with exponential backoff and jitter.
    """
    # Exponential backoff: base * (2 ^ attempt)
    delay = CallRetryConfig.BASE_DELAY_SECONDS * (2 ** attempt)

    # Cap at max delay
    delay = min(delay, CallRetryConfig.MAX_DELAY_SECONDS)

    # Add jitter (±20%)
    jitter = random.uniform(0.8, 1.2)
    delay = int(delay * jitter)

    return delay


async def initiate_twilio_call(
    call_id: str,
    to_number: str,
    organization_id: str,
    db: AsyncSession,
    attempt: int = 1
):
    """
    Background task to initiate Twilio call with retry logic.
    """
    from twilio.rest import Client

    try:
        # Get Twilio credentials from environment
        account_sid = os.getenv("TWILIO_ACCOUNT_SID")
        auth_token = os.getenv("TWILIO_AUTH_TOKEN")
        from_number = os.getenv("TWILIO_FROM_NUMBER")

        if not all([account_sid, auth_token, from_number]):
            raise Exception("Twilio credentials not configured")

        # Initialize Twilio client
        client = Client(account_sid, auth_token)

        # Create webhook URL
        backend_url = os.getenv("BACKEND_URL", "https://your-app.up.railway.app")
        webhook_url = f"{backend_url}/webhooks/twilio/status/{call_id}"

        # Make the call
        twilio_call = client.calls.create(
            to=to_number,
            from_=from_number,
            url=f"{backend_url}/webhooks/twilio/voice",
            status_callback=webhook_url,
            status_callback_event=['initiated', 'ringing', 'answered', 'completed'],
            status_callback_method='POST',
            machine_detection='Enable',
            machine_detection_timeout=30,
            record=True,  # Enable recording
            recording_status_callback=f"{backend_url}/webhooks/twilio/recording/{call_id}",
            recording_status_callback_event=['completed'],
            recording_status_callback_method='POST'
        )

        # Update call with Twilio SID
        result = await db.execute(
            select(Call).where(Call.id == call_id)
        )
        call = result.scalar_one_or_none()

        if call:
            call.twilio_call_sid = twilio_call.sid
            call.status = "queued"
            await db.commit()

        print(f"📞 Call initiated: {call_id} (Twilio SID: {twilio_call.sid})")

    except Exception as e:
        print(f"❌ Failed to initiate call {call_id}: {e}")

        # Update call status to failed
        result = await db.execute(
            select(Call).where(Call.id == call_id)
        )
        call = result.scalar_one_or_none()

        if call:
            # Check if we should retry
            if attempt < CallRetryConfig.MAX_RETRIES:
                delay = await calculate_retry_delay(attempt)
                print(f"🔄 Scheduling retry {attempt + 1} for call {call_id} in {delay}s")

                call.status = "retrying"
                call.provider_metadata = call.provider_metadata or {}
                call.provider_metadata[f"retry_{attempt}"] = {
                    "error": str(e),
                    "timestamp": datetime.utcnow().isoformat()
                }
                await db.commit()

                # Schedule retry
                await asyncio.sleep(delay)
                await initiate_twilio_call(call_id, to_number, organization_id, db, attempt + 1)
            else:
                # Max retries exceeded
                call.status = "failed"
                call.outcome = "failed"
                call.outcome_reason = f"Max retries exceeded: {str(e)}"
                await db.commit()

                print(f"❌ Call {call_id} failed after {attempt} attempts")


@router.get("", response_model=List[CallResponse])
async def list_calls(
    status: Optional[str] = None,
    lead_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """List calls with filtering."""
    query = select(Call).options(selectinload(Call.lead)).where(
        and_(
            Call.organization_id == organization.id,
            Call.deleted_at.is_(None)
        )
    )

    if status:
        query = query.where(Call.status == status)
    if lead_id:
        query = query.where(Call.lead_id == lead_id)

    query = query.order_by(desc(Call.created_at))
    query = query.offset(offset).limit(limit)

    result = await db.execute(query)
    calls = result.scalars().all()

    response = []
    for call in calls:
        call_dict = call.to_dict(include_transcript=False)
        # Enrich with lead data if available
        if call.lead:
            call_dict["lead_name"] = call.lead.name
            call_dict["lead_phone"] = call.lead.phone
        else:
            call_dict["lead_phone"] = call.to_number
            
        response.append(call_dict)

    return response


@router.post("/start", response_model=CallResponse, status_code=status.HTTP_201_CREATED)
async def start_call(
    request: CallStartRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Start a new call with rate limiting."""
    # Verify lead exists
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == request.lead_id,
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    # Check rate limits
    allowed, reason = await check_rate_limit(lead.phone, organization.id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=reason
        )

    # Create call record
    call = Call(
        organization_id=organization.id,
        lead_id=request.lead_id,
        from_number=os.getenv("TWILIO_FROM_NUMBER", ""),
        to_number=lead.phone,
        campaign_id=request.campaign_id,
        status="scheduled",
        agent_prompt_variant=request.agent_config.get("variant", "default") if request.agent_config else "default"
    )

    db.add(call)
    await db.commit()
    await db.refresh(call)

    # Increment rate limit
    await increment_rate_limit(lead.phone, organization.id)

    # Trigger Twilio call in background
    background_tasks.add_task(
        initiate_twilio_call,
        call.id,
        lead.phone,
        organization.id,
        db
    )

    return call.to_dict()


    return call.to_dict(include_transcript=True)


@router.get("/live", response_model=List[CallResponse])
async def get_live_calls(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get currently active calls."""
    # Get active calls from Redis
    pattern = f"call:{organization.id}:*"
    keys = await redis_client.keys(pattern)
    
    active_calls = []
    if keys:
        # Get values
        values = await redis_client.mget(keys)
        for value in values:
            if value:
                try:
                    call_data = json.loads(value)
                    # Ensure it matches CallResponse structure
                    # Redis data might differ from DB model, map accordingly
                    active_calls.append(call_data)
                except json.JSONDecodeError:
                    continue
    
    # Also check DB for reliable status
    # This ensures we don't miss calls if Redis is out of sync
    result = await db.execute(
        select(Call).options(selectinload(Call.lead)).where(
            and_(
                Call.organization_id == organization.id,
                Call.status.in_(['in_progress', 'ringing', 'queued']),
                Call.deleted_at.is_(None)
            )
        )
    )
    db_calls = result.scalars().all()
    
    # Merge/De-duplicate (prefer DB for structure, Redis for real-time state if needed)
    # For simplicity, we'll return DB calls as the source of truth for the list, 
    # as they have the full relation data
    
    response = []
    for call in db_calls:
        call_dict = call.to_dict(include_transcript=True)
        if call.lead:
            call_dict["lead_name"] = call.lead.name
            call_dict["lead_phone"] = call.lead.phone
        else:
            call_dict["lead_phone"] = call.to_number
            
        response.append(call_dict)
        
    return response


@router.get("/{call_id}")
async def get_call(
    call_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get call details."""
    result = await db.execute(
        select(Call).where(
            and_(
                Call.id == call_id,
                Call.organization_id == organization.id
            )
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    return call.to_dict(include_transcript=True)


@router.post("/{call_id}/qualify")
async def submit_qualification(
    call_id: str,
    request: CallQualificationRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Submit qualification data for a call."""
    result = await db.execute(
        select(Call).where(
            and_(
                Call.id == call_id,
                Call.organization_id == organization.id
            )
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    # Update qualification data
    call.qualification_data = request.dict()
    call.qualification_complete = True

    # Calculate qualification score
    score = 0
    if request.timeline:
        if request.timeline in ["Immediate", "1-3 months"]:
            score += 30
        elif request.timeline == "3-6 months":
            score += 15

    if request.budget:
        score += 25

    if request.decision_maker:
        score += 30

    if request.pain_points:
        score += len(request.pain_points) * 5

    call.qualification_score = min(score, 100)

    # Update lead
    result = await db.execute(
        select(Lead).where(Lead.id == call.lead_id)
    )
    lead = result.scalar_one_or_none()

    if lead:
        lead.score = call.qualification_score
        lead.timeline = request.timeline
        lead.budget = request.budget
        lead.decision_maker = request.decision_maker
        lead.pain_points = request.pain_points
        lead.calculate_temperature()

    await db.commit()

    # Broadcast lead qualified event
    if call.qualification_score >= 70:
        background_tasks.add_task(
            broadcast_lead_qualified,
            organization.id,
            call_id,
            {
                "call_id": call_id,
                "lead_id": call.lead_id,
                "qualification_score": call.qualification_score,
                "qualification_data": call.qualification_data
            }
        )

    return {
        "status": "success",
        "qualification_score": call.qualification_score,
        "lead_temperature": lead.temperature if lead else None
    }


@router.get("/{call_id}/transcript")
async def get_call_transcript(
    call_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get call transcript from database and Redis."""
    result = await db.execute(
        select(Call).where(
            and_(
                Call.id == call_id,
                Call.organization_id == organization.id
            )
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    # Get transcript from database
    result = await db.execute(
        select(CallTranscript).where(
            CallTranscript.call_id == call_id
        ).order_by(CallTranscript.sequence_number)
    )
    transcripts = result.scalars().all()

    # Get real-time transcript from Redis
    redis_transcript = await redis_client.lrange(f"transcript:{call_id}", 0, -1)

    return {
        "call_id": call_id,
        "transcript_segments": [t.to_dict() for t in transcripts],
        "real_time_transcript": [json.loads(t) for t in redis_transcript],
        "total_segments": len(transcripts) + len(redis_transcript)
    }


@router.get("/stats/overview")
async def get_call_stats(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get call statistics."""
    # Total calls
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.deleted_at.is_(None)
            )
        )
    )
    total_calls = result.scalar()

    # Status breakdown
    result = await db.execute(
        select(Call.status, func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.deleted_at.is_(None)
            )
        ).group_by(Call.status)
    )
    status_counts = {status: count for status, count in result.all()}

    # Total duration
    result = await db.execute(
        select(func.sum(Call.duration)).where(
            and_(
                Call.organization_id == organization.id,
                Call.deleted_at.is_(None)
            )
        )
    )
    total_duration = result.scalar() or 0

    # Average duration
    result = await db.execute(
        select(func.avg(Call.duration)).where(
            and_(
                Call.organization_id == organization.id,
                Call.deleted_at.is_(None),
                Call.duration > 0
            )
        )
    )
    avg_duration = result.scalar() or 0

    # Outcome breakdown
    result = await db.execute(
        select(Call.outcome, func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.deleted_at.is_(None)
            )
        ).group_by(Call.outcome)
    )
    outcome_counts = {outcome: count for outcome, count in result.all()}

    # Active calls from Redis
    active_calls = await redis_client.keys(f"call:{organization.id}:*")

    return {
        "total_calls": total_calls,
        "by_status": status_counts,
        "by_outcome": outcome_counts,
        "total_duration_seconds": total_duration,
        "average_duration_seconds": round(avg_duration, 2) if avg_duration else 0,
        "active_calls": len(active_calls)
    }


@router.get("/stats/queue")
async def get_queue_status(
    organization: Organization = Depends(require_tenant),
):
    """Get call queue status for real-time dashboard."""
    org_id = organization.id

    # Get queue metrics from Redis
    queue_key = f"call_queue:{org_id}"
    queue_depth = await redis_client.llen(queue_key)

    # Get active/processing calls
    processing_key = f"call_processing:{org_id}"
    processing = await redis_client.hlen(processing_key)

    # Get recent history
    history_key = f"call_queue_history:{org_id}"
    recent_history = await redis_client.lrange(history_key, 0, 99)

    # Parse history
    parsed_history = []
    for h in recent_history:
        try:
            parsed_history.append(json.loads(h))
        except:
            pass

    return {
        "queue_depth": queue_depth,
        "processing": processing,
        "total_active": queue_depth + processing,
        "recent_history": parsed_history,
        "timestamp": datetime.utcnow().isoformat()
    }


@router.post("/{call_id}/retry")
async def retry_call(
    call_id: str,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Manually retry a failed call."""
    result = await db.execute(
        select(Call).where(
            and_(
                Call.id == call_id,
                Call.organization_id == organization.id
            )
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    if call.status not in ["failed", "no_answer"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot retry call with status: {call.status}"
        )

    # Reset call status
    call.status = "scheduled"
    call.outcome = None
    call.outcome_reason = None
    await db.commit()

    # Trigger call in background
    background_tasks.add_task(
        initiate_twilio_call,
        call.id,
        call.to_number,
        organization.id,
        db
    )

    return {"status": "success", "message": "Call retry initiated"}


@router.post("/{call_id}/transcribe-recording")
async def transcribe_call_recording(
    call_id: str,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Trigger transcription of call recording using Deepgram."""
    result = await db.execute(
        select(Call).where(
            and_(
                Call.id == call_id,
                Call.organization_id == organization.id
            )
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    if not call.recording_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No recording available for this call"
        )

    # Trigger transcription in background
    background_tasks.add_task(
        transcribe_recording,
        call_id,
        call.recording_url,
        organization.id,
        db
    )

    return {"status": "success", "message": "Transcription started"}


@router.get("/search", response_model=List[TranscriptSearchResponse])
async def search_transcripts(
    q: str,
    lead_id: Optional[str] = None,
    campaign_id: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    limit: int = 20,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Search through call transcripts using PostgreSQL Full-Text Search.
    Supports linguistic normalization and rank-based results.
    """
    if not q:
        return []

    # Use plainto_tsquery for natural language search
    # We join with Call and Lead to provide context in results
    from sqlalchemy import text
    
    # We use raw text for the complex @@ and ts_rank logic which is cleaner in PG
    # but we leverage SQLAlchemy for the filtering parts
    query_str = """
        SELECT 
            ct.call_id,
            l.name as lead_name,
            ct.text,
            ct.speaker,
            ct.timestamp,
            ts_rank(ct.search_vector, query) as rank
        FROM call_transcripts ct
        JOIN calls c ON ct.call_id = c.id
        LEFT JOIN leads l ON c.lead_id = l.id,
        plainto_tsquery('english', :q) query
        WHERE ct.search_vector @@ query
        AND c.organization_id = :org_id
    """
    
    params = {"q": q, "org_id": organization.id, "limit": limit}

    if lead_id:
        query_str += " AND c.lead_id = :lead_id"
        params["lead_id"] = lead_id
    
    if campaign_id:
        query_str += " AND c.campaign_id = :campaign_id"
        params["campaign_id"] = campaign_id
        
    if start_date:
        query_str += " AND ct.timestamp >= :start_date"
        params["start_date"] = start_date
        
    if end_date:
        query_str += " AND ct.timestamp <= :end_date"
        params["end_date"] = end_date

    query_str += " ORDER BY rank DESC LIMIT :limit"

    result = await db.execute(text(query_str), params)
    rows = result.all()

    return [
        {
            "call_id": row.call_id,
            "lead_name": row.lead_name,
            "text": row.text,
            "speaker": row.speaker,
            "timestamp": row.timestamp.isoformat() if row.timestamp else None,
            "rank": float(row.rank)
        }
        for row in rows
    ]


# Background task for recording transcription
async def transcribe_recording(
    call_id: str,
    recording_url: str,
    organization_id: str,
    db: AsyncSession
):
    """Transcribe call recording using Deepgram."""
    try:
        from deepgram import DeepgramClient, PrerecordedOptions

        # Get Deepgram API key
        deepgram_api_key = os.getenv("DEEPGRAM_API_KEY")
        if not deepgram_api_key:
            print(f"❌ Deepgram API key not configured")
            return

        # Initialize Deepgram client
        deepgram = DeepgramClient(deepgram_api_key)

        # Get recording audio
        import httpx
        account_sid = os.getenv("TWILIO_ACCOUNT_SID")
        auth_token = os.getenv("TWILIO_AUTH_TOKEN")

        async with httpx.AsyncClient() as client:
            response = await client.get(
                recording_url + ".mp3",
                auth=(account_sid, auth_token)
            )
            response.raise_for_status()
            audio_data = response.content

        # Configure transcription options
        options = PrerecordedOptions(
            model="nova-2",
            smart_format=True,
            punctuate=True,
            diarize=True,  # Speaker diarization
            utterances=True,
            utt_split=1000
        )

        # Transcribe
        response = deepgram.listen.prerecorded.v("1").transcribe_file(
            audio_data,
            options
        )

        # Extract transcript
        transcript = []
        if response.results and response.results.channels:
            for channel in response.results.channels:
                for alternative in channel.alternatives:
                    for word in alternative.words:
                        transcript.append({
                            "word": word.word,
                            "start": word.start,
                            "end": word.end,
                            "confidence": word.confidence,
                            "speaker": word.speaker
                        })

        # Store transcript in database
        result = await db.execute(
            select(Call).where(Call.id == call_id)
        )
        call = result.scalar_one_or_none()

        if call:
            call.transcript = transcript
            call.provider_metadata = call.provider_metadata or {}
            call.provider_metadata["deepgram_transcription"] = {
                "transcribed_at": datetime.utcnow().isoformat(),
                "word_count": len(transcript),
                "speakers": list(set([w["speaker"] for w in transcript]))
            }
            await db.commit()

            # Store in Redis for real-time access
            await redis_client.setex(
                f"transcription:{call_id}",
                86400,  # 24 hours
                json.dumps({
                    "transcript": transcript,
                    "word_count": len(transcript)
                })
            )

        print(f"✅ Recording transcribed for call {call_id}")

    except Exception as e:
        print(f"❌ Failed to transcribe recording for call {call_id}: {e}")


import json
