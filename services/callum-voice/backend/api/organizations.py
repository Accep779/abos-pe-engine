#!/usr/bin/env python3
"""
Organization API routes
"""
from typing import Optional
from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from dependencies.db import get_db
from dependencies.tenant import require_tenant
from auth.jwt import get_current_user, TokenData
from models.organization import Organization, User

router = APIRouter()


# Request/Response Models
class OrganizationUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    timezone: Optional[str] = None
    locale: Optional[str] = None
    currency: Optional[str] = None
    logo_url: Optional[str] = None
    primary_color: Optional[str] = None


class CRMSettingsRequest(BaseModel):
    hubspot_api_key: Optional[str] = None
    pipedrive_api_key: Optional[str] = None


@router.get("/me")
async def get_my_organization(
    organization: Organization = Depends(require_tenant)
):
    """Get current user's organization."""
    return organization.to_dict()


@router.patch("/me")
async def update_organization(
    request: OrganizationUpdateRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Update organization settings."""
    # Only owners and admins can update
    # TODO: Check permissions

    # Sanitize strings
    import html
    update_data = request.dict(exclude_unset=True)
    for field, value in update_data.items():
        if isinstance(value, str) and field in ["name", "description"]:
            value = html.escape(value)
        setattr(organization, field, value)

    await db.commit()
    await db.refresh(organization)

    return organization.to_dict()


@router.get("/me/users")
async def list_organization_users(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """List users in organization."""
    result = await db.execute(
        select(User).where(
            and_(
                User.organization_id == organization.id,
                User.deleted_at.is_(None)
            )
        )
    )
    users = result.scalars().all()

    return [user.to_dict() for user in users]


@router.get("/me/settings/crm")
async def get_crm_settings(
    organization: Organization = Depends(require_tenant)
):
    """Get CRM integration settings."""
    return {
        "hubspot_connected": bool(organization.hubspot_api_key),
        "pipedrive_connected": bool(organization.pipedrive_api_key),
        "salesforce_connected": bool(organization.salesforce_refresh_token)
    }


@router.put("/me/settings/crm")
async def update_crm_settings(
    request: CRMSettingsRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Update CRM integration settings."""
    # Only update provided fields
    if request.hubspot_api_key is not None:
        organization.hubspot_api_key = request.hubspot_api_key
    if request.pipedrive_api_key is not None:
        organization.pipedrive_api_key = request.pipedrive_api_key

    await db.commit()

    return {"status": "success", "message": "CRM settings updated"}


@router.get("/me/stats")
async def get_organization_stats(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get organization usage statistics."""
    from sqlalchemy import func
    from models.lead import Lead
    from models.call import Call

    # Lead counts
    result = await db.execute(
        select(func.count(Lead.id)).where(
            and_(
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    total_leads = result.scalar()

    # Call counts
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.deleted_at.is_(None)
            )
        )
    )
    total_calls = result.scalar()

    # Completed calls this month
    from datetime import datetime, timedelta
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.status == "completed",
                Call.created_at >= month_start
            )
        )
    )
    calls_this_month = result.scalar()

    # Active calls (status='in_progress' or 'ringing')
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.status.in_(['in_progress', 'ringing']),
                Call.deleted_at.is_(None)
            )
        )
    )
    active_calls = result.scalar() or 0

    # Hot leads (status='hot')
    result = await db.execute(
        select(func.count(Lead.id)).where(
            and_(
                Lead.organization_id == organization.id,
                Lead.status == 'hot',
                Lead.deleted_at.is_(None)
            )
        )
    )
    hot_leads = result.scalar() or 0

    # Average call duration (for completed calls)
    result = await db.execute(
        select(func.avg(Call.duration)).where(
            and_(
                Call.organization_id == organization.id,
                Call.status == 'completed',
                Call.deleted_at.is_(None)
            )
        )
    )
    avg_call_duration = result.scalar() or 0
    
    # Conversion rate (leads turned into customers / total leads) - approximating 'hot' or 'won' as conversion for now
    # If total_leads is 0, rate is 0
    conversion_rate = (hot_leads / total_leads * 100) if total_leads > 0 else 0.0

    # User count
    result = await db.execute(
        select(func.count(User.id)).where(
            and_(
                User.organization_id == organization.id,
                User.deleted_at.is_(None)
            )
        )
    )
    user_count = result.scalar() or 0

    return {
        "organization_id": organization.id,
        "plan": organization.plan,
        "total_leads": total_leads,
        "total_calls": total_calls,
        "calls_this_month": calls_this_month,
        "max_calls_per_month": organization.max_calls_per_month,
        "calls_remaining": max(0, organization.max_calls_per_month - calls_this_month),
        "user_count": user_count,
        # Frontend required fields
        "active_calls": active_calls,
        "hot_leads": hot_leads,
        "conversion_rate": round(conversion_rate, 1),
        "avg_call_duration": round(avg_call_duration, 1)
    }
