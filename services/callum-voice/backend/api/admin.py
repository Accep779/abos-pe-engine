#!/usr/bin/env python3
"""
Admin API routes for managing customers
"""
from typing import Optional, List
from datetime import datetime, date
from fastapi import APIRouter, HTTPException, Depends, Query, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, or_

from dependencies.db import get_db
from dependencies.tenant import require_admin
from auth.jwt import get_current_user, TokenData
from models.organization import Organization, User
from models.lead import Lead
from models.call import Call

router = APIRouter()


# ==================== Request/Response Models ====================

class OrganizationResponse(BaseModel):
    id: str
    name: str
    slug: str
    plan: str
    is_active: bool
    is_verified: bool
    max_calls_per_month: int
    max_leads: int
    max_users: int
    hubspot_sync_enabled: bool
    created_at: Optional[str]
    updated_at: Optional[str]

    class Config:
        from_attributes = True


class OrganizationDetailResponse(OrganizationResponse):
    description: Optional[str] = None
    timezone: str = "UTC"
    locale: str = "en"
    currency: str = "USD"
    logo_url: Optional[str] = None
    primary_color: str = "#3B82F6"
    user_count: int = 0
    lead_count: int = 0
    call_count: int = 0
    total_calls: int = 0


class OrganizationUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    plan: Optional[str] = None
    is_active: Optional[bool] = None
    max_calls_per_month: Optional[int] = None
    max_leads: Optional[int] = None
    max_users: Optional[int] = None


class UserResponse(BaseModel):
    id: str
    email: str
    first_name: str
    last_name: str
    full_name: str
    role: str
    is_active: bool
    is_verified: bool
    is_superuser: bool
    organization_id: str
    organization_name: Optional[str] = None
    last_login_at: Optional[str]
    created_at: Optional[str]

    class Config:
        from_attributes = True


class UsageStatsResponse(BaseModel):
    total_organizations: int
    active_organizations: int
    total_users: int
    total_leads: int
    total_calls: int
    calls_this_month: int
    hot_leads: int
    avg_calls_per_org: float


class OrganizationUsageResponse(BaseModel):
    organization_id: str
    organization_name: str
    plan: str
    total_leads: int
    total_calls: int
    calls_this_month: int
    calls_remaining: int
    max_calls_per_month: int
    active_calls: int
    hot_leads: int
    conversion_rate: float


# ==================== Organizations Endpoints ====================

@router.get("/organizations", response_model=List[OrganizationResponse])
async def list_organizations(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None),
    plan: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """List all customer organizations."""
    offset = (page - 1) * limit

    # Build query
    query = select(Organization)

    # Apply filters
    if search:
        query = query.where(
            or_(
                Organization.name.ilike(f"%{search}%"),
                Organization.slug.ilike(f"%{search}%")
            )
        )
    if plan:
        query = query.where(Organization.plan == plan)
    if is_active is not None:
        query = query.where(Organization.is_active == is_active)

    # Get total count
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query)

    # Get paginated results
    query = query.order_by(Organization.created_at.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    organizations = result.scalars().all()

    return [org.to_dict() for org in organizations]


@router.get("/organizations/count")
async def get_organization_count(
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Get total organization count."""
    result = await db.execute(select(func.count(Organization.id)))
    total = result.scalar()

    result = await db.execute(
        select(func.count(Organization.id)).where(Organization.is_active == True)
    )
    active = result.scalar()

    return {"total": total, "active": active}


@router.get("/organizations/{org_id}", response_model=OrganizationDetailResponse)
async def get_organization(
    org_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Get organization details with usage stats."""
    result = await db.execute(
        select(Organization).where(Organization.id == org_id)
    )
    org = result.scalar_one_or_none()

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    # Get counts
    user_count = len(org.users.all())

    result = await db.execute(
        select(func.count(Lead.id)).where(
            and_(Lead.organization_id == org_id, Lead.deleted_at.is_(None))
        )
    )
    lead_count = result.scalar() or 0

    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(Call.organization_id == org_id, Call.deleted_at.is_(None))
        )
    )
    call_count = result.scalar() or 0

    # Get calls this month
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == org_id,
                Call.status == "completed",
                Call.created_at >= month_start
            )
        )
    )
    calls_this_month = result.scalar() or 0

    org_dict = org.to_dict()
    org_dict["user_count"] = user_count
    org_dict["lead_count"] = lead_count
    org_dict["call_count"] = call_count
    org_dict["total_calls"] = call_count  # Alias for compatibility

    return org_dict


@router.patch("/organizations/{org_id}")
async def update_organization(
    org_id: str,
    request: OrganizationUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Update organization settings."""
    result = await db.execute(
        select(Organization).where(Organization.id == org_id)
    )
    org = result.scalar_one_or_none()

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    # Update fields
    update_data = request.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(org, field, value)

    await db.commit()
    await db.refresh(org)

    return {"status": "success", "organization": org.to_dict()}


@router.delete("/organizations/{org_id}")
async def deactivate_organization(
    org_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Deactivate an organization (soft delete)."""
    result = await db.execute(
        select(Organization).where(Organization.id == org_id)
    )
    org = result.scalar_one_or_none()

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    org.is_active = False
    await db.commit()

    return {"status": "success", "message": "Organization deactivated"}


@router.post("/organizations/{org_id}/activate")
async def activate_organization(
    org_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Activate a previously deactivated organization."""
    result = await db.execute(
        select(Organization).where(Organization.id == org_id)
    )
    org = result.scalar_one_or_none()

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    org.is_active = True
    await db.commit()

    return {"status": "success", "message": "Organization activated"}


# ==================== Users Endpoints ====================

@router.get("/users", response_model=List[UserResponse])
async def list_users(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None),
    organization_id: Optional[str] = Query(None),
    is_superuser: Optional[bool] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """List all users across organizations."""
    offset = (page - 1) * limit

    query = select(User)

    if search:
        query = query.where(
            or_(
                User.email.ilike(f"%{search}%"),
                User.first_name.ilike(f"%{search}%"),
                User.last_name.ilike(f"%{search}%")
            )
        )
    if organization_id:
        query = query.where(User.organization_id == organization_id)
    if is_superuser is not None:
        query = query.where(User.is_superuser == is_superuser)

    # Get paginated results
    query = query.order_by(User.created_at.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    users = result.scalars().all()

    # Get organization names
    response = []
    for user in users:
        user_dict = user.to_dict()
        # Get org name
        org_result = await db.execute(
            select(Organization).where(Organization.id == user.organization_id)
        )
        org = org_result.scalar_one_or_none()
        user_dict["organization_name"] = org.name if org else "Unknown"
        response.append(user_dict)

    return response


@router.get("/users/count")
async def get_user_count(
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Get total user count."""
    result = await db.execute(select(func.count(User.id)))
    total = result.scalar()

    result = await db.execute(
        select(func.count(User.id)).where(User.is_superuser == True)
    )
    admins = result.scalar()

    return {"total": total, "admins": admins}


# ==================== Usage Endpoints ====================

@router.get("/usage", response_model=UsageStatsResponse)
async def get_global_usage(
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Get global usage statistics across all organizations."""
    # Organization counts
    result = await db.execute(select(func.count(Organization.id)))
    total_orgs = result.scalar() or 0

    result = await db.execute(
        select(func.count(Organization.id)).where(Organization.is_active == True)
    )
    active_orgs = result.scalar() or 0

    # User count
    result = await db.execute(select(func.count(User.id)))
    total_users = result.scalar() or 0

    # Lead count
    result = await db.execute(
        select(func.count(Lead.id)).where(Lead.deleted_at.is_(None))
    )
    total_leads = result.scalar() or 0

    # Call counts
    result = await db.execute(
        select(func.count(Call.id)).where(Call.deleted_at.is_(None))
    )
    total_calls = result.scalar() or 0

    # Calls this month
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.status == "completed",
                Call.created_at >= month_start
            )
        )
    )
    calls_this_month = result.scalar() or 0

    # Hot leads
    result = await db.execute(
        select(func.count(Lead.id)).where(
            and_(Lead.status == "hot", Lead.deleted_at.is_(None))
        )
    )
    hot_leads = result.scalar() or 0

    # Average calls per org
    avg_calls = total_calls / total_orgs if total_orgs > 0 else 0

    return {
        "total_organizations": total_orgs,
        "active_organizations": active_orgs,
        "total_users": total_users,
        "total_leads": total_leads,
        "total_calls": total_calls,
        "calls_this_month": calls_this_month,
        "hot_leads": hot_leads,
        "avg_calls_per_org": round(avg_calls, 1)
    }


@router.get("/usage/by-organization", response_model=List[OrganizationUsageResponse])
async def get_usage_by_organization(
    limit: int = Query(20, ge=1, le=100),
    sort_by: str = Query("calls", pattern="^(calls|leads|recent)$"),
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Get usage breakdown by organization."""
    from datetime import timedelta

    # Get all organizations
    result = await db.execute(select(Organization))
    orgs = result.scalars().all()

    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    today = datetime.utcnow().date()
    week_ago = today - timedelta(days=7)

    usage_data = []

    for org in orgs:
        # Lead count
        result = await db.execute(
            select(func.count(Lead.id)).where(
                and_(Lead.organization_id == org.id, Lead.deleted_at.is_(None))
            )
        )
        total_leads = result.scalar() or 0

        # Total calls
        result = await db.execute(
            select(func.count(Call.id)).where(
                and_(Call.organization_id == org.id, Call.deleted_at.is_(None))
            )
        )
        total_calls = result.scalar() or 0

        # Calls this month
        result = await db.execute(
            select(func.count(Call.id)).where(
                and_(
                    Call.organization_id == org.id,
                    Call.status == "completed",
                    Call.created_at >= month_start
                )
            )
        )
        calls_this_month = result.scalar() or 0

        # Active calls
        result = await db.execute(
            select(func.count(Call.id)).where(
                and_(
                    Call.organization_id == org.id,
                    Call.status.in_(["in_progress", "ringing"])
                )
            )
        )
        active_calls = result.scalar() or 0

        # Hot leads
        result = await db.execute(
            select(func.count(Lead.id)).where(
                and_(
                    Lead.organization_id == org.id,
                    Lead.status == "hot",
                    Lead.deleted_at.is_(None)
                )
            )
        )
        hot_leads = result.scalar() or 0

        # Conversion rate
        conversion_rate = (hot_leads / total_leads * 100) if total_leads > 0 else 0.0

        usage_data.append({
            "organization_id": org.id,
            "organization_name": org.name,
            "plan": org.plan,
            "total_leads": total_leads,
            "total_calls": total_calls,
            "calls_this_month": calls_this_month,
            "calls_remaining": max(0, org.max_calls_per_month - calls_this_month),
            "max_calls_per_month": org.max_calls_per_month,
            "active_calls": active_calls,
            "hot_leads": hot_leads,
            "conversion_rate": round(conversion_rate, 1)
        })

    # Sort
    if sort_by == "calls":
        usage_data.sort(key=lambda x: x["total_calls"], reverse=True)
    elif sort_by == "leads":
        usage_data.sort(key=lambda x: x["total_leads"], reverse=True)
    else:  # recent
        usage_data.sort(key=lambda x: x["calls_this_month"], reverse=True)

    return usage_data[:limit]


@router.get("/usage/organization/{org_id}")
async def get_organization_usage(
    org_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Get detailed usage for a specific organization."""
    # Verify org exists
    result = await db.execute(
        select(Organization).where(Organization.id == org_id)
    )
    org = result.scalar_one_or_none()

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # Lead breakdown by status
    from sqlalchemy import case
    result = await db.execute(
        select(
            Lead.status,
            func.count(Lead.id).label("count")
        ).where(
            and_(Lead.organization_id == org_id, Lead.deleted_at.is_(None))
        ).group_by(Lead.status)
    )
    lead_breakdown = {row.status: row.count for row in result}

    # Call breakdown by outcome
    result = await db.execute(
        select(
            Call.outcome,
            func.count(Call.id).label("count")
        ).where(
            and_(Lead.organization_id == org_id, Lead.deleted_at.is_(None))
        ).group_by(Call.outcome)
    )
    # This won't work due to join - simplify
    result = await db.execute(
        select(
            Call.outcome,
            func.count(Call.id).label("count")
        ).where(
            and_(Call.organization_id == org_id, Call.deleted_at.is_(None))
        ).group_by(Call.outcome)
    )
    call_outcome_breakdown = {row.outcome or "unknown": row.count for row in result}

    # Average call duration
    result = await db.execute(
        select(func.avg(Call.duration)).where(
            and_(
                Call.organization_id == org_id,
                Call.status == "completed",
                Call.deleted_at.is_(None)
            )
        )
    )
    avg_duration = result.scalar() or 0

    # Calls by day (last 30 days)
    from datetime import timedelta
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    result = await db.execute(
        select(Call).where(
            and_(
                Call.organization_id == org_id,
                Call.created_at >= thirty_days_ago
            )
        )
    )
    calls = result.scalars().all()

    calls_by_day = {}
    for call in calls:
        day = call.created_at.date().isoformat()
        calls_by_day[day] = calls_by_day.get(day, 0) + 1

    return {
        "organization_id": org_id,
        "organization_name": org.name,
        "plan": org.plan,
        "quotas": {
            "max_calls_per_month": org.max_calls_per_month,
            "max_leads": org.max_leads,
            "max_users": org.max_users
        },
        "leads": {
            "total": sum(lead_breakdown.values()),
            "by_status": lead_breakdown
        },
        "calls": {
            "total": sum(call_outcome_breakdown.values()),
            "this_month": call_outcome_breakdown.get("completed", 0),
            "by_outcome": call_outcome_breakdown,
            "avg_duration_seconds": round(avg_duration, 1)
        },
        "calls_by_day": calls_by_day
    }


# ==================== Dashboard Endpoints ====================

@router.get("/dashboard/stats")
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(require_admin)
):
    """Get summary stats for admin dashboard."""
    # Total organizations
    result = await db.execute(select(func.count(Organization.id)))
    total_orgs = result.scalar() or 0

    result = await db.execute(
        select(func.count(Organization.id)).where(Organization.is_active == True)
    )
    active_orgs = result.scalar() or 0

    # Total users
    result = await db.execute(select(func.count(User.id)))
    total_users = result.scalar() or 0

    # Total leads
    result = await db.execute(
        select(func.count(Lead.id)).where(Lead.deleted_at.is_(None))
    )
    total_leads = result.scalar() or 0

    # Total calls
    result = await db.execute(
        select(func.count(Call.id)).where(Call.deleted_at.is_(None))
    )
    total_calls = result.scalar() or 0

    # New orgs this month
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    result = await db.execute(
        select(func.count(Organization.id)).where(
            Organization.created_at >= month_start
        )
    )
    new_orgs = result.scalar() or 0

    # Calls this month
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.status == "completed",
                Call.created_at >= month_start
            )
        )
    )
    calls_this_month = result.scalar() or 0

    # Plan distribution
    result = await db.execute(
        select(Organization.plan, func.count(Organization.id)).group_by(Organization.plan)
    )
    plan_distribution = {row.plan: row.count for row in result}

    return {
        "organizations": {
            "total": total_orgs,
            "active": active_orgs,
            "new_this_month": new_orgs
        },
        "users": {
            "total": total_users
        },
        "leads": {
            "total": total_leads
        },
        "calls": {
            "total": total_calls,
            "this_month": calls_this_month
        },
        "plans": plan_distribution
    }
