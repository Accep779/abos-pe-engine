#!/usr/bin/env python3
"""
Live Dashboard API Endpoints

Provides real-time dashboard data including:
- Active campaigns progress
- Agent status overview
- Call queue depth
- Live call statistics
- Recent activity feed
"""
from typing import Optional, List
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, desc
import redis.asyncio as redis

from dependencies.db import get_db, get_redis
from dependencies.tenant import require_tenant as get_current_organization
from models.organization import Organization
from models.campaign import Campaign
from models.call import Call
from models.lead import Lead
from services.campaign_service import CampaignService, CampaignProgressTracker
from services.agent_status_service import AgentStatusService, get_agent_status_service, AgentStatus
from services.call_queue_service import CallQueueService, get_call_queue_service

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


# ==================== Response Models ====================

class ActiveCampaignSummary(BaseModel):
    """Active campaign summary for dashboard."""
    id: str
    name: str
    status: str
    progress_percent: float
    leads_processed: int
    total_leads: int
    calls_made: int
    calls_completed: int
    hot_leads: int
    meetings_booked: int
    estimated_completion: Optional[str]
    elapsed_minutes: Optional[int]


class AgentStatusSummary(BaseModel):
    """Agent status summary for dashboard."""
    agent_id: str
    status: str
    current_call_id: Optional[str]
    calls_handled_today: int
    last_heartbeat: Optional[str]


class QueueStatusSummary(BaseModel):
    """Call queue status summary."""
    immediate_queue_depth: int
    scheduled_queue_depth: int
    total_pending: int
    active_calls: int
    upcoming_scheduled: int
    avg_wait_time_seconds: int


class LiveCallSummary(BaseModel):
    """Live call summary for dashboard."""
    call_id: str
    lead_name: Optional[str]
    lead_phone: Optional[str]
    agent_id: Optional[str]
    status: str
    duration_seconds: int
    campaign_name: Optional[str]
    started_at: str


class ActivityEvent(BaseModel):
    """Dashboard activity event."""
    timestamp: str
    event_type: str  # call_started, call_ended, lead_qualified, meeting_booked, etc.
    description: str
    campaign_id: Optional[str]
    campaign_name: Optional[str]
    lead_id: Optional[str]
    lead_name: Optional[str]
    call_id: Optional[str]
    metadata: dict


class DashboardOverviewResponse(BaseModel):
    """Complete dashboard overview response."""
    organization_id: str
    timestamp: str
    active_campaigns: List[ActiveCampaignSummary]
    agent_status: List[AgentStatusSummary]
    queue_status: QueueStatusSummary
    live_calls: List[LiveCallSummary]
    today_stats: dict


class CampaignProgressResponse(BaseModel):
    """Campaign progress response."""
    campaign_id: str
    campaign_name: str
    status: str
    progress: dict
    calls: dict
    outcomes: dict
    timing: dict


# ==================== Endpoints ====================

@router.get("/overview", response_model=DashboardOverviewResponse)
async def get_dashboard_overview(
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Get complete dashboard overview.

    Returns:
        - Active campaigns with progress
        - Agent status summary
        - Queue depth
        - Live calls
        - Today's statistics
    """
    now = datetime.utcnow()

    # Get active campaigns
    campaign_service = CampaignService(db, organization.id)
    campaigns_summary = await campaign_service.get_all_campaigns_summary()

    active_campaigns = []
    for campaign_data in campaigns_summary.get("active_campaigns", []):
        campaign_id = campaign_data["id"]
        # Get full progress
        progress = await campaign_service.get_progress(campaign_id)

        active_campaigns.append(ActiveCampaignSummary(
            id=campaign_id,
            name=campaign_data.get("name", "Unknown"),
            status=progress.get("status", "unknown"),
            progress_percent=progress.get("progress", {}).get("percent", 0),
            leads_processed=progress.get("progress", {}).get("leads_processed", 0),
            total_leads=progress.get("progress", {}).get("total_leads", 0),
            calls_made=progress.get("calls", {}).get("made", 0),
            calls_completed=progress.get("calls", {}).get("completed", 0),
            hot_leads=progress.get("outcomes", {}).get("hot_leads", 0),
            meetings_booked=progress.get("outcomes", {}).get("meetings_booked", 0),
            estimated_completion=progress.get("timing", {}).get("estimated_completion"),
            elapsed_minutes=progress.get("timing", {}).get("elapsed_minutes"),
        ))

    # Get agent status
    agent_service = await get_agent_status_service(db, redis_client)
    agents = await agent_service.get_all_agents(organization.id, include_offline=False)

    agent_status_list = [
        AgentStatusSummary(
            agent_id=agent["agent_id"],
            status=agent["status"],
            current_call_id=agent.get("current_call_id"),
            calls_handled_today=agent["calls_handled_today"],
            last_heartbeat=agent.get("last_heartbeat"),
        )
        for agent in agents
    ]

    # Get queue status
    queue_service = await get_call_queue_service(db, redis_client)
    queue_status_data = await queue_service.get_queue_status(organization.id)

    queue_status = QueueStatusSummary(
        immediate_queue_depth=queue_status_data["queue_depth"].get("immediate", 0),
        scheduled_queue_depth=queue_status_data["queue_depth"].get("scheduled", 0),
        total_pending=queue_status_data["queue_depth"].get("total", 0),
        active_calls=queue_status_data["active_calls"].get("total", 0),
        upcoming_scheduled=queue_status_data.get("upcoming_scheduled", 0),
        avg_wait_time_seconds=0,  # Would need more detailed calculation
    )

    # Get live calls
    result = await db.execute(
        select(Call, Campaign.name.label("campaign_name"), Lead)
        .outerjoin(Campaign, Call.campaign_id == Campaign.id)
        .outerjoin(Lead, Call.lead_id == Lead.id)
        .where(
            and_(
                Call.organization_id == organization.id,
                Call.status.in_(["in_progress", "ringing"])
            )
        )
        .order_by(desc(Call.started_at))
    )

    live_calls = []
    for call, campaign_name, lead in result.all():
        duration = 0
        if call.started_at:
            duration = int((now - call.started_at).total_seconds())

        live_calls.append(LiveCallSummary(
            call_id=call.id,
            lead_name=lead.name if lead else None,
            lead_phone=lead.phone if lead else call.to_number,
            agent_id=call.provider_metadata.get("agent_id") if call.provider_metadata else None,
            status=call.status,
            duration_seconds=duration,
            campaign_name=campaign_name,
            started_at=call.started_at.isoformat() if call.started_at else now.isoformat(),
        ))

    # Get today's stats
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    result = await db.execute(
        select(
            func.count(Call.id).label("total_calls"),
            func.sum(Call.duration).label("total_duration"),
            func.sum(func.cast(Call.qualification_complete, sqlalchemy.Integer)).label("qualified_count"),
            func.sum(func.cast(Call.meeting_booked, sqlalchemy.Integer)).label("meetings_count"),
        ).where(
            and_(
                Call.organization_id == organization.id,
                Call.created_at >= today_start
            )
        )
    )
    stats = result.one()

    today_stats = {
        "calls_today": stats.total_calls or 0,
        "total_duration_minutes": (stats.total_duration or 0) // 60,
        "qualified_leads": stats.qualified_count or 0,
        "meetings_booked": stats.meetings_count or 0,
        "avg_call_duration_seconds": (stats.total_duration or 0) // max(stats.total_calls or 1, 1),
    }

    return DashboardOverviewResponse(
        organization_id=organization.id,
        timestamp=now.isoformat(),
        active_campaigns=active_campaigns,
        agent_status=agent_status_list,
        queue_status=queue_status,
        live_calls=live_calls,
        today_stats=today_stats,
    )


@router.get("/campaigns/{campaign_id}/progress", response_model=CampaignProgressResponse)
async def get_campaign_progress(
    campaign_id: str,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get detailed progress for a specific campaign.

    Returns campaign progress, call statistics, outcomes, and timing info.
    """
    campaign_service = CampaignService(db, organization.id)
    progress = await campaign_service.get_progress(campaign_id)

    if "error" in progress:
        raise HTTPException(status_code=404, detail=progress["error"])

    return CampaignProgressResponse(
        campaign_id=progress["campaign_id"],
        campaign_name=progress["campaign_name"],
        status=progress["status"],
        progress=progress["progress"],
        calls=progress["calls"],
        outcomes=progress["outcomes"],
        timing=progress["timing"],
    )


@router.get("/agents/status")
async def get_agents_dashboard(
    include_offline: bool = Query(False),
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Get agent status for dashboard.

    Returns all agents with their current status and metrics.
    """
    agent_service = await get_agent_status_service(db, redis_client)
    agents = await agent_service.get_all_agents(organization.id, include_offline)

    # Get summary
    summary = await agent_service.get_organization_summary(organization.id)

    return {
        "agents": agents,
        "summary": summary,
    }


@router.get("/queue/status")
async def get_queue_dashboard(
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Get call queue status for dashboard.

    Returns queue depth, active calls, and retry statistics.
    """
    queue_service = await get_call_queue_service(db, redis_client)
    status = await queue_service.get_queue_status(organization.id)

    return status


@router.get("/activity")
async def get_recent_activity(
    limit: int = Query(20, ge=1, le=100),
    event_types: Optional[List[str]] = Query(None),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get recent activity feed for dashboard.

    Returns recent calls, lead qualifications, meetings booked, etc.
    """
    # Get recent calls with outcomes
    result = await db.execute(
        select(Call, Campaign.name.label("campaign_name"), Lead)
        .outerjoin(Campaign, Call.campaign_id == Campaign.id)
        .outerjoin(Lead, Call.lead_id == Lead.id)
        .where(
            and_(
                Call.organization_id == organization.id,
                Call.ended_at.isnot(None)
            )
        )
        .order_by(desc(Call.ended_at))
        .limit(limit)
    )

    activities = []
    for call, campaign_name, lead in result.all():
        # Determine event type
        if call.meeting_booked:
            event_type = "meeting_booked"
            description = f"Meeting booked with {lead.name if lead else 'lead'}"
        elif call.qualification_complete and call.qualification_score >= 70:
            event_type = "lead_qualified"
            description = f"Lead {lead.name if lead else 'unknown'} qualified (score: {call.qualification_score})"
        elif call.outcome == "qualified":
            event_type = "call_completed"
            description = f"Call completed - lead qualified"
        elif call.outcome == "not_interested":
            event_type = "call_completed"
            description = f"Call completed - not interested"
        else:
            event_type = "call_completed"
            description = f"Call completed ({call.duration}s)"

        activities.append({
            "timestamp": call.ended_at.isoformat() if call.ended_at else call.updated_at.isoformat(),
            "event_type": event_type,
            "description": description,
            "campaign_id": call.campaign_id,
            "campaign_name": campaign_name,
            "lead_id": call.lead_id,
            "lead_name": lead.name if lead else None,
            "call_id": call.id,
            "metadata": {
                "duration": call.duration,
                "outcome": call.outcome,
                "qualification_score": call.qualification_score,
            }
        })

    return {
        "activities": activities,
        "total_count": len(activities),
    }


@router.get("/metrics/realtime")
async def get_realtime_metrics(
    organization: Organization = Depends(get_current_organization),
    redis_client: redis.Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db)
):
    """
    Get real-time performance metrics.

    Returns current performance metrics for the organization.
    """
    now = datetime.utcnow()
    five_minutes_ago = now - timedelta(minutes=5)

    # Calls in last 5 minutes
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.created_at >= five_minutes_ago
            )
        )
    )
    calls_last_5m = result.scalar() or 0

    # Active calls
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.status.in_(["in_progress", "ringing"])
            )
        )
    )
    active_calls = result.scalar() or 0

    # Get queue status
    queue_service = await get_call_queue_service(db, redis_client)
    queue_status = await queue_service.get_queue_status(organization.id)

    # Get agent summary
    agent_service = await get_agent_status_service(db, redis_client)
    agent_summary = await agent_service.get_organization_summary(organization.id)

    return {
        "timestamp": now.isoformat(),
        "calls_per_minute": calls_last_5m / 5,
        "active_calls": active_calls,
        "queue_depth": queue_status["queue_depth"]["total"],
        "available_agents": agent_summary["available_agents"],
        "busy_agents": len(agent_summary["busy_agents"]),
        "total_agents": agent_summary["total_agents"],
    }


# Import HTTPException at the top
from fastapi import HTTPException
import sqlalchemy

