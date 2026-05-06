#!/usr/bin/env python3
"""
WebSocket API routes for real-time updates
Provides HTTP endpoints to trigger WebSocket events
"""
from typing import Optional, List
from datetime import datetime
from fastapi import APIRouter, HTTPException, status, Depends, Query, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from dependencies.db import get_db
from dependencies.tenant import require_tenant
from models.organization import Organization
from websocket_server import (
    ws_manager,
    broadcast_call_started,
    broadcast_call_ended,
    broadcast_transcript,
    broadcast_lead_qualified,
    broadcast_campaign_progress,
    broadcast_agent_status,
    redis_client
)

router = APIRouter()


class WebSocketStatsResponse(BaseModel):
    """WebSocket server statistics."""
    total_connections: int
    organizations: int
    connections_per_org: dict


class BroadcastEventRequest(BaseModel):
    """Request to broadcast an event."""
    event_type: str
    data: dict


class TranscriptSegmentRequest(BaseModel):
    """Request to broadcast a transcript segment."""
    call_id: str
    speaker: str  # "agent" or "lead"
    text: str
    confidence: Optional[float] = None


class LeadQualifiedRequest(BaseModel):
    """Request to broadcast lead qualification."""
    call_id: str
    qualification_score: int
    qualification_data: dict


class CampaignProgressRequest(BaseModel):
    """Request to broadcast campaign progress."""
    campaign_id: str
    total_leads: int
    leads_processed: int
    calls_completed: int
    hot_leads_generated: int
    progress_percentage: float


class AgentStatusRequest(BaseModel):
    """Request to broadcast agent status."""
    agent_id: str
    status: str  # "online", "offline", "busy", "error"
    details: Optional[dict] = None


@router.get("/stats", response_model=WebSocketStatsResponse)
async def get_websocket_stats(
    organization: Organization = Depends(require_tenant),
):
    """Get WebSocket server statistics."""
    stats = ws_manager.get_stats()
    return WebSocketStatsResponse(**stats)


@router.get("/connections")
async def get_connections(
    organization: Organization = Depends(require_tenant),
):
    """Get active connections for organization."""
    org_id = organization.id

    if org_id not in ws_manager.org_connections:
        return {"connections": []}

    connections = []
    for conn_id in ws_manager.org_connections[org_id]:
        conn = ws_manager.connections.get(conn_id)
        if conn:
            connections.append({
                "connection_id": conn_id,
                "user_id": conn.user_id,
                "connected_at": conn.connected_at.isoformat(),
                "last_ping": conn.last_ping.isoformat(),
                "subscriptions": list(conn.subscriptions)
            })

    return {"connections": connections}


from services.crm_tasks import process_qualified_lead, sync_call_log

# ==================== Event Handlers ====================

@router.post("/broadcast/call-started", status_code=status.HTTP_200_OK)
async def broadcast_call_started_event(
    call_id: str,
    lead_id: str,
    lead_name: str,
    organization: Organization = Depends(require_tenant),
):
    """Broadcast call started event."""
    await broadcast_call_started(
        organization.id,
        {
            "call_id": call_id,
            "lead_id": lead_id,
            "lead_name": lead_name,
            "status": "started",
            "timestamp": datetime.utcnow().isoformat()
        }
    )
    return {"status": "success", "event": "call.started"}


@router.post("/broadcast/call-ended", status_code=status.HTTP_200_OK)
async def broadcast_call_ended_event(
    call_id: str,
    lead_id: str,
    duration: int,
    background_tasks: BackgroundTasks,
    outcome: Optional[str] = None,
    organization: Organization = Depends(require_tenant),
):
    """Broadcast call ended event."""
    # Trigger WebSocket event
    await broadcast_call_ended(
        organization.id,
        {
            "call_id": call_id,
            "lead_id": lead_id,
            "duration": duration,
            "outcome": outcome,
            "status": "ended",
            "timestamp": datetime.utcnow().isoformat()
        }
    )
    
    # Trigger CRM Sync in background
    background_tasks.add_task(sync_call_log, organization.id, call_id)

    return {"status": "success", "event": "call.ended"}


@router.post("/broadcast/transcript", status_code=status.HTTP_200_OK)
async def broadcast_transcript_segment(
    request: TranscriptSegmentRequest,
    organization: Organization = Depends(require_tenant),
):
    """Broadcast a transcript segment."""
    await broadcast_transcript(
        organization.id,
        request.call_id,
        {
            "speaker": request.speaker,
            "text": request.text,
            "confidence": request.confidence,
            "timestamp": datetime.utcnow().isoformat()
        }
    )
    return {"status": "success", "event": "transcript.new"}


@router.post("/broadcast/lead-qualified", status_code=status.HTTP_200_OK)
async def broadcast_lead_qualified_event(
    request: LeadQualifiedRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
):
    """Broadcast lead qualified event."""
    # Trigger WebSocket event
    await broadcast_lead_qualified(
        organization.id,
        request.call_id,
        {
            "qualification_score": request.qualification_score,
            "qualification_data": request.qualification_data,
            "timestamp": datetime.utcnow().isoformat()
        }
    )
    
    # Trigger CRM Sync in background
    background_tasks.add_task(
        process_qualified_lead, 
        organization.id, 
        request.call_id, 
        request.qualification_data
    )

    return {"status": "success", "event": "lead.qualified"}


@router.post("/broadcast/campaign-progress", status_code=status.HTTP_200_OK)
async def broadcast_campaign_progress_event(
    request: CampaignProgressRequest,
    organization: Organization = Depends(require_tenant),
):
    """Broadcast campaign progress update."""
    await broadcast_campaign_progress(
        organization.id,
        request.campaign_id,
        {
            "total_leads": request.total_leads,
            "leads_processed": request.leads_processed,
            "calls_completed": request.calls_completed,
            "hot_leads_generated": request.hot_leads_generated,
            "progress_percentage": request.progress_percentage,
            "timestamp": datetime.utcnow().isoformat()
        }
    )
    return {"status": "success", "event": "campaign.progress"}


@router.post("/broadcast/agent-status", status_code=status.HTTP_200_OK)
async def broadcast_agent_status_event(
    request: AgentStatusRequest,
    organization: Organization = Depends(require_tenant),
):
    """Broadcast agent status update."""
    await broadcast_agent_status(
        organization.id,
        request.agent_id,
        request.status,
        request.details
    )
    return {"status": "success", "event": "agent.status"}


@router.get("/active-calls")
async def get_active_calls(
    organization: Organization = Depends(require_tenant),
):
    """Get active calls for the organization."""
    active_calls = await ws_manager.get_active_calls(organization.id)
    return {"active_calls": active_calls, "count": len(active_calls)}


@router.get("/transcript/{call_id}")
async def get_call_transcript(
    call_id: str,
    organization: Organization = Depends(require_tenant),
):
    """Get real-time transcript for a call from Redis."""
    transcript = await ws_manager.get_call_transcript(call_id)
    return {
        "call_id": call_id,
        "transcript": transcript,
        "segment_count": len(transcript)
    }


@router.get("/queue-status")
async def get_queue_status(
    organization: Organization = Depends(require_tenant),
):
    """Get call queue status."""
    org_id = organization.id

    # Get queue metrics from Redis
    queue_key = f"call_queue:{org_id}"
    queue_depth = await redis_client.llen(queue_key)
    processing = await redis_client.hlen(f"call_processing:{org_id}")

    # Get recent queue history
    history_key = f"call_queue_history:{org_id}"
    recent_history = await redis_client.lrange(history_key, 0, 99)

    return {
        "queue_depth": queue_depth,
        "processing": processing,
        "recent_history": [eval(h) for h in recent_history],  # Parse stored dicts
        "timestamp": datetime.utcnow().isoformat()
    }
