from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from typing import List, Optional
from datetime import datetime

from database import get_async_db
from models import DealOpportunity

router = APIRouter(prefix="/pitch", tags=["pitch"])

@router.post("/generate/{deal_id}")
async def generate_pitch(
    deal_id: int, 
    db: AsyncSession = Depends(get_async_db)
):
    """Trigger pitch deck generation via durable Celery task"""
    from tasks import generate_pitch_deck_task
    
    # Verify deal exists
    result = await db.execute(
        text("SELECT id FROM deal_opportunities WHERE id = :id"), 
        {"id": deal_id}
    )
    if not result.fetchone():
        raise HTTPException(status_code=404, detail="Deal not found")
        
    task = generate_pitch_deck_task.delay(deal_id)
    return {
        "status": "queued", 
        "task_id": task.id, 
        "deal_id": deal_id,
        "detail": "Pitch deck generation started in background"
    }
