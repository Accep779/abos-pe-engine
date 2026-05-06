from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from pydantic import BaseModel

from database import get_db
from models import AIPreference

router = APIRouter(
    prefix="/preferences",
    tags=["preferences"],
    responses={404: {"description": "Not found"}},
)

# Pydantic models for request/response
class AIPreferenceRead(BaseModel):
    id: int
    rm_id: str
    preference_type: str
    preference_key: str
    preference_value: dict
    active: bool
    times_applied: int
    confidence: float
    
    class Config:
        from_attributes = True

class AIPreferenceCreate(BaseModel):
    rm_id: str
    preference_type: str
    preference_key: str
    preference_value: dict

class AIPreferenceUpdate(BaseModel):
    active: Optional[bool] = None
    preference_value: Optional[dict] = None

@router.post("/", response_model=AIPreferenceRead)
async def create_or_update_preference(
    pref: AIPreferenceCreate, 
    db: AsyncSession = Depends(get_db)
):
    """Upsert a preference for an RM"""
    query = select(AIPreference).filter(
        AIPreference.rm_id == pref.rm_id,
        AIPreference.preference_key == pref.preference_key
    )
    result = await db.execute(query)
    existing = result.scalars().first()
    
    if existing:
        existing.preference_value = pref.preference_value
        existing.active = True
        await db.commit()
        await db.refresh(existing)
        return existing
    
    new_pref = AIPreference(
        rm_id=pref.rm_id,
        preference_type=pref.preference_type,
        preference_key=pref.preference_key,
        preference_value=pref.preference_value,
        active=True
    )
    db.add(new_pref)
    await db.commit()
    await db.refresh(new_pref)
    return new_pref

@router.post("/search", response_model=List[AIPreferenceRead])
async def search_preferences(
    rm_id: str, 
    active_only: bool = True, 
    db: AsyncSession = Depends(get_db)
):
    """Search for AI learning preferences for a specific RM"""
    query = select(AIPreference).filter(AIPreference.rm_id == rm_id)
    
    if active_only:
        query = query.filter(AIPreference.active == True)
        
    result = await db.execute(query)
    return result.scalars().all()

@router.get("/{pref_id}", response_model=AIPreferenceRead)
async def get_preference(pref_id: int, db: AsyncSession = Depends(get_db)):
    """Get details of a specific preference"""
    result = await db.execute(select(AIPreference).filter(AIPreference.id == pref_id))
    pref = result.scalars().first()
    
    if not pref:
        raise HTTPException(status_code=404, detail="Preference not found")
        
    return pref

@router.patch("/{pref_id}", response_model=AIPreferenceRead)
async def update_preference(
    pref_id: int, 
    update_data: AIPreferenceUpdate, 
    db: AsyncSession = Depends(get_db)
):
    """Update a preference (e.g., disable it or change values)"""
    result = await db.execute(select(AIPreference).filter(AIPreference.id == pref_id))
    pref = result.scalars().first()
    
    if not pref:
        raise HTTPException(status_code=404, detail="Preference not found")
        
    if update_data.active is not None:
        pref.active = update_data.active
        
    if update_data.preference_value is not None:
        pref.preference_value = update_data.preference_value
        
    await db.commit()
    await db.refresh(pref)
    return pref

@router.delete("/{pref_id}")
async def delete_preference(pref_id: int, db: AsyncSession = Depends(get_db)):
    """Soft delete a preference"""
    result = await db.execute(select(AIPreference).filter(AIPreference.id == pref_id))
    pref = result.scalars().first()
    
    if not pref:
        raise HTTPException(status_code=404, detail="Preference not found")
        
    pref.active = False
    await db.commit()
    
    return {"status": "success", "message": "Preference deactivated"}
