from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from schemas.json_types import RMActionMetadata
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime

from database import get_db
from models import DealOpportunity, RMAction, Company
from services.failure_reflector import FailureReflector
from redis_config import redis_client # Direct import for simplicity, normally dependency injected

router = APIRouter(prefix="/deals", tags=["deals"])

class DealReviewRequest(BaseModel):
    deal_id: int
    action: str  # 'approve' | 'reject'
    reason: Optional[str] = None
    notes: Optional[str] = None
    rm_id: str

class DealStatusUpdate(BaseModel):
    deal_id: int
    new_status: str # CONTACTED, QUALIFIED, CLOSED, DEAD, PENDING_REVIEW
    notes: Optional[str] = None
    rm_id: str
    metadata: Optional[dict] = None

@router.get("/pending")
def get_pending_reviews(
    db: Session = Depends(get_db),
    limit: int = Query(default=10, le=100)
):
    """Get deals awaiting RM review, sorted by highest match score"""
    deals = db.query(DealOpportunity).filter(
        DealOpportunity.stage == 'PENDING_REVIEW'
    ).order_by(
        desc(DealOpportunity.match_score)
    ).limit(limit).all()
    
    return deals

@router.post("/review")
async def review_deal(
    request: DealReviewRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Relationship Manager approves or rejects an AI suggested deal"""
    from services.deal_flow import get_deal_flow
    from services.cim_generator import CIMGenerator
    
    flow = get_deal_flow(db)
    
    try:
        action = 'approve' if request.action == 'approve' else 'reject'
        target_stage = 'APPROVED' if action == 'approve' else 'REJECTED'
        
        await flow.transition_deal(
            deal_id=request.deal_id,
            new_stage=target_stage,
            rm_id=request.rm_id,
            notes=request.notes,
            outcome_category='rejection' if action == 'reject' else 'success',
            rejection_reason=request.reason if action == 'reject' else None,
            rejection_category='other' if action == 'reject' else None # Default, can be refined
        )
        
        return {"status": target_stage.lower(), "deal_id": request.deal_id}
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Review failed: {str(e)}")

@router.post("/status")
async def update_deal_status(
    request: DealStatusUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    Lifecycle management: Move deal to Contacted, Qualified, Closed, etc.
    Enforces strict state tracking and automated compliance archiving.
    """
    from services.deal_flow import get_deal_flow
    from services.audit_export import AuditExporter
    
    flow = get_deal_flow(db)
    
    try:
        # Map status to outcome (DEAL, DEAD -> failure, CLOSED -> success)
        outcome = 'success' if request.new_status == 'CLOSED' else 'failure' if request.new_status == 'DEAD' else 'success'
        
        await flow.transition_deal(
            deal_id=request.deal_id,
            new_stage=request.new_status,
            rm_id=request.rm_id,
            notes=request.notes,
            metadata=request.metadata,
            outcome_category=outcome
        )
        
        return {"status": "success", "new_stage": request.new_status, "deal_id": request.deal_id}
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Status update failed: {str(e)}")


class AutopilotToggleRequest(BaseModel):
    enabled: bool


@router.post("/{deal_id}/autopilot")
async def toggle_autopilot(
    deal_id: int,
    request: AutopilotToggleRequest,
    db: Session = Depends(get_db)
):
    """
    Enable/disable autopilot for a specific deal.
    When enabled, AI auto-advances deals when confidence >= 90%.
    """
    deal = db.query(DealOpportunity).filter(DealOpportunity.id == deal_id).first()
    
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    
    deal.autopilot_enabled = request.enabled
    
    # If enabling autopilot and deal has high confidence, trigger auto-advance
    if request.enabled and float(deal.match_score) >= 90 and deal.stage == "PENDING_REVIEW":
        from services.deal_flow import get_deal_flow
        flow = get_deal_flow(db)
        
        try:
            await flow.transition_deal(
                deal_id=deal.id,
                new_stage="APPROVED",
                rm_id="AI_AUTOPILOT",
                notes="Auto-approved via autopilot (confidence >= 90%)",
                metadata={"autopilot": True, "confidence": float(deal.match_score)}
            )
            deal.last_auto_action_at = datetime.utcnow()
        except Exception as e:
            # Log but don't fail - just enable autopilot
            print(f"Autopilot auto-advance failed: {e}")
    
    db.commit()
    
    return {
        "status": "ok",
        "autopilot_enabled": deal.autopilot_enabled,
        "auto_advanced": request.enabled and float(deal.match_score) >= 90
    }


class ClarificationRequest(BaseModel):
    clarification: str


@router.post("/{deal_id}/clarify")
async def submit_clarification(
    deal_id: int,
    request: ClarificationRequest,
    db: Session = Depends(get_db)
):
    """
    Submit user clarification when AI encounters ambiguity (recovery mode).
    The RecoveryAgent processes the response and continues autonomously.
    """
    deal = db.query(DealOpportunity).filter(DealOpportunity.id == deal_id).first()

    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")

    # Use the RecoveryAgent to process the clarification
    from intelligence.recovery import get_recovery_agent
    recovery_agent = get_recovery_agent()

    result = await recovery_agent.process_clarification(
        deal_id=deal_id,
        response=request.clarification,
        rm_id="USER",  # Would extract from auth context
        metadata=request.metadata if hasattr(request, 'metadata') else None
    )

    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])

    return {
        "status": "success",
        "message": f"Clarification processed. Action: {result['action_taken']}",
        "deal_id": deal_id,
        "action": result['action_taken']
    }


@router.get("/pending-clarifications")
async def get_pending_clarifications():
    """Get all deals waiting for human clarification."""
    from intelligence.recovery import get_recovery_agent
    recovery_agent = get_recovery_agent()

    pending = recovery_agent.get_pending_clarifications()
    return {
        "count": len(pending),
        "clarifications": list(pending.values())
    }


@router.get("/autonomy-status")
async def get_autonomy_status(db: Session = Depends(get_db)):
    """Get statistics on AI autonomy and human intervention rates."""
    from intelligence.deal_manager import get_deal_manager
    from sqlalchemy import func

    agent = get_deal_manager()

    # Calculate metrics
    total_deals = db.scalar(select(func.count(DealOpportunity.id)))
    autopilot_deals = db.scalar(
        select(func.count(DealOpportunity.id))
        .where(DealOpportunity.autopilot_enabled == True)
    )
    auto_advanced = db.scalar(
        select(func.count(DealOpportunity.id))
        .where(DealOpportunity.last_auto_action_at.isnot(None))
    )

    # Calculate 90/10 ratio
    autonomy_rate = (auto_advanced / total_deals * 100) if total_deals > 0 else 0

    return {
        "agent_status": "running" if agent.running else "stopped",
        "iterations": agent.iteration_count,
        "actions_taken": agent.actions_taken,
        "metrics": {
            "total_deals": total_deals,
            "autopilot_enabled": autopilot_deals,
            "auto_advanced": auto_advanced,
            "autonomy_rate_percent": round(autonomy_rate, 1),
            "human_intervention_rate": round(100 - autonomy_rate, 1)
        },
        "target_ratio": "90/10",
        "current_ratio": f"{round(autonomy_rate)}/{round(100-autonomy_rate)}"
    }
