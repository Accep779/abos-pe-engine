#!/usr/bin/env python3
"""
Per-Tenant Usage Tracking Service

Tracks usage metrics for billing and quota enforcement:
- API calls (by endpoint)
- AI costs (tokens, model usage)
- Telecom costs (call minutes, SMS)
- Storage usage (recordings, transcripts)
- CRM sync operations

Aggregates daily and provides real-time quota checks.
"""
import json
import logging
from datetime import datetime, date, timedelta
from typing import Dict, Any, Optional, List
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_
from sqlalchemy.dialects.postgresql import insert

from models.organization import Organization
from models.call import Call
from models.lead import Lead
from models.campaign import Campaign
from core.metrics import (
    track_ai_tokens,
    track_cost,
    tenant_calls_active,
    tenant_leads_total,
)

logger = logging.getLogger(__name__)


class UsageService:
    """Service for tracking per-tenant usage for billing."""

    # Pricing constants (would come from config in production)
    PRICING = {
        "ai": {
            "gpt-4o-mini": {"prompt": 0.000_150, "completion": 0.000_600},  # per 1K tokens
            "gpt-4o": {"prompt": 0.002_500, "completion": 0.010_000},
            "claude-3-haiku": {"prompt": 0.000_250, "completion": 0.001_250},
        },
        "telecom": {
            "twilio": {
                "outbound_per_minute": 0.013,  # $0.013/minute
                "recording_per_minute": 0.005,
            }
        },
        "storage": {
            "per_gb_month": 0.023  # S3 standard
        }
    }

    def __init__(self, db: AsyncSession, organization_id: str):
        self.db = db
        self.organization_id = organization_id
        self._cache: Dict[str, Any] = {}

    async def track_api_call(
        self,
        endpoint: str,
        method: str,
        status_code: int,
        duration_ms: float,
        request_size_bytes: int = 0,
        response_size_bytes: int = 0
    ) -> None:
        """Track an API call for billing/metrics."""
        # This is already tracked by the metrics middleware
        # Here we could add to a usage log for detailed billing
        logger.debug(
            f"API call tracked",
            extra={
                "organization_id": self.organization_id,
                "endpoint": endpoint,
                "method": method,
                "status_code": status_code,
                "duration_ms": duration_ms,
            }
        )

    async def track_ai_usage(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        call_id: Optional[str] = None
    ) -> Dict[str, float]:
        """Track AI usage and calculate cost."""
        # Get pricing for model
        model_pricing = self.PRICING["ai"].get(model, self.PRICING["ai"]["gpt-4o-mini"])

        # Calculate cost
        prompt_cost = (prompt_tokens / 1000) * model_pricing["prompt"]
        completion_cost = (completion_tokens / 1000) * model_pricing["completion"]
        total_cost = prompt_cost + completion_cost

        # Track in Prometheus
        track_ai_tokens(model, prompt_tokens, completion_tokens, self.organization_id)
        track_cost("ai", total_cost, self.organization_id)

        # Store usage record (would be a table in production)
        logger.info(
            f"AI usage tracked",
            extra={
                "organization_id": self.organization_id,
                "call_id": call_id,
                "model": model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "cost_usd": round(total_cost, 6),
            }
        )

        return {
            "prompt_cost": round(prompt_cost, 6),
            "completion_cost": round(completion_cost, 6),
            "total_cost": round(total_cost, 6),
        }

    async def track_call_costs(
        self,
        call_id: str,
        duration_seconds: int,
        has_recording: bool = False,
        recording_duration_seconds: Optional[int] = None
    ) -> Dict[str, float]:
        """Track telecom costs for a call."""
        telecom_pricing = self.PRICING["telecom"]["twilio"]

        # Calculate call cost
        call_minutes = duration_seconds / 60
        call_cost = call_minutes * telecom_pricing["outbound_per_minute"]

        # Calculate recording cost
        recording_cost = 0.0
        if has_recording and recording_duration_seconds:
            recording_minutes = recording_duration_seconds / 60
            recording_cost = recording_minutes * telecom_pricing["recording_per_minute"]

        total_telecom_cost = call_cost + recording_cost

        # Track in Prometheus
        track_cost("telecom", total_telecom_cost, self.organization_id)

        logger.info(
            f"Call costs tracked",
            extra={
                "organization_id": self.organization_id,
                "call_id": call_id,
                "duration_seconds": duration_seconds,
                "call_cost": round(call_cost, 4),
                "recording_cost": round(recording_cost, 4),
                "total_telecom_cost": round(total_telecom_cost, 4),
            }
        )

        return {
            "call_cost": round(call_cost, 4),
            "recording_cost": round(recording_cost, 4),
            "total_telecom_cost": round(total_telecom_cost, 4),
        }

    async def track_crm_sync(
        self,
        crm_type: str,
        operation: str,  # sync_lead, sync_call, sync_deal
        records_count: int = 1,
        success: bool = True
    ) -> None:
        """Track CRM sync operations."""
        # This would track API calls to CRM systems
        # Some CRMs charge per API call

        status = "success" if success else "failed"

        logger.info(
            f"CRM sync tracked",
            extra={
                "organization_id": self.organization_id,
                "crm_type": crm_type,
                "operation": operation,
                "records_count": records_count,
                "status": status,
            }
        )

    async def get_current_usage(self, period: str = "current_month") -> Dict[str, Any]:
        """Get current usage for the organization."""
        # Calculate period dates
        today = date.today()

        if period == "current_month":
            start_date = today.replace(day=1)
            end_date = today
        elif period == "previous_month":
            if today.month == 1:
                start_date = today.replace(year=today.year - 1, month=12, day=1)
            else:
                start_date = today.replace(month=today.month - 1, day=1)
            # End of previous month
            end_date = today.replace(day=1) - timedelta(days=1)
        elif period == "current_day":
            start_date = today
            end_date = today
        else:
            start_date = today.replace(day=1)
            end_date = today

        # Get call stats
        call_stats = await self._get_call_stats(start_date, end_date)

        # Get lead stats
        lead_stats = await self._get_lead_stats()

        # Get organization for quotas
        result = await self.db.execute(
            select(Organization).where(Organization.id == self.organization_id)
        )
        org = result.scalar_one_or_none()

        return {
            "organization_id": self.organization_id,
            "period": period,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "calls": call_stats,
            "leads": lead_stats,
            "quotas": {
                "max_calls_per_month": org.max_calls_per_month if org else 1000,
                "max_leads": org.max_leads if org else 5000,
            },
            "utilization": {
                "calls_percent": round(
                    (call_stats["total_calls"] / (org.max_calls_per_month if org else 1000)) * 100, 2
                ) if org else 0,
                "leads_percent": round(
                    (lead_stats["total_leads"] / (org.max_leads if org else 5000)) * 100, 2
                ) if org else 0,
            }
        }

    async def _get_call_stats(self, start_date: date, end_date: date) -> Dict[str, Any]:
        """Get call statistics for the period."""
        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(end_date, datetime.max.time())

        # Total calls
        result = await self.db.execute(
            select(func.count(Call.id)).where(
                and_(
                    Call.organization_id == self.organization_id,
                    Call.created_at >= start_datetime,
                    Call.created_at <= end_datetime
                )
            )
        )
        total_calls = result.scalar() or 0

        # Calls by status
        result = await self.db.execute(
            select(Call.status, func.count(Call.id)).where(
                and_(
                    Call.organization_id == self.organization_id,
                    Call.created_at >= start_datetime,
                    Call.created_at <= end_datetime
                )
            ).group_by(Call.status)
        )
        calls_by_status = {status: count for status, count in result.all()}

        # Total duration
        result = await self.db.execute(
            select(func.sum(Call.duration)).where(
                and_(
                    Call.organization_id == self.organization_id,
                    Call.created_at >= start_datetime,
                    Call.created_at <= end_datetime
                )
            )
        )
        total_duration = result.scalar() or 0

        # Outcomes
        result = await self.db.execute(
            select(Call.outcome, func.count(Call.id)).where(
                and_(
                    Call.organization_id == self.organization_id,
                    Call.created_at >= start_datetime,
                    Call.created_at <= end_datetime,
                    Call.outcome.isnot(None)
                )
            ).group_by(Call.outcome)
        )
        outcomes = {outcome: count for outcome, count in result.all()}

        # Average duration
        avg_duration = 0
        if total_calls > 0:
            avg_duration = total_duration / total_calls

        return {
            "total_calls": total_calls,
            "by_status": calls_by_status,
            "total_duration_seconds": total_duration,
            "total_duration_minutes": round(total_duration / 60, 2),
            "average_duration_seconds": round(avg_duration, 2),
            "outcomes": outcomes,
        }

    async def _get_lead_stats(self) -> Dict[str, Any]:
        """Get lead statistics."""
        # Total leads
        result = await self.db.execute(
            select(func.count(Lead.id)).where(
                Lead.organization_id == self.organization_id
            )
        )
        total_leads = result.scalar() or 0

        # Leads by status
        result = await self.db.execute(
            select(Lead.status, func.count(Lead.id)).where(
                Lead.organization_id == self.organization_id
            ).group_by(Lead.status)
        )
        leads_by_status = {status: count for status, count in result.all()}

        # Leads by temperature
        result = await self.db.execute(
            select(Lead.temperature, func.count(Lead.id)).where(
                Lead.organization_id == self.organization_id
            ).group_by(Lead.temperature)
        )
        leads_by_temperature = {temp: count for temp, count in result.all()}

        # New leads this month
        today = date.today()
        start_of_month = today.replace(day=1)
        result = await self.db.execute(
            select(func.count(Lead.id)).where(
                and_(
                    Lead.organization_id == self.organization_id,
                    Lead.created_at >= datetime.combine(start_of_month, datetime.min.time())
                )
            )
        )
        new_leads_this_month = result.scalar() or 0

        return {
            "total_leads": total_leads,
            "by_status": leads_by_status,
            "by_temperature": leads_by_temperature,
            "new_this_month": new_leads_this_month,
        }

    async def check_quota(self, resource_type: str, amount: int = 1) -> Dict[str, Any]:
        """Check if organization has quota available."""
        result = await self.db.execute(
            select(Organization).where(Organization.id == self.organization_id)
        )
        org = result.scalar_one_or_none()

        if not org:
            return {"allowed": False, "reason": "Organization not found"}

        if resource_type == "calls":
            # Get current month calls
            today = date.today()
            start_of_month = today.replace(day=1)

            result = await self.db.execute(
                select(func.count(Call.id)).where(
                    and_(
                        Call.organization_id == self.organization_id,
                        Call.created_at >= datetime.combine(start_of_month, datetime.min.time())
                    )
                )
            )
            current_calls = result.scalar() or 0

            allowed = (current_calls + amount) <= org.max_calls_per_month
            remaining = org.max_calls_per_month - current_calls

            return {
                "allowed": allowed,
                "current": current_calls,
                "limit": org.max_calls_per_month,
                "remaining": remaining,
                "requested": amount,
            }

        elif resource_type == "leads":
            # Get current leads
            result = await self.db.execute(
                select(func.count(Lead.id)).where(
                    Lead.organization_id == self.organization_id
                )
            )
            current_leads = result.scalar() or 0

            allowed = (current_leads + amount) <= org.max_leads
            remaining = org.max_leads - current_leads

            return {
                "allowed": allowed,
                "current": current_leads,
                "limit": org.max_leads,
                "remaining": remaining,
                "requested": amount,
            }

        return {"allowed": True}

    async def get_cost_estimate(
        self,
        estimated_calls: int,
        avg_call_duration_minutes: float = 5.0,
        ai_model: str = "gpt-4o-mini"
    ) -> Dict[str, float]:
        """Get a cost estimate for planned usage."""
        telecom_pricing = self.PRICING["telecom"]["twilio"]
        ai_pricing = self.PRICING["ai"].get(ai_model, self.PRICING["ai"]["gpt-4o-mini"])

        # Telecom costs
        total_minutes = estimated_calls * avg_call_duration_minutes
        call_cost = total_minutes * telecom_pricing["outbound_per_minute"]
        recording_cost = total_minutes * telecom_pricing["recording_per_minute"]

        # AI costs (estimate 500 tokens per minute average)
        estimated_tokens_per_call = int(avg_call_duration_minutes * 500)
        ai_cost_per_call = (estimated_tokens_per_call / 1000) * (
            ai_pricing["prompt"] + ai_pricing["completion"]
        )
        total_ai_cost = ai_cost_per_call * estimated_calls

        return {
            "estimated_calls": estimated_calls,
            "avg_duration_minutes": avg_call_duration_minutes,
            "telecom_cost": round(call_cost + recording_cost, 2),
            "ai_cost": round(total_ai_cost, 2),
            "total_estimated_cost": round(call_cost + recording_cost + total_ai_cost, 2),
        }

    async def update_gauges(self) -> None:
        """Update Prometheus gauges with current tenant stats."""
        # Get current counts
        result = await self.db.execute(
            select(func.count(Lead.id)).where(
                Lead.organization_id == self.organization_id
            )
        )
        lead_count = result.scalar() or 0

        result = await self.db.execute(
            select(func.count(Call.id)).where(
                and_(
                    Call.organization_id == self.organization_id,
                    Call.status.in_(["in_progress", "ringing"])
                )
            )
        )
        active_calls = result.scalar() or 0

        # Update Prometheus gauges
        tenant_leads_total.labels(tenant_id=self.organization_id).set(lead_count)
        tenant_calls_active.labels(tenant_id=self.organization_id).set(active_calls)


class UsageTracker:
    """Helper class for tracking usage in API endpoints."""

    def __init__(self, db: AsyncSession, organization_id: str):
        self.service = UsageService(db, organization_id)
        self._start_time: Optional[datetime] = None

    async def __aenter__(self):
        """Start tracking."""
        self._start_time = datetime.utcnow()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """End tracking and record metrics."""
        if self._start_time:
            duration = (datetime.utcnow() - self._start_time).total_seconds()
            # Record duration metric

    async def track_ai(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        call_id: Optional[str] = None
    ) -> Dict[str, float]:
        """Track AI usage."""
        return await self.service.track_ai_usage(
            model, prompt_tokens, completion_tokens, call_id
        )

    async def track_call(
        self,
        call_id: str,
        duration_seconds: int,
        has_recording: bool = False,
        recording_duration: Optional[int] = None
    ) -> Dict[str, float]:
        """Track call costs."""
        return await self.service.track_call_costs(
            call_id, duration_seconds, has_recording, recording_duration
        )
