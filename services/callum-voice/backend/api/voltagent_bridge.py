from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Dict, Any, Optional

# Corrected imports based on project structure
from dependencies.db import get_db
from models.call import Call
from models.lead import Lead

router = APIRouter(prefix="/voltagent", tags=["voltagent"])

class SkillExecutionRequest(BaseModel):
    call_id: str
    skill_name: str
    context: Dict[str, Any]
    lead_data: Dict[str, Any]

class SkillExecutionResponse(BaseModel):
    success: bool
    result: Dict[str, Any]
    next_action: Optional[str]
    state_updates: Dict[str, Any]

@router.post("/execute-skill", response_model=SkillExecutionResponse)
async def execute_skill(
    request: SkillExecutionRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    VoltAgent calls this to execute YOUR existing skills
    """
    # Get call and lead from database
    call = await db.get(Call, request.call_id)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")
    
    lead = await db.get(Lead, call.lead_id)
    
    # Route to appropriate skill
    if request.skill_name == "greeting":
        result = await execute_greeting_skill(call, lead, request.context)
    elif request.skill_name == "qualification":
        result = await execute_qualification_skill(call, lead, request.context)
    elif request.skill_name == "setter":
        result = await execute_setter_skill(call, lead, request.context)
    elif request.skill_name == "closing":
        result = await execute_closing_skill(call, lead, request.context)
    else:
        raise HTTPException(status_code=400, detail=f"Unknown skill: {request.skill_name}")
    
    return SkillExecutionResponse(
        success=True,
        result=result,
        next_action=result.get("next_action"),
        state_updates=result.get("state_updates", {})
    )

async def execute_greeting_skill(call: Call, lead: Lead, context: Dict[str, Any]):
    """
    Execute YOUR existing GreetingSkill
    """
    # Placeholder
    return {
        "greeting_completed": True,
        "caller_recognized": True,
        "next_action": "qualification",
        "state_updates": {
            "greeted": True
        }
    }

async def execute_qualification_skill(call: Call, lead: Lead, context: Dict[str, Any]):
    """
    Execute YOUR existing QualificationSkill
    """
    return {
        "qualification_completed": True,
        "qualified": True,
        "score": 85,
        "next_action": "setter",
        "state_updates": {
            "score": 85
        }
    }

async def execute_setter_skill(call: Call, lead: Lead, context: Dict[str, Any]):
    """
    Execute YOUR existing SetterSkill
    """
    return {
        "appointment_booked": True,
        "meeting_time": "2026-02-16T10:00:00Z",
        "next_action": "closing",
        "state_updates": {
            "appointment_scheduled": True,
            "meeting_id": "mtg_12345"
        }
    }

async def execute_closing_skill(call: Call, lead: Lead, context: Dict[str, Any]):
    """
    Execute YOUR existing ClosingSkill
    """
    return {
        "call_ended": True,
        "followup_scheduled": True,
        "next_action": None,
        "state_updates": {
            "call_completed": True,
            "outcome": "scheduled"
        }
    }
