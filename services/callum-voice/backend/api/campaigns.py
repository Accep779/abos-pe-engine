#!/usr/bin/env python3
"""
Campaigns API routes
"""
from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, desc

from dependencies.db import get_db
from dependencies.tenant import require_tenant
get_current_organization = require_tenant
from models.organization import Organization
from models.lead import Lead
from models.campaign import Campaign
from services.campaign_service import CampaignService
import redis.asyncio as redis


router = APIRouter()


# Request/Response Models
class CampaignCreateRequest(BaseModel):
    name: str
    description: Optional[str] = None
    script_template_id: Optional[str] = None
    lead_source: Optional[str] = None
    max_calls_per_day: int = 100
    time_window_start: Optional[str] = None  # HH:MM
    time_window_end: Optional[str] = None
    target_lead_status: Optional[str] = None


class CampaignUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    max_calls_per_day: Optional[int] = None
    status: Optional[str] = None


@router.get("")
async def list_campaigns(
    status: Optional[str] = None,
    limit: int = 50,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """List campaigns."""
    query = select(Campaign).where(
        and_(
            Campaign.organization_id == organization.id,
            Campaign.deleted_at.is_(None)
        )
    )

    if status:
        query = query.where(Campaign.status == status)

    query = query.order_by(desc(Campaign.created_at))
    query = query.limit(limit)

    result = await db.execute(query)
    campaigns = result.scalars().all()

    return [campaign.to_dict() for campaign in campaigns]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_campaign(
    request: CampaignCreateRequest,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    # Sanitize inputs
    import html
    name = html.escape(request.name)
    description = html.escape(request.description) if request.description else None

    campaign = Campaign(
        organization_id=organization.id,
        name=name,
        description=description,
        script_template_id=request.script_template_id,
        lead_source=request.lead_source,
        max_calls_per_day=request.max_calls_per_day,
        time_window_start=request.time_window_start,
        time_window_end=request.time_window_end,
        target_lead_status=request.target_lead_status,
        status="draft"
    )

    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)

    return campaign.to_dict()


@router.get("/{campaign_id}")
async def get_campaign(
    campaign_id: str,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """Get campaign details."""
    result = await db.execute(
        select(Campaign).where(
            and_(
                Campaign.id == campaign_id,
                Campaign.organization_id == organization.id,
                Campaign.deleted_at.is_(None)
            )
        )
    )
    campaign = result.scalar_one_or_none()

    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Campaign not found"
        )

    return campaign.to_dict()


@router.patch("/{campaign_id}")
async def update_campaign(
    campaign_id: str,
    request: CampaignUpdateRequest,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """Update campaign."""
    result = await db.execute(
        select(Campaign).where(
            and_(
                Campaign.id == campaign_id,
                Campaign.organization_id == organization.id,
                Campaign.deleted_at.is_(None)
            )
        )
    )
    campaign = result.scalar_one_or_none()

    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Campaign not found"
        )

    # Update fields
    import html
    update_data = request.dict(exclude_unset=True)
    for field, value in update_data.items():
        if isinstance(value, str) and field in ["name", "description"]:
            value = html.escape(value)
        setattr(campaign, field, value)

    campaign.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(campaign)

    return campaign.to_dict()


@router.post("/{campaign_id}/start")
async def start_campaign(
    campaign_id: str,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """Start a campaign."""
    campaign_service = CampaignService(db, organization.id)
    result = await campaign_service.start_campaign(campaign_id)

    if not result["success"]:
        if "not found" in result.get("error", "").lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result["error"])
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])

    return {
        "status": "success",
        "campaign_id": result["campaign_id"],
        "status": result["status"],
        "total_leads": result["total_leads"],
        "message": f"Campaign started with {result['total_leads']} leads"
    }


@router.post("/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: str,
    organization: Organization = Depends(get_current_organization),
    db: AsyncSession = Depends(get_db)
):
    """Pause a running campaign."""
    campaign_service = CampaignService(db, organization.id)
    result = await campaign_service.pause_campaign(campaign_id)

    if not result["success"]:
        if "not found" in result.get("error", "").lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result["error"])
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])

    return {"status": "success", "campaign_id": result["campaign_id"], "message": "Campaign paused"}


@router.delete("/{campaign_id}")
async def delete_campaign(
    campaign_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Soft delete a campaign."""
    result = await db.execute(
        select(Campaign).where(
            and_(
                Campaign.id == campaign_id,
                Campaign.organization_id == organization.id,
                Campaign.deleted_at.is_(None)
            )
        )
    )
    campaign = result.scalar_one_or_none()

    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Campaign not found"
        )

    campaign.soft_delete()
    await db.commit()

    return {"status": "success", "message": "Campaign deleted"}
