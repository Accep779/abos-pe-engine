#!/usr/bin/env python3
"""
Transcript streaming service for LiveKit agent
Receives real-time transcript segments from the agent and broadcasts to WebSocket clients
"""
import os
import json
import asyncio
from datetime import datetime
from typing import Optional, Dict, List
from dataclasses import dataclass, asdict

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from models.call import CallTranscript
from websocket_server import (
    broadcast_transcript,
    redis_client,
    ws_manager
)


@dataclass
class TranscriptSegment:
    """Represents a transcript segment."""
    call_id: str
    organization_id: str
    speaker: str  # "agent", "lead", or "system"
    text: str
    confidence: float
    timestamp: datetime
    sequence_number: int
    word_timings: Optional[List[dict]] = None

    def to_dict(self) -> dict:
        return {
            "call_id": self.call_id,
            "organization_id": self.organization_id,
            "speaker": self.speaker,
            "text": self.text,
            "confidence": self.confidence,
            "timestamp": self.timestamp.isoformat(),
            "sequence_number": self.sequence_number,
            "word_timings": self.word_timings or []
        }


class TranscriptStreamer:
    """
    Handles real-time transcript streaming from LiveKit agents.
    Receives segments, stores in Redis for real-time access,
    and persists to database.
    """

    def __init__(self):
        self.segments: Dict[str, List[TranscriptSegment]] = {}
        self.sequence_counters: Dict[str, int] = {}

    async def add_segment(
        self,
        call_id: str,
        organization_id: str,
        speaker: str,
        text: str,
        confidence: float = 0.0,
        word_timings: Optional[List[dict]] = None
    ) -> TranscriptSegment:
        """
        Add a new transcript segment.
        Broadcasts to WebSocket clients and stores in Redis.
        """
        # Get next sequence number
        if call_id not in self.sequence_counters:
            self.sequence_counters[call_id] = 0
        self.sequence_counters[call_id] += 1

        # Create segment
        segment = TranscriptSegment(
            call_id=call_id,
            organization_id=organization_id,
            speaker=speaker,
            text=text,
            confidence=confidence,
            timestamp=datetime.utcnow(),
            sequence_number=self.sequence_counters[call_id],
            word_timings=word_timings
        )

        # Store in memory buffer
        if call_id not in self.segments:
            self.segments[call_id] = []
        self.segments[call_id].append(segment)

        # Store in Redis for real-time access
        await self._store_in_redis(segment)

        # Broadcast to WebSocket clients
        await broadcast_transcript(
            organization_id,
            call_id,
            segment.to_dict()
        )

        return segment

    async def _store_in_redis(self, segment: TranscriptSegment):
        """Store segment in Redis for real-time access."""
        key = f"transcript:{segment.call_id}"

        # Push to list
        await redis_client.rpush(
            key,
            json.dumps(segment.to_dict())
        )

        # Set expiration (24 hours)
        await redis_client.expire(key, 86400)

    async def persist_to_database(self, call_id: str, db: AsyncSession):
        """
        Persist buffered segments to database.
        Called when call ends.
        """
        if call_id not in self.segments:
            return

        segments = self.segments[call_id]

        for segment in segments:
            transcript = CallTranscript(
                call_id=segment.call_id,
                speaker=segment.speaker,
                text=segment.text,
                timestamp=segment.timestamp,
                confidence=str(segment.confidence),
                sequence_number=segment.sequence_number,
                word_timings=segment.word_timings
            )
            db.add(transcript)

        await db.commit()

        # Clear from memory
        del self.segments[call_id]
        if call_id in self.sequence_counters:
            del self.sequence_counters[call_id]

        print(f"✅ Persisted {len(segments)} transcript segments for call {call_id}")

    async def get_transcript(self, call_id: str, include_realtime: bool = True) -> List[dict]:
        """
        Get transcript for a call.
        Returns segments from Redis (real-time) and optionally from memory buffer.
        """
        segments = []

        # Get from Redis
        key = f"transcript:{call_id}"
        redis_segments = await redis_client.lrange(key, 0, -1)

        for seg in redis_segments:
            try:
                segments.append(json.loads(seg))
            except:
                pass

        # Get from memory buffer (if not yet persisted)
        if call_id in self.segments:
            for seg in self.segments[call_id]:
                segments.append(seg.to_dict())

        # Sort by sequence number
        segments.sort(key=lambda x: x.get("sequence_number", 0))

        return segments

    async def clear_transcript(self, call_id: str):
        """Clear transcript data for a call."""
        if call_id in self.segments:
            del self.segments[call_id]
        if call_id in self.sequence_counters:
            del self.sequence_counters[call_id]

        # Clear from Redis
        await redis_client.delete(f"transcript:{call_id}")


# Global transcript streamer instance
transcript_streamer = TranscriptStreamer()


# API endpoints for transcript streaming
from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel

router = APIRouter()


class TranscriptSegmentRequest(BaseModel):
    """Request to add a transcript segment."""
    call_id: str
    speaker: str
    text: str
    confidence: Optional[float] = 0.0
    word_timings: Optional[List[dict]] = None


class AgentStatusRequest(BaseModel):
    """Request to update agent status."""
    agent_id: str
    status: str
    details: Optional[dict] = None


@router.post("/transcript/segment")
async def add_transcript_segment(request: TranscriptSegmentRequest):
    """
    Add a transcript segment from the LiveKit agent.
    This endpoint is called by the agent to broadcast transcript in real-time.
    """
    # Get call from Redis to verify it exists and get organization_id
    call_keys = await redis_client.keys(f"call:*:{request.call_id}")

    if not call_keys:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    # Extract organization_id from key
    key_parts = call_keys[0].split(":")
    organization_id = key_parts[1]

    # Add segment
    segment = await transcript_streamer.add_segment(
        call_id=request.call_id,
        organization_id=organization_id,
        speaker=request.speaker,
        text=request.text,
        confidence=request.confidence or 0.0,
        word_timings=request.word_timings
    )

    return {
        "status": "success",
        "segment": segment.to_dict()
    }


@router.get("/transcript/{call_id}")
async def get_transcript(call_id: str, include_realtime: bool = True):
    """Get transcript for a call."""
    segments = await transcript_streamer.get_transcript(call_id, include_realtime)
    return {
        "call_id": call_id,
        "segments": segments,
        "total_segments": len(segments)
    }


@router.post("/call/{call_id}/end")
async def end_call(call_id: str):
    """
    Mark call as ended and persist transcript to database.
    Called by the agent when call ends.
    """
    async with AsyncSessionLocal() as db:
        try:
            # Persist transcript to database
            await transcript_streamer.persist_to_database(call_id, db)

            return {
                "status": "success",
                "message": f"Call {call_id} ended and transcript persisted"
            }
        except Exception as e:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to persist transcript: {str(e)}"
            )


@router.post("/agent/status")
async def update_agent_status(request: AgentStatusRequest):
    """Update agent worker status."""
    # Get organization_id from request or context
    organization_id = request.details.get("organization_id") if request.details else None

    if not organization_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="organization_id required in details"
        )

    # Store status in Redis
    status_key = f"agent_status:{organization_id}:{request.agent_id}"
    await redis_client.hset(
        status_key,
        mapping={
            "status": request.status,
            "updated_at": datetime.utcnow().isoformat(),
            **{k: str(v) for k, v in (request.details or {}).items()}
        }
    )
    await redis_client.expire(status_key, 3600)  # Expire after 1 hour

    # Broadcast status update
    from websocket_server import broadcast_agent_status
    await broadcast_agent_status(
        organization_id,
        request.agent_id,
        request.status,
        request.details
    )

    return {"status": "success"}


@router.get("/agent/status/{organization_id}")
async def get_agent_status(organization_id: str):
    """Get status of all agents for an organization."""
    pattern = f"agent_status:{organization_id}:*"
    keys = await redis_client.keys(pattern)

    agents = []
    for key in keys:
        agent_id = key.split(":")[-1]
        status_data = await redis_client.hgetall(key)
        agents.append({
            "agent_id": agent_id,
            **status_data
        })

    return {
        "organization_id": organization_id,
        "agents": agents,
        "count": len(agents)
    }


# Live dashboard endpoints
@router.get("/dashboard/active-calls/{organization_id}")
async def get_active_calls(organization_id: str):
    """Get active calls for live dashboard."""
    pattern = f"call:{organization_id}:*"
    keys = await redis_client.keys(pattern)

    active_calls = []
    for key in keys:
        call_data = await redis_client.hgetall(key)
        if call_data.get("status") in ["in_progress", "ringing", "queued"]:
            # Get transcript preview
            transcript = await transcript_streamer.get_transcript(call_data.get("call_id"), include_realtime=True)
            recent_transcript = transcript[-3:] if transcript else []  # Last 3 segments

            active_calls.append({
                **call_data,
                "transcript_preview": recent_transcript
            })

    return {
        "organization_id": organization_id,
        "active_calls": active_calls,
        "count": len(active_calls),
        "timestamp": datetime.utcnow().isoformat()
    }


@router.get("/dashboard/stats/{organization_id}")
async def get_dashboard_stats(organization_id: str):
    """Get dashboard statistics."""
    # Active calls
    active_calls = await redis_client.keys(f"call:{organization_id}:*")
    active_count = len([k for k in active_calls if
                       (await redis_client.hget(k, "status")) in ["in_progress", "ringing"]])

    # Agent statuses
    agent_keys = await redis_client.keys(f"agent_status:{organization_id}:*")
    agents_online = 0
    agents_busy = 0

    for key in agent_keys:
        status = await redis_client.hget(key, "status")
        if status == "online":
            agents_online += 1
        elif status == "busy":
            agents_busy += 1

    # Call outcomes (from Redis)
    completed_today = await redis_client.get(f"stats:{organization_id}:completed:today") or 0
    qualified_today = await redis_client.get(f"stats:{organization_id}:qualified:today") or 0

    return {
        "organization_id": organization_id,
        "active_calls": active_count,
        "agents": {
            "online": agents_online,
            "busy": agents_busy,
            "total": len(agent_keys)
        },
        "today": {
            "completed": int(completed_today),
            "qualified": int(qualified_today)
        },
        "timestamp": datetime.utcnow().isoformat()
    }
