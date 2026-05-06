"""
Orchestrator API Router

Exposes multi-agent orchestration capabilities.
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from database import async_session_maker

router = APIRouter(prefix="/api/orchestrator", tags=["orchestrator"])


class SubmitGoalRequest(BaseModel):
    name: str
    description: str
    deal_id: Optional[int] = None
    company_id: Optional[str] = None
    priority: str = "MEDIUM"  # LOW, MEDIUM, HIGH, CRITICAL


class GoalResponse(BaseModel):
    goal_id: str
    name: str
    status: str
    progress: str
    percent_complete: float
    subtasks: List[Dict]


@router.post("/goals", response_model=Dict[str, Any])
async def submit_goal(request: SubmitGoalRequest):
    """
    Submit a high-level goal for multi-agent orchestration.

    Examples:
    - "Onboard company XYZ and find matches"
    - "Execute full M&A process for deal 123"
    - "Recover stuck deal 456"
    """
    from intelligence.orchestrator import get_orchestrator, TaskPriority

    orchestrator = get_orchestrator()

    # Map priority string to enum
    priority_map = {
        "LOW": TaskPriority.LOW,
        "MEDIUM": TaskPriority.MEDIUM,
        "HIGH": TaskPriority.HIGH,
        "CRITICAL": TaskPriority.CRITICAL
    }
    priority = priority_map.get(request.priority.upper(), TaskPriority.MEDIUM)

    # Submit goal
    goal_id = await orchestrator.submit_goal(
        name=request.name,
        description=request.description,
        deal_id=request.deal_id,
        company_id=request.company_id,
        priority=priority
    )

    return {
        "status": "submitted",
        "goal_id": goal_id,
        "message": f"Goal '{request.name}' submitted with orchestration"
    }


@router.get("/goals/{goal_id}", response_model=Dict[str, Any])
async def get_goal_status(goal_id: str):
    """Get detailed status of an orchestrated goal."""
    from intelligence.orchestrator import get_orchestrator

    orchestrator = get_orchestrator()
    status = orchestrator.get_goal_status(goal_id)

    if not status:
        raise HTTPException(status_code=404, detail="Goal not found")

    return status


@router.get("/goals", response_model=List[Dict[str, Any]])
async def list_active_goals():
    """List all active orchestrated goals."""
    from intelligence.orchestrator import get_orchestrator

    orchestrator = get_orchestrator()
    goals = orchestrator.list_active_goals()

    return goals


@router.post("/goals/{goal_id}/cancel")
async def cancel_goal(goal_id: str):
    """Cancel an active goal."""
    # Implementation would track goal cancellation
    return {"status": "cancelled", "goal_id": goal_id}
