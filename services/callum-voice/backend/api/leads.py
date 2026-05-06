#!/usr/bin/env python3
"""
Leads API routes with tenant isolation
"""
from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, HTTPException, status, Depends, Query, BackgroundTasks, UploadFile, File, Form
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, desc
from sqlalchemy.orm import selectinload

from services.crm_tasks import sync_lead_to_crm

from dependencies.db import get_db
from dependencies.tenant import require_tenant
from models.organization import Organization, User
from models.lead import Lead, LeadNote, LeadActivity

router = APIRouter()


# Request/Response Models
class LeadCreateRequest(BaseModel):
    name: str
    phone: str
    email: Optional[EmailStr] = None
    company: Optional[str] = None
    title: Optional[str] = None
    source: str = "outbound"
    source_detail: Optional[str] = None
    custom_fields: Optional[dict] = None


class LeadUpdateRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    company: Optional[str] = None
    title: Optional[str] = None
    status: Optional[str] = None
    score: Optional[int] = None
    custom_fields: Optional[dict] = None


class LeadNoteCreateRequest(BaseModel):
    content: str
    note_type: str = "general"


class LeadResponse(BaseModel):
    id: str
    organization_id: str
    name: str
    phone: str
    email: Optional[str]
    company: Optional[str]
    title: Optional[str]
    source: str
    status: str
    score: int
    temperature: str
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


@router.get("", response_model=List[LeadResponse])
async def list_leads(
    status: Optional[str] = None,
    temperature: Optional[str] = None,
    source: Optional[str] = None,
    search: Optional[str] = None,
    assigned_to: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """List leads with filtering and pagination."""
    query = select(Lead).where(
        and_(
            Lead.organization_id == organization.id,
            Lead.deleted_at.is_(None)
        )
    )

    # Apply filters
    if status:
        query = query.where(Lead.status == status)
    if temperature:
        query = query.where(Lead.temperature == temperature)
    if source:
        query = query.where(Lead.source == source)
    if assigned_to:
        query = query.where(Lead.assigned_to == assigned_to)
    if search:
        search_filter = or_(
            Lead.name.ilike(f"%{search}%"),
            Lead.company.ilike(f"%{search}%"),
            Lead.email.ilike(f"%{search}%")
        )
        query = query.where(search_filter)

    # Order by created_at desc
    query = query.order_by(desc(Lead.created_at))

    # Pagination
    query = query.offset(offset).limit(limit)

    result = await db.execute(query)
    leads = result.scalars().all()

    return [lead.to_dict() for lead in leads]


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
async def create_lead(
    request: LeadCreateRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    # Sanitize inputs
    import html
    name = html.escape(request.name)
    phone = html.escape(request.phone)
    company = html.escape(request.company) if request.company else None
    title = html.escape(request.title) if request.title else None
    source_detail = html.escape(request.source_detail) if request.source_detail else None

    lead = Lead(
        organization_id=organization.id,
        name=name,
        phone=phone,
        email=request.email,
        company=company,
        title=title,
        source=request.source,
        source_detail=source_detail,
        custom_fields=request.custom_fields or {}
    )

    db.add(lead)
    await db.commit()
    await db.refresh(lead)

    # Trigger CRM sync
    background_tasks.add_task(sync_lead_to_crm, organization.id, lead.id)

    return lead.to_dict()


@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(
    lead_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get a single lead by ID."""
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    return lead.to_dict(include_notes=True)


@router.patch("/{lead_id}", response_model=LeadResponse)
async def update_lead(
    lead_id: str,
    request: LeadUpdateRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Update a lead."""
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    # Update fields
    update_data = request.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(lead, field, value)

    lead.updated_at = datetime.utcnow()
    lead.calculate_temperature()

    await db.commit()
    await db.refresh(lead)

    # Trigger CRM sync
    background_tasks.add_task(sync_lead_to_crm, organization.id, lead.id)

    return lead.to_dict()


@router.delete("/{lead_id}")
async def delete_lead(
    lead_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Soft delete a lead."""
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    lead.soft_delete()
    await db.commit()

    return {"status": "success", "message": "Lead deleted"}


@router.post("/{lead_id}/notes")
async def add_lead_note(
    lead_id: str,
    request: LeadNoteCreateRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Add a note to a lead."""
    # Verify lead exists
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    # Sanitize content
    import html
    content = html.escape(request.content)

    note = LeadNote(
        organization_id=organization.id,
        lead_id=lead_id,
        content=content,
        note_type=request.note_type
    )
    db.add(note)
    await db.commit()

    return {"status": "success", "note_id": note.id}


@router.get("/{lead_id}/activities")
async def get_lead_activities(
    lead_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get activity history for a lead."""
    result = await db.execute(
        select(LeadActivity).where(
            and_(
                LeadActivity.lead_id == lead_id,
                LeadActivity.organization_id == organization.id
            )
        ).order_by(desc(LeadActivity.created_at))
    )
    activities = result.scalars().all()

    return [activity.to_dict() for activity in activities]


@router.get("/stats/overview")
async def get_lead_stats(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get lead statistics."""
    # Total leads
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    total_leads = len(result.scalars().all())

    # Status breakdown
    result = await db.execute(
        select(Lead.status, func.count(Lead.id)).where(
            and_(
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        ).group_by(Lead.status)
    )
    status_counts = {status: count for status, count in result.all()}

    # Temperature breakdown
    result = await db.execute(
        select(Lead.temperature, func.count(Lead.id)).where(
            and_(
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        ).group_by(Lead.temperature)
    )
    temp_counts = {temp: count for temp, count in result.all()}

    return {
        "total_leads": total_leads,
        "by_status": status_counts,
        "by_temperature": temp_counts
    }


# Import func for count
from sqlalchemy import func


# ==================== IMPORT/EXPORT ENDPOINTS ====================

@router.post("/import")
async def import_leads(
    file: UploadFile = File(...),
    mappings: str = Form(...),
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Import leads from CSV file."""
    import csv
    import io
    import json
    from uuid import uuid4

    # Parse mappings
    try:
        field_mappings = json.loads(mappings)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid mappings format")

    # Read CSV content
    content = await file.read()
    csv_reader = csv.DictReader(io.StringIO(content.decode('utf-8')))

    imported_count = 0
    failed_count = 0
    errors = []

    for row_num, row in enumerate(csv_reader, start=2):  # Start at 2 (header is row 1)
        try:
            # Map CSV columns to lead fields
            lead_data = {
                "name": row.get(field_mappings.get("name", "name"), "").strip(),
                "phone": row.get(field_mappings.get("phone", "phone"), "").strip(),
                "email": row.get(field_mappings.get("email", "email"), "").strip() or None,
                "company": row.get(field_mappings.get("company", "company"), "").strip() or None,
                "source": row.get(field_mappings.get("source", "source"), "import").strip() or "import",
            }

            # Validate required fields
            if not lead_data["name"] or not lead_data["phone"]:
                raise ValueError("Name and phone are required")

            # Create lead
            lead = Lead(
                id=str(uuid4()),
                organization_id=organization.id,
                name=lead_data["name"],
                phone=lead_data["phone"],
                email=lead_data.get("email"),
                company=lead_data.get("company"),
                source=lead_data.get("source", "import"),
                status="new",
                score=0,
                temperature="cold"
            )
            db.add(lead)
            imported_count += 1

        except Exception as e:
            failed_count += 1
            errors.append({
                "row": row_num,
                "error": str(e)
            })

    # Commit all leads
    await db.commit()

    return {
        "imported": imported_count,
        "failed": failed_count,
        "errors": errors
    }


@router.get("/export")
async def export_leads(
    status: Optional[str] = None,
    source: Optional[str] = None,
    search: Optional[str] = None,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Export leads to CSV."""
    import csv
    import io

    # Build query
    query = select(Lead).where(
        and_(
            Lead.organization_id == organization.id,
            Lead.deleted_at.is_(None)
        )
    )

    # Apply filters
    if status:
        query = query.where(Lead.status == status)
    if source:
        query = query.where(Lead.source == source)
    if search:
        query = query.where(
            or_(
                Lead.name.ilike(f"%{search}%"),
                Lead.email.ilike(f"%{search}%"),
                Lead.company.ilike(f"%{search}%")
            )
        )

    result = await db.execute(query)
    leads = result.scalars().all()

    # Create CSV
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["name", "phone", "email", "company", "source", "status", "score", "created_at"])
    writer.writeheader()

    for lead in leads:
        writer.writerow({
            "name": lead.name,
            "phone": lead.phone,
            "email": lead.email or "",
            "company": lead.company or "",
            "source": lead.source,
            "status": lead.status,
            "score": lead.score,
            "created_at": lead.created_at.isoformat() if lead.created_at else ""
        })

    # Return CSV content
    return {
        "content": output.getvalue(),
        "filename": f"leads_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    }


# Add missing imports for file upload
from fastapi import UploadFile, File, Form
