from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from services.onboarding import OnboardingOrchestrator
from typing import List, Dict, Any
from schemas.json_types import ProfileData
from pydantic import BaseModel
from auth import get_current_user
from security.rbac import RoleManager, UserRole, Permission
from models import User
from sqlalchemy import select

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

class CompanyImportItem(BaseModel):
    client_id: str
    name: str
    profile_data: ProfileData
    role: str = "NEUTRAL"
    revenue: float | None = None
    cash_available: float | None = None

@router.post("/batch")
async def start_onboarding_batch(
    bank_id: str,
    companies: List[CompanyImportItem] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user_sub: str = Depends(get_current_user)
):
    """
    Start a bulk onboarding process for a bank's client list.
    RBAC: Requires ADMIN role or user associated with bank_id.
    """
    # Authorization Check
    user = (await db.execute(select(User).where(User.id == current_user_sub))).scalars().first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    # If not admin, check if user belongs to this bank organization
    if user.role != "ADMIN": # Simplified RBAC check for now
         raise HTTPException(status_code=403, detail="Insufficient permissions for batch import (Requires ADMIN)")

    orchestrator = OnboardingOrchestrator(db)
    try:
        result = await orchestrator.onboard_portfolio(bank_id, companies)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/status/{batch_id}")
async def get_onboarding_status(
    batch_id: str, 
    db: AsyncSession = Depends(get_db),
    current_user_sub: str = Depends(get_current_user)
):
    """
    Check the status of a specific onboarding batch.
    """
    from celery.result import AsyncResult
    from celery_app import celery_app
    
    task_result = AsyncResult(batch_id, app=celery_app)
    
    state = task_result.state
    result = task_result.result if task_result.ready() else None
    
    # Map Celery state to UI friendly status
    status_map = {
        'PENDING': 'IN_PROGRESS',
        'STARTED': 'IN_PROGRESS',
        'SUCCESS': 'COMPLETED',
        'FAILURE': 'FAILED',
        'REVOKED': 'CANCELLED'
    }
    
    ui_status = status_map.get(state, state)
    
    return {
        "batch_id": batch_id,
        "status": ui_status,
        "details": str(result) if ui_status == 'FAILED' else result,
        # Progress tracking would require custom state updates in the task
        # defaulting to 100/100 if done, else indeterminate
        "progress": 100 if ui_status == 'COMPLETED' else 0 
    }
