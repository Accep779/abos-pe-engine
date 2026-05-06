"""
Review Queue API

All AI recommendations go through mandatory human review.
This is the "final approval" layer - AI does the work, human approves.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import select, desc, func
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime

from database import get_db
from models import AIRecommendation, DealOpportunity

router = APIRouter(prefix="/review-queue", tags=["review-queue"])


class ReviewDecisionRequest(BaseModel):
    decision: str  # APPROVE, REJECT, REQUEST_MODIFICATION
    notes: Optional[str] = None
    rm_id: str


@router.get("/pending")
def get_pending_reviews(
    db: Session = Depends(get_db),
    limit: int = 20,
    rm_id: Optional[str] = None
):
    """
    Get all AI recommendations pending human review.
    This is the primary review queue.
    """
    query = db.query(AIRecommendation).filter(
        AIRecommendation.status == "PENDING_REVIEW"
    ).order_by(desc(AIRecommendation.created_at))

    if rm_id:
        # Filter to deals assigned to this RM
        query = query.join(DealOpportunity).filter(DealOpportunity.assigned_rm == rm_id)

    recommendations = query.limit(limit).all()

    return {
        "count": len(recommendations),
        "recommendations": [
            {
                "id": rec.id,
                "deal_id": rec.deal_id,
                "recommended_action": rec.recommended_action,
                "reasoning": rec.reasoning,
                "confidence": float(rec.confidence),
                "created_at": rec.created_at.isoformat(),
                "created_by_agent": rec.created_by_agent,
                "analysis_summary": rec.analysis_data.get("summary") if rec.analysis_data else None,
                "deal": {
                    "seller_id": rec.deal.seller_id,
                    "buyer_id": rec.deal.buyer_id,
                    "match_score": float(rec.deal.match_score) if rec.deal.match_score else 0,
                    "stage": rec.deal.stage,
                } if rec.deal else None
            }
            for rec in recommendations
        ]
    }


@router.get("/stats")
def get_review_queue_stats(
    db: Session = Depends(get_db),
    rm_id: Optional[str] = None
):
    """Get statistics about the review queue."""
    # Pending count
    pending_query = db.query(func.count(AIRecommendation.id)).filter(
        AIRecommendation.status == "PENDING_REVIEW"
    )
    if rm_id:
        pending_query = pending_query.join(DealOpportunity).filter(
            DealOpportunity.assigned_rm == rm_id
        )
    pending_count = pending_query.scalar()

    # Today's decisions
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    decisions_today = db.query(func.count(AIRecommendation.id)).filter(
        AIRecommendation.status.in_(["APPROVED", "REJECTED"]),
        AIRecommendation.reviewed_at >= today_start
    ).scalar()

    # AI vs Human ratio (all time)
    total_ai_recommendations = db.query(func.count(AIRecommendation.id)).filter(
        AIRecommendation.status != "PENDING_REVIEW"
    ).scalar()

    ai_approved = db.query(func.count(AIRecommendation.id)).filter(
        AIRecommendation.status == "APPROVED"
    ).scalar() if total_ai_recommendations > 0 else 0

    human_overrides = db.query(func.count(AIRecommendation.id)).filter(
        AIRecommendation.status == "REJECTED"
    ).scalar() if total_ai_recommendations > 0 else 0

    return {
        "pending_review": pending_count,
        "decisions_today": decisions_today,
        "ai_human_ratio": {
            "ai_recommendations_implemented": ai_approved,
            "human_overrides": human_overrides,
            "agreement_rate": round(ai_approved / total_ai_recommendations * 100, 1) if total_ai_recommendations > 0 else 0
        },
        "message": f"{pending_count} AI recommendations awaiting your review"
    }


@router.post("/{recommendation_id}/review")
def submit_review_decision(
    recommendation_id: int,
    request: ReviewDecisionRequest,
    db: Session = Depends(get_db)
):
    """
    Human submits final decision on AI recommendation.
    This is the critical human-in-the-loop checkpoint.
    """
    rec = db.query(AIRecommendation).filter(AIRecommendation.id == recommendation_id).first()

    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")

    if rec.status != "PENDING_REVIEW":
        raise HTTPException(status_code=400, detail="Recommendation already reviewed")

    # Record human decision
    rec.status = "APPROVED" if request.decision == "APPROVE" else "REJECTED"
    rec.reviewed_by = request.rm_id
    rec.reviewed_at = datetime.utcnow()
    rec.human_decision = request.decision
    rec.human_notes = request.notes

    # If approved, execute the recommendation
    if request.decision == "APPROVE":
        deal = rec.deal
        if deal:
            # Execute the AI's recommended action
            if rec.recommended_action == "APPROVE":
                deal.stage = "APPROVED"
                deal.human_approved = True
            elif rec.recommended_action == "REJECT":
                deal.stage = "REJECTED"
                deal.human_approved = False

            deal.rm_notes = f"{request.rm_id}: Approved AI recommendation. {request.notes or ''}"
            deal.last_activity_at = datetime.utcnow()

        rec.implemented_at = datetime.utcnow()

    db.commit()

    return {
        "status": "success",
        "recommendation_id": recommendation_id,
        "human_decision": request.decision,
        "ai_recommendation": rec.recommended_action,
        "was_implemented": request.decision == "APPROVE",
        "message": f"AI recommendation {request.decision}D by human"
    }


@router.get("/{recommendation_id}")
def get_recommendation_detail(
    recommendation_id: int,
    db: Session = Depends(get_db)
):
    """Get full details of an AI recommendation for review."""
    rec = db.query(AIRecommendation).filter(AIRecommendation.id == recommendation_id).first()

    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")

    return {
        "id": rec.id,
        "deal_id": rec.deal_id,
        "status": rec.status,
        "recommended_action": rec.recommended_action,
        "reasoning": rec.reasoning,
        "confidence": float(rec.confidence),
        "analysis_data": rec.analysis_data,
        "created_at": rec.created_at.isoformat(),
        "created_by_agent": rec.created_by_agent,
        "reviewed_by": rec.reviewed_by,
        "reviewed_at": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
        "human_decision": rec.human_decision,
        "human_notes": rec.human_notes,
        "deal": {
            "id": rec.deal.id,
            "seller_id": rec.deal.seller_id,
            "buyer_id": rec.deal.buyer_id,
            "match_score": float(rec.deal.match_score) if rec.deal.match_score else 0,
            "stage": rec.deal.stage,
            "rationale": rec.deal.rationale,
        } if rec.deal else None
    }


@router.get("/history")
def get_review_history(
    db: Session = Depends(get_db),
    limit: int = 50,
    rm_id: Optional[str] = None
):
    """Get history of human-AI interactions."""
    query = db.query(AIRecommendation).filter(
        AIRecommendation.status.in_(["APPROVED", "REJECTED"])
    ).order_by(desc(AIRecommendation.reviewed_at))

    if rm_id:
        query = query.filter(AIRecommendation.reviewed_by == rm_id)

    history = query.limit(limit).all()

    return {
        "reviews": [
            {
                "id": rec.id,
                "deal_id": rec.deal_id,
                "ai_recommended": rec.recommended_action,
                "human_decided": rec.human_decision,
                "agreement": rec.recommended_action.startswith(rec.human_decision[:3]) if rec.human_decision else False,
                "reviewed_at": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
                "reviewed_by": rec.reviewed_by,
            }
            for rec in history
        ]
    }
