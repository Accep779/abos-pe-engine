#!/usr/bin/env python3
"""
Usage and Billing API Endpoints

Provides endpoints for:
- Current usage statistics
- Usage history
- Quota checks
- Cost estimates
- Real-time quota enforcement
"""
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from dependencies.db import get_db
from dependencies.tenant import require_tenant as get_current_organization
from models.organization import Organization
from services.usage_service import UsageService, UsageTracker

router = APIRouter(prefix="/usage", tags=["Usage & Billing"])


# ==================== Request/Response Models ====================

class UsageResponse(BaseModel):
    """Current usage response."""
    organization_id: str
    period: str
    start_date: str
    end_date: str
    calls: dict
    leads: dict
    quotas: dict
    utilization: dict


class QuotaCheckResponse(BaseModel):
    """Quota check response."""
    resource_type: str
    allowed: bool
    current: int
    limit: int
    remaining: int
    requested: int


class CostEstimateRequest(BaseModel):
    """Cost estimate request."""
    estimated_calls: int
    avg_call_duration_minutes: float = 5.0
    ai_model: str = "gpt-4o-mini"


class CostEstimateResponse(BaseModel):
    """Cost estimate response."""
    estimated_calls: int
    avg_duration_minutes: float
    telecom_cost: float
    ai_cost: float
    total_estimated_cost: float


# ==================== Endpoints ====================

@router.get("/current", response_model=UsageResponse)
async def get_current_usage(
    period: str = Query("current_month", pattern="^(current_month|previous_month|current_day)$"),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get current usage statistics for the organization.

    Returns call and lead usage with quota utilization percentages.
    """
    service = UsageService(db, organization.id)
    usage = await service.get_current_usage(period)
    return UsageResponse(**usage)


@router.get("/quota/{resource_type}", response_model=QuotaCheckResponse)
async def check_quota(
    resource_type: str,
    amount: int = Query(1, ge=1, description="Amount to check against quota"),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Check if the organization has quota available for a resource.

    - **resource_type**: calls or leads
    - **amount**: Number of resources to check

    Returns quota status and remaining allowance.
    """
    if resource_type not in ["calls", "leads"]:
        raise HTTPException(status_code=400, detail="Invalid resource type. Must be 'calls' or 'leads'")

    service = UsageService(db, organization.id)
    result = await service.check_quota(resource_type, amount)

    return QuotaCheckResponse(
        resource_type=resource_type,
        allowed=result["allowed"],
        current=result["current"],
        limit=result["limit"],
        remaining=result["remaining"],
        requested=result["requested"],
    )


@router.post("/estimate", response_model=CostEstimateResponse)
async def estimate_costs(
    request: CostEstimateRequest,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get a cost estimate for planned usage.

    Useful for budgeting campaigns and forecasting costs.
    """
    service = UsageService(db, organization.id)
    estimate = await service.get_cost_estimate(
        estimated_calls=request.estimated_calls,
        avg_call_duration_minutes=request.avg_call_duration_minutes,
        ai_model=request.ai_model
    )
    return CostEstimateResponse(**estimate)


@router.get("/history")
async def get_usage_history(
    start_date: Optional[date] = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="End date (YYYY-MM-DD)"),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get usage history over time.

    Returns daily usage statistics for the specified date range.
    """
    # Default to last 30 days
    if not end_date:
        end_date = date.today()
    if not start_date:
        start_date = end_date - timedelta(days=30)

    # This would query a usage_history table in production
    # For now, return aggregated data
    service = UsageService(db, organization.id)

    # Generate daily breakdown (simplified)
    days = []
    current = start_date
    while current <= end_date:
        days.append({
            "date": current.isoformat(),
            "calls": 0,  # Would be actual count from DB
            "leads": 0,
            "cost_usd": 0.0,
        })
        current += timedelta(days=1)

    return {
        "organization_id": organization.id,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_days": len(days),
        "daily_breakdown": days,
        "note": "Historical tracking coming soon - storing daily aggregates in usage_history table"
    }


@router.get("/breakdown/calls")
async def get_call_usage_breakdown(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    group_by: str = Query("day", pattern="^(day|week|month|outcome|status)$"),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get detailed call usage breakdown.

    Group calls by day, week, month, outcome, or status.
    """
    from sqlalchemy import select, func, and_
    from models.call import Call

    # Default dates
    if not end_date:
        end_date = date.today()
    if not start_date:
        start_date = end_date - timedelta(days=30)

    start_datetime = datetime.combine(start_date, datetime.min.time())
    end_datetime = datetime.combine(end_date, datetime.max.time())

    # Query calls in period
    result = await db.execute(
        select(Call).where(
            and_(
                Call.organization_id == organization.id,
                Call.created_at >= start_datetime,
                Call.created_at <= end_datetime
            )
        )
    )
    calls = result.scalars().all()

    # Group data
    if group_by == "outcome":
        breakdown = {}
        for call in calls:
            outcome = call.outcome or "unknown"
            if outcome not in breakdown:
                breakdown[outcome] = {"count": 0, "duration_seconds": 0}
            breakdown[outcome]["count"] += 1
            breakdown[outcome]["duration_seconds"] += call.duration or 0

    elif group_by == "status":
        breakdown = {}
        for call in calls:
            status = call.status
            if status not in breakdown:
                breakdown[status] = {"count": 0, "duration_seconds": 0}
            breakdown[status]["count"] += 1
            breakdown[status]["duration_seconds"] += call.duration or 0

    else:  # day, week, month
        breakdown = {}
        for call in calls:
            call_date = call.created_at.date().isoformat()
            if call_date not in breakdown:
                breakdown[call_date] = {"count": 0, "duration_seconds": 0}
            breakdown[call_date]["count"] += 1
            breakdown[call_date]["duration_seconds"] += call.duration or 0

    return {
        "organization_id": organization.id,
        "group_by": group_by,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_calls": len(calls),
        "breakdown": breakdown
    }


@router.get("/breakdown/costs")
async def get_cost_breakdown(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get cost breakdown by category.

    Shows AI costs, telecom costs, and storage costs separately.
    """
    # Default dates
    if not end_date:
        end_date = date.today()
    if not start_date:
        start_date = end_date - timedelta(days=30)

    from sqlalchemy import select, func, and_
    from models.call import Call

    start_datetime = datetime.combine(start_date, datetime.min.time())
    end_datetime = datetime.combine(end_date, datetime.max.time())

    # Get calls in period
    result = await db.execute(
        select(Call).where(
            and_(
                Call.organization_id == organization.id,
                Call.created_at >= start_datetime,
                Call.created_at <= end_datetime,
                Call.cost_cents > 0
            )
        )
    )
    calls = result.scalars().all()

    # Aggregate costs
    total_ai_cost = sum(call.ai_cost_cents or 0 for call in calls) / 100
    total_telecom_cost = sum(call.telecom_cost_cents or 0 for call in calls) / 100
    total_cost = sum(call.cost_cents or 0 for call in calls) / 100

    return {
        "organization_id": organization.id,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "currency": "USD",
        "total_cost": round(total_cost, 2),
        "breakdown": {
            "ai_services": round(total_ai_cost, 2),
            "telecom": round(total_telecom_cost, 2),
            "storage": 0.0,  # Would be calculated from recordings
            "other": round(total_cost - total_ai_cost - total_telecom_cost, 2),
        },
        "calls_with_costs": len(calls),
    }


@router.get("/realtime")
async def get_realtime_usage(
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """
    Get real-time usage metrics.

    Returns current active calls and current period usage.
    Useful for live dashboard updates.
    """
    from sqlalchemy import select, func, and_
    from models.call import Call
    from models.lead import Lead

    today = date.today()
    start_of_month = today.replace(day=1)
    start_datetime = datetime.combine(start_of_month, datetime.min.time())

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

    # Today's calls
    today_start = datetime.combine(today, datetime.min.time())
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.created_at >= today_start
            )
        )
    )
    today_calls = result.scalar() or 0

    # Month calls
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.created_at >= start_datetime
            )
        )
    )
    month_calls = result.scalar() or 0

    # Total leads
    result = await db.execute(
        select(func.count(Lead.id)).where(
            Lead.organization_id == organization.id
        )
    )
    total_leads = result.scalar() or 0

    # Quota utilization
    calls_percent = round((month_calls / organization.max_calls_per_month) * 100, 2)
    leads_percent = round((total_leads / organization.max_leads) * 100, 2)

    return {
        "organization_id": organization.id,
        "timestamp": datetime.utcnow().isoformat(),
        "active_calls": active_calls,
        "today_calls": today_calls,
        "month_calls": month_calls,
        "total_leads": total_leads,
        "quotas": {
            "calls_limit": organization.max_calls_per_month,
            "leads_limit": organization.max_leads,
        },
        "utilization": {
            "calls_percent": calls_percent,
            "leads_percent": leads_percent,
            "calls_remaining": organization.max_calls_per_month - month_calls,
            "leads_remaining": organization.max_leads - total_leads,
        }
    }
