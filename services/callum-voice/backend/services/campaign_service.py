#!/usr/bin/env python3
"""
Campaign Service with Real-Time Progress Tracking

Manages campaign execution and broadcasts progress updates via WebSocket.
Tracks:
- Leads processed / total
- Calls made / completed / failed
- Hot leads generated
- Meetings booked
- Estimated completion time
"""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from sqlalchemy.orm import joinedload

from models.campaign import Campaign
from models.call import Call
from models.lead import Lead
from websocket_server import broadcast_campaign_progress
from core.metrics import track_call_outcome

logger = logging.getLogger(__name__)


class CampaignService:
    """Service for managing campaigns with real-time progress tracking."""

    def __init__(self, db: AsyncSession, organization_id: str):
        self.db = db
        self.organization_id = organization_id
        self._last_broadcast: Dict[str, datetime] = {}  # campaign_id -> last broadcast time
        self._broadcast_interval = 5  # seconds between broadcasts for same campaign

    async def get_campaign(self, campaign_id: str) -> Optional[Campaign]:
        """Get a campaign by ID with organization check."""
        result = await self.db.execute(
            select(Campaign).where(
                and_(
                    Campaign.id == campaign_id,
                    Campaign.organization_id == self.organization_id
                )
            )
        )
        return result.scalar_one_or_none()

    async def start_campaign(self, campaign_id: str) -> Dict[str, Any]:
        """Start a campaign and initialize progress tracking."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"success": False, "error": "Campaign not found"}

        if campaign.status not in ["draft", "scheduled", "paused"]:
            return {"success": False, "error": f"Campaign cannot be started (status: {campaign.status})"}

        # Update status
        campaign.status = "active"
        campaign.actual_start = datetime.utcnow()

        # Reset counters if restarting
        if campaign.leads_processed > 0:
            campaign.leads_processed = 0
            campaign.calls_made = 0
            campaign.calls_completed = 0
            campaign.calls_failed = 0
            campaign.hot_leads_generated = 0
            campaign.meetings_booked = 0

        await self.db.flush()

        # Get total leads count
        result = await self.db.execute(
            select(func.count(Lead.id)).where(
                and_(
                    Lead.organization_id == self.organization_id,
                    Lead.campaign_id == campaign_id
                )
            )
        )
        total_leads = result.scalar() or 0
        campaign.total_leads = total_leads

        await self.db.flush()

        # Broadcast campaign started
        await self._broadcast_progress(campaign_id, force=True)

        logger.info(
            f"Campaign started",
            extra={
                "campaign_id": campaign_id,
                "organization_id": self.organization_id,
                "total_leads": total_leads,
            }
        )

        return {
            "success": True,
            "campaign_id": campaign_id,
            "status": "active",
            "total_leads": total_leads,
        }

    async def pause_campaign(self, campaign_id: str) -> Dict[str, Any]:
        """Pause an active campaign."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"success": False, "error": "Campaign not found"}

        if campaign.status != "active":
            return {"success": False, "error": f"Campaign is not active (status: {campaign.status})"}

        campaign.status = "paused"
        await self.db.flush()

        # Broadcast pause
        await self._broadcast_progress(campaign_id, force=True)

        logger.info(f"Campaign paused: {campaign_id}")

        return {"success": True, "campaign_id": campaign_id, "status": "paused"}

    async def resume_campaign(self, campaign_id: str) -> Dict[str, Any]:
        """Resume a paused campaign."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"success": False, "error": "Campaign not found"}

        if campaign.status != "paused":
            return {"success": False, "error": f"Campaign is not paused (status: {campaign.status})"}

        campaign.status = "active"
        await self.db.flush()

        # Broadcast resume
        await self._broadcast_progress(campaign_id, force=True)

        logger.info(f"Campaign resumed: {campaign_id}")

        return {"success": True, "campaign_id": campaign_id, "status": "active"}

    async def stop_campaign(self, campaign_id: str) -> Dict[str, Any]:
        """Stop/completed a campaign."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"success": False, "error": "Campaign not found"}

        campaign.status = "completed"
        campaign.completed_at = datetime.utcnow()
        await self.db.flush()

        # Broadcast completion
        await self._broadcast_progress(campaign_id, force=True)

        logger.info(f"Campaign completed: {campaign_id}")

        return {"success": True, "campaign_id": campaign_id, "status": "completed"}

    async def update_progress(
        self,
        campaign_id: str,
        leads_processed: Optional[int] = None,
        calls_made: Optional[int] = None,
        calls_completed: Optional[int] = None,
        calls_failed: Optional[int] = None,
        hot_leads: Optional[int] = None,
        meetings: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Update campaign progress metrics."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"success": False, "error": "Campaign not found"}

        # Update counters
        if leads_processed is not None:
            campaign.leads_processed = leads_processed
        if calls_made is not None:
            campaign.calls_made = calls_made
        if calls_completed is not None:
            campaign.calls_completed = calls_completed
        if calls_failed is not None:
            campaign.calls_failed = calls_failed
        if hot_leads is not None:
            campaign.hot_leads_generated = hot_leads
        if meetings is not None:
            campaign.meetings_booked = meetings

        await self.db.flush()

        # Broadcast progress update
        await self._broadcast_progress(campaign_id)

        return {
            "success": True,
            "campaign_id": campaign_id,
            "progress": campaign.calculate_progress(),
        }

    async def increment_counter(
        self,
        campaign_id: str,
        counter: str,
        amount: int = 1
    ) -> Dict[str, Any]:
        """Increment a campaign counter."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"success": False, "error": "Campaign not found"}

        # Map counter names to attributes
        counter_map = {
            "leads_processed": "leads_processed",
            "calls_made": "calls_made",
            "calls_completed": "calls_completed",
            "calls_failed": "calls_failed",
            "hot_leads": "hot_leads_generated",
            "meetings": "meetings_booked",
        }

        attr = counter_map.get(counter)
        if not attr:
            return {"success": False, "error": f"Unknown counter: {counter}"}

        current = getattr(campaign, attr, 0) or 0
        setattr(campaign, attr, current + amount)

        await self.db.flush()

        # Broadcast progress update
        await self._broadcast_progress(campaign_id)

        return {
            "success": True,
            "campaign_id": campaign_id,
            "counter": counter,
            "new_value": current + amount,
        }

    async def get_progress(self, campaign_id: str) -> Dict[str, Any]:
        """Get current campaign progress."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"error": "Campaign not found"}

        # Calculate derived metrics
        progress_percent = campaign.calculate_progress()

        # Estimate completion time
        estimated_completion = None
        if campaign.status == "active" and campaign.leads_processed > 0:
            elapsed = datetime.utcnow() - (campaign.actual_start or datetime.utcnow())
            leads_per_second = campaign.leads_processed / max(elapsed.total_seconds(), 1)
            remaining_leads = campaign.total_leads - campaign.leads_processed

            if leads_per_second > 0:
                seconds_remaining = remaining_leads / leads_per_second
                estimated_completion = (datetime.utcnow() + timedelta(seconds=seconds_remaining)).isoformat()

        # Calculate success rates
        total_calls = campaign.calls_completed + campaign.calls_failed
        success_rate = 0
        if total_calls > 0:
            success_rate = round((campaign.calls_completed / total_calls) * 100, 2)

        hot_lead_rate = 0
        if campaign.leads_processed > 0:
            hot_lead_rate = round((campaign.hot_leads_generated / campaign.leads_processed) * 100, 2)

        return {
            "campaign_id": campaign_id,
            "campaign_name": campaign.name,
            "status": campaign.status,
            "progress": {
                "percent": round(progress_percent, 2),
                "leads_processed": campaign.leads_processed,
                "total_leads": campaign.total_leads,
                "remaining_leads": campaign.total_leads - campaign.leads_processed,
            },
            "calls": {
                "made": campaign.calls_made,
                "completed": campaign.calls_completed,
                "failed": campaign.calls_failed,
                "success_rate": success_rate,
            },
            "outcomes": {
                "hot_leads": campaign.hot_leads_generated,
                "hot_lead_rate": hot_lead_rate,
                "meetings_booked": campaign.meetings_booked,
            },
            "timing": {
                "started_at": campaign.actual_start.isoformat() if campaign.actual_start else None,
                "estimated_completion": estimated_completion,
                "elapsed_minutes": self._get_elapsed_minutes(campaign.actual_start),
            },
        }

    async def _broadcast_progress(self, campaign_id: str, force: bool = False):
        """Broadcast campaign progress via WebSocket."""
        # Rate limit broadcasts
        now = datetime.utcnow()
        last_broadcast = self._last_broadcast.get(campaign_id)

        if not force and last_broadcast:
            seconds_since_last = (now - last_broadcast).total_seconds()
            if seconds_since_last < self._broadcast_interval:
                return

        # Get progress data
        progress = await self.get_progress(campaign_id)

        if "error" in progress:
            return

        # Broadcast
        await broadcast_campaign_progress(
            self.organization_id,
            campaign_id,
            progress
        )

        # Update last broadcast time
        self._last_broadcast[campaign_id] = now

    def _get_elapsed_minutes(self, start_time: Optional[datetime]) -> Optional[int]:
        """Calculate elapsed minutes since start."""
        if not start_time:
            return None
        elapsed = datetime.utcnow() - start_time
        return int(elapsed.total_seconds() / 60)

    async def get_all_campaigns_summary(self) -> Dict[str, Any]:
        """Get summary of all campaigns for the organization."""
        result = await self.db.execute(
            select(Campaign).where(
                Campaign.organization_id == self.organization_id
            ).order_by(Campaign.created_at.desc())
        )
        campaigns = result.scalars().all()

        summary = {
            "total_campaigns": len(campaigns),
            "by_status": {},
            "active_campaigns": [],
        }

        for campaign in campaigns:
            # Count by status
            status = campaign.status
            summary["by_status"][status] = summary["by_status"].get(status, 0) + 1

            # Include active campaigns with progress
            if status == "active":
                progress = await self.get_progress(campaign.id)
                summary["active_campaigns"].append({
                    "id": campaign.id,
                    "name": campaign.name,
                    "progress": progress.get("progress", {}),
                    "timing": progress.get("timing", {}),
                })

        return summary

    async def get_campaign_stats(self, campaign_id: str) -> Dict[str, Any]:
        """Get detailed statistics for a campaign."""
        campaign = await self.get_campaign(campaign_id)
        if not campaign:
            return {"error": "Campaign not found"}

        # Get call breakdown by outcome
        result = await self.db.execute(
            select(Call.outcome, func.count(Call.id)).where(
                and_(
                    Call.campaign_id == campaign_id,
                    Call.organization_id == self.organization_id,
                    Call.outcome.isnot(None)
                )
            ).group_by(Call.outcome)
        )
        outcomes = {outcome: count for outcome, count in result.all()}

        # Get call breakdown by status
        result = await self.db.execute(
            select(Call.status, func.count(Call.id)).where(
                and_(
                    Call.campaign_id == campaign_id,
                    Call.organization_id == self.organization_id
                )
            ).group_by(Call.status)
        )
        statuses = {status: count for status, count in result.all()}

        # Get hourly breakdown for last 24 hours
        from datetime import datetime, timedelta
        day_ago = datetime.utcnow() - timedelta(hours=24)

        result = await self.db.execute(
            select(
                func.date_trunc('hour', Call.created_at),
                func.count(Call.id)
            ).where(
                and_(
                    Call.campaign_id == campaign_id,
                    Call.organization_id == self.organization_id,
                    Call.created_at >= day_ago
                )
            ).group_by(func.date_trunc('hour', Call.created_at))
        )
        hourly_stats = [
            {"hour": hour.isoformat() if hour else None, "calls": count}
            for hour, count in result.all()
        ]

        return {
            "campaign_id": campaign_id,
            "campaign_name": campaign.name,
            "outcomes": outcomes,
            "statuses": statuses,
            "hourly_stats_last_24h": hourly_stats,
        }


class CampaignProgressTracker:
    """Helper class to track progress during campaign execution."""

    def __init__(self, campaign_service: CampaignService, campaign_id: str):
        self.service = campaign_service
        self.campaign_id = campaign_id
        self._updates: Dict[str, int] = {}

    def record_call_attempted(self):
        """Record that a call was attempted."""
        self._updates["calls_made"] = self._updates.get("calls_made", 0) + 1

    def record_call_completed(self, success: bool = True):
        """Record call completion."""
        if success:
            self._updates["calls_completed"] = self._updates.get("calls_completed", 0) + 1
        else:
            self._updates["calls_failed"] = self._updates.get("calls_failed", 0) + 1

    def record_lead_processed(self):
        """Record that a lead was processed."""
        self._updates["leads_processed"] = self._updates.get("leads_processed", 0) + 1

    def record_hot_lead(self):
        """Record a hot lead generated."""
        self._updates["hot_leads"] = self._updates.get("hot_leads", 0) + 1

    def record_meeting_booked(self):
        """Record a meeting booked."""
        self._updates["meetings"] = self._updates.get("meetings", 0) + 1

    async def flush(self):
        """Flush all recorded updates to the database."""
        for counter, amount in self._updates.items():
            await self.service.increment_counter(self.campaign_id, counter, amount)
        self._updates.clear()
