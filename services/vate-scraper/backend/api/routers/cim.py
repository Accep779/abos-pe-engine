from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from datetime import datetime

from database import get_db, get_async_db
from models import DealOpportunity
from schemas.cim_schemas import (
    CIMGenerationRequest, CIMGenerationResponse, CIMDocument, CIMSection
)
from services.cim_generator import CIMGenerator
from sqlalchemy import text

router = APIRouter(prefix="/cim", tags=["CIM Generation"])


@router.post("/generate/{deal_id}", response_model=CIMGenerationResponse)
async def generate_cim(
    deal_id: int,
    background_tasks: BackgroundTasks,
    request: Optional[CIMGenerationRequest] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    Trigger CIM generation for a deal.
    
    This is a long-running operation. Returns immediately with status
    and poll /cim/status/{deal_id} for completion.
    """
    # Fetch deal
    result = await db.execute(
        text("SELECT * FROM deal_opportunities WHERE id = :id"),
        {"id": deal_id}
    )
    row = result.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Deal {deal_id} not found")
    
    deal = DealOpportunity(**dict(row._mapping))
    
    # Check for existing pending generation
    existing = await db.execute(text("""
        SELECT id, status FROM cim_generations 
        WHERE deal_id = :deal_id AND status = 'generating'
    """), {"deal_id": deal_id})
    if existing.fetchone():
        raise HTTPException(
            status_code=409, 
            detail="CIM generation already in progress for this deal"
        )
    
    # Start generation in background
    generator = CIMGenerator(db)
    
    async def generate_async():
        await generator.generate_cim(deal, request)
    
    background_tasks.add_task(generate_async)
    
    return CIMGenerationResponse(
        cim_id=0,  # Will be assigned after generation
        deal_id=deal_id,
        status="generating",
        total_sections=10,
        completed_sections=0,
        generation_time_seconds=0
    )


@router.get("/status/{deal_id}", response_model=CIMGenerationResponse)
async def get_cim_status(
    deal_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get the status of CIM generation for a deal."""
    result = await db.execute(text("""
        SELECT id, deal_id, generated_at, total_sections, total_pages,
               generation_time_seconds, avg_confidence, pptx_path, docx_path,
               xlsx_path, status, error_message
        FROM cim_generations
        WHERE deal_id = :deal_id
        ORDER BY generated_at DESC
        LIMIT 1
    """), {"deal_id": deal_id})
    
    row = result.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"No CIM found for deal {deal_id}")
    
    # Count completed sections
    sections_result = await db.execute(text("""
        SELECT COUNT(*) FROM cim_sections 
        WHERE cim_id = :cim_id AND confidence_score > 0
    """), {"cim_id": row[0]})
    completed = sections_result.scalar() or 0
    
    return CIMGenerationResponse(
        cim_id=row[0],
        deal_id=row[1],
        status=row[10],
        total_sections=row[3] or 10,
        completed_sections=completed,
        pptx_path=row[7],
        docx_path=row[8],
        xlsx_path=row[9],
        generation_time_seconds=row[5] or 0,
        error_message=row[11]
    )


@router.get("/{deal_id}/sections", response_model=List[CIMSection])
async def get_cim_sections(
    deal_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get all sections of a generated CIM."""
    result = await db.execute(text("""
        SELECT cs.* FROM cim_sections cs
        JOIN cim_generations cg ON cs.cim_id = cg.id
        WHERE cg.deal_id = :deal_id
        ORDER BY cs.section_number
    """), {"deal_id": deal_id})
    
    sections = []
    for row in result.fetchall():
        sections.append(CIMSection(
            section_number=row.section_number,
            title=row.title,
            content_markdown=row.content_markdown or "",
            data_sources=row.data_sources or [],
            confidence_score=float(row.confidence_score or 0),
            generated_by=row.generated_by or "",
            review_status=row.review_status or "pending",
            dependencies=row.dependencies or [],
            generation_time_ms=row.generation_time_ms or 0
        ))
    
    return sections


@router.get("/{deal_id}/download/{format}")
async def download_cim(
    deal_id: int,
    format: str,  # pptx, docx, xlsx
    db: AsyncSession = Depends(get_db)
):
    """Download generated CIM files with on-the-fly decryption."""
    from fastapi.responses import StreamingResponse
    import io
    import os
    from services.encryption import encryption_service
    
    result = await db.execute(text("""
        SELECT pptx_path, docx_path, xlsx_path 
        FROM cim_generations
        WHERE deal_id = :deal_id AND status = 'completed'
        ORDER BY generated_at DESC
        LIMIT 1
    """), {"deal_id": deal_id})
    
    row = result.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="No completed CIM found")
    
    paths = {"pptx": row[0], "docx": row[1], "xlsx": row[2]}
    filepath = paths.get(format.lower())
    
    if not filepath or not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail=f"File not found: {format}")
    
    # Check if file is encrypted (either by extension or is_enabled)
    is_encrypted = filepath.endswith('.enc')
    
    try:
        with open(filepath, 'rb') as f:
            data = f.read()
            
        if is_encrypted:
            data = encryption_service.decrypt_bytes(data)
            
        return StreamingResponse(
            io.BytesIO(data),
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="CIM_{deal_id}.{format}"'}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Download failed: {str(e)}")


@router.post("/{deal_id}/sections/{section_number}/approve")
async def approve_section(
    deal_id: int,
    section_number: str,
    db: AsyncSession = Depends(get_db)
):
    """Approve a CIM section after review."""
    await db.execute(text("""
        UPDATE cim_sections cs
        SET review_status = 'approved', updated_at = NOW()
        FROM cim_generations cg
        WHERE cs.cim_id = cg.id 
        AND cg.deal_id = :deal_id 
        AND cs.section_number = :section_number
    """), {"deal_id": deal_id, "section_number": section_number})
    
    await db.commit()
    return {"status": "approved", "section_number": section_number}


@router.post("/{deal_id}/sections/{section_number}/regenerate")
async def regenerate_section(
    deal_id: int,
    section_number: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """Request regeneration of a specific CIM section."""
    # Mark section as pending revision
    await db.execute(text("""
        UPDATE cim_sections cs
        SET review_status = 'needs_revision', updated_at = NOW()
        FROM cim_generations cg
        WHERE cs.cim_id = cg.id 
        AND cg.deal_id = :deal_id 
        AND cs.section_number = :section_number
    """), {"deal_id": deal_id, "section_number": section_number})
    
    await db.commit()
    
    # TODO: Trigger background regeneration of just this section
    
    return {"status": "regeneration_queued", "section_number": section_number}
