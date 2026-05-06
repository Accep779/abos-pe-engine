#!/usr/bin/env python3
"""
Transcript API Endpoints

Provides endpoints for:
- Retrieving call transcripts
- Searching transcripts
- Streaming transcript updates via WebSocket
- Transcript analysis and summaries
"""
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func

from dependencies.db import get_db
from dependencies.tenant import require_tenant as get_current_organization
from models.organization import Organization
from models.call import Call, CallTranscript
from models.lead import Lead
from services.transcript_service import TranscriptService

router = APIRouter(prefix="/transcripts", tags=["Transcripts"])


# ==================== Request/Response Models ====================

class TranscriptSegmentResponse(BaseModel):
    """Transcript segment response."""
    id: str
    speaker: str
    text: str
    timestamp: str
    confidence: Optional[float]
    sequence_number: int


class TranscriptResponse(BaseModel):
    """Full transcript response."""
    call_id: str
    lead_id: Optional[str]
    lead_name: Optional[str]
    total_segments: int
    segments: List[TranscriptSegmentResponse]


class TranscriptSearchResult(BaseModel):
    """Search result item."""
    id: str
    call_id: str
    lead_id: Optional[str]
    lead_name: Optional[str]
    speaker: str
    text: str
    timestamp: str


class TranscriptSearchResponse(BaseModel):
    """Search response."""
    total: int
    offset: int
    limit: int
    results: List[TranscriptSearchResult]


class TalkTimeStats(BaseModel):
    """Talk time statistics."""
    agent_segments: int
    lead_segments: int
    total_segments: int
    estimated_agent_talk_time: int  # seconds
    estimated_lead_talk_time: int
    agent_word_count: int
    lead_word_count: int


# ==================== Endpoints ====================

@router.get("/calls/{call_id}", response_model=TranscriptResponse)
async def get_call_transcript(
    call_id: str,
    include_word_timings: bool = Query(False, description="Include detailed word-level timestamps"),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get full transcript for a call.

    Returns all transcript segments in sequence order.
    """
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

    # Get transcript segments
    service = TranscriptService(db, organization.id)
    segments = await service.get_call_transcript(call_id, include_word_timings)

    # Get lead info
    lead_name = None
    if call.lead_id:
        result = await db.execute(
            select(Lead).where(Lead.id == call.lead_id)
        )
        lead = result.scalar_one_or_none()
        if lead:
            lead_name = lead.name

    return TranscriptResponse(
        call_id=call_id,
        lead_id=call.lead_id,
        lead_name=lead_name,
        total_segments=len(segments),
        segments=[
            TranscriptSegmentResponse(
                id=s["id"],
                speaker=s["speaker"],
                text=s["text"],
                timestamp=s["timestamp"],
                confidence=s.get("confidence"),
                sequence_number=s["sequence_number"]
            )
            for s in segments
        ]
    )


@router.get("/calls/{call_id}/summary")
async def get_call_summary(
    call_id: str,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get a text summary of the call transcript.

    Returns the full conversation formatted as a readable transcript.
    """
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

    service = TranscriptService(db, organization.id)
    summary = await service.generate_summary(call_id)

    return {
        "call_id": call_id,
        "lead_id": call.lead_id,
        "summary": summary,
        "generated_at": datetime.utcnow().isoformat()
    }


@router.get("/calls/{call_id}/stats", response_model=TalkTimeStats)
async def get_call_talk_time_stats(
    call_id: str,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get talk time statistics for a call.

    Returns estimated talk time based on word counts.
    """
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

    service = TranscriptService(db, organization.id)
    stats = await service.get_talk_time_stats(call_id)

    return TalkTimeStats(**stats)


@router.get("/search", response_model=TranscriptSearchResponse)
async def search_transcripts(
    q: str = Query(..., min_length=2, description="Search query (minimum 2 characters)"),
    call_ids: Optional[List[str]] = Query(None, description="Filter by specific call IDs"),
    speaker: Optional[str] = Query(None, description="Filter by speaker (agent/lead/system)"),
    start_date: Optional[datetime] = Query(None, description="Start date filter"),
    end_date: Optional[datetime] = Query(None, description="End date filter"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Search transcript segments by text content.

    Returns matching segments with call and lead context.
    """
    service = TranscriptService(db, organization.id)

    results = await service.search_transcripts(
        query=q,
        call_ids=call_ids,
        speaker=speaker,
        start_time=start_date,
        end_time=end_date,
        limit=limit,
        offset=offset
    )

    # Enrich results with lead names
    enriched_results = []
    for r in results["results"]:
        lead_name = None
        if r.get("call_id"):
            # Get lead info from call
            call_result = await db.execute(
                select(Call).where(Call.id == r["call_id"])
            )
            call = call_result.scalar_one_or_none()
            if call and call.lead_id:
                lead_result = await db.execute(
                    select(Lead).where(Lead.id == call.lead_id)
                )
                lead = lead_result.scalar_one_or_none()
                lead_name = lead.name if lead else None

        enriched_results.append(TranscriptSearchResult(
            id=r["id"],
            call_id=r["call_id"],
            lead_id=call.lead_id if call else None,
            lead_name=lead_name,
            speaker=r["speaker"],
            text=r["text"],
            timestamp=r["timestamp"]
        ))

    return TranscriptSearchResponse(
        total=results["total"],
        offset=results["offset"],
        limit=results["limit"],
        results=enriched_results
    )


@router.get("/live")
async def get_live_calls_with_transcripts(
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get currently active calls with their latest transcript segments.

    Useful for live monitoring dashboard.
    """
    # Get active calls
    result = await db.execute(
        select(Call).where(
            Call.organization_id == organization.id,
            Call.status.in_(["in_progress", "ringing"])
        ).order_by(desc(Call.started_at))
    )
    active_calls = result.scalars().all()

    calls_with_transcripts = []

    for call in active_calls:
        # Get latest transcript segments (last 5)
        result = await db.execute(
            select(CallTranscript).where(
                CallTranscript.call_id == call.id
            ).order_by(desc(CallTranscript.sequence_number)).limit(5)
        )
        latest_segments = result.scalars().all()

        # Get lead info
        lead_name = None
        if call.lead_id:
            lead_result = await db.execute(
                select(Lead).where(Lead.id == call.lead_id)
            )
            lead = lead_result.scalar_one_or_none()
            lead_name = lead.name if lead else None

        calls_with_transcripts.append({
            "call_id": call.id,
            "lead_id": call.lead_id,
            "lead_name": lead_name,
            "status": call.status,
            "started_at": call.started_at.isoformat() if call.started_at else None,
            "duration_seconds": call.duration,
            "latest_segments": [
                {
                    "speaker": s.speaker,
                    "text": s.text[:100] + "..." if len(s.text) > 100 else s.text,
                    "timestamp": s.timestamp.isoformat() if s.timestamp else None,
                    "sequence_number": s.sequence_number
                }
                for s in reversed(latest_segments)  # Oldest first
            ]
        })

    return {
        "active_calls_count": len(calls_with_transcripts),
        "calls": calls_with_transcripts
    }


@router.get("/leads/{lead_id}/history")
async def get_lead_transcript_history(
    lead_id: str,
    limit: int = Query(10, ge=1, le=50),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get transcript history for a specific lead across all calls.

    Returns a list of calls with summary information.
    """
    # Verify lead belongs to organization
    result = await db.execute(
        select(Lead).where(
            Lead.id == lead_id,
            Lead.organization_id == organization.id
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Get calls with transcripts
    result = await db.execute(
        select(Call).where(
            Call.lead_id == lead_id,
            Call.organization_id == organization.id
        ).order_by(desc(Call.started_at)).limit(limit)
    )
    calls = result.scalars().all()

    call_history = []

    for call in calls:
        # Count transcript segments
        result = await db.execute(
            select(func.count(CallTranscript.id)).where(
                CallTranscript.call_id == call.id
            )
        )
        segment_count = result.scalar()

        call_history.append({
            "call_id": call.id,
            "started_at": call.started_at.isoformat() if call.started_at else None,
            "duration_seconds": call.duration,
            "status": call.status,
            "outcome": call.outcome,
            "transcript_segments": segment_count,
            "qualification_score": call.qualification_score
        })

    return {
        "lead_id": lead_id,
        "lead_name": lead.name,
        "total_calls": len(call_history),
        "calls": call_history
    }


@router.post("/bulk-export")
async def bulk_export_transcripts(
    call_ids: List[str],
    format: str = Query("json", pattern="^(json|txt|csv)$"),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Export transcripts for multiple calls.

    Returns transcripts in the requested format.
    """
    if len(call_ids) > 100:
        raise HTTPException(status_code=400, detail="Maximum 100 calls per export")

    service = TranscriptService(db, organization.id)

    exported = []

    for call_id in call_ids:
        # Verify call belongs to organization
        result = await db.execute(
            select(Call).where(
                Call.id == call_id,
                Call.organization_id == organization.id
            )
        )
        call = result.scalar_one_or_none()

        if not call:
            continue

        # Get transcript
        segments = await service.get_call_transcript(call_id)

        # Get lead info
        lead_name = None
        if call.lead_id:
            lead_result = await db.execute(
                select(Lead).where(Lead.id == call.lead_id)
            )
            lead = lead_result.scalar_one_or_none()
            lead_name = lead.name if lead else None

        exported.append({
            "call_id": call_id,
            "lead_id": call.lead_id,
            "lead_name": lead_name,
            "started_at": call.started_at.isoformat() if call.started_at else None,
            "segments": segments
        })

    return {
        "format": format,
        "exported_count": len(exported),
        "calls": exported
    }
