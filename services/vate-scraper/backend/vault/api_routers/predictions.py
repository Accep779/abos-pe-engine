"""
Predictions API Router

Exposes predictive deal scoring and at-risk detection.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

router = APIRouter(prefix="/api/predictions", tags=["predictions"])


class DealPredictionResponse(BaseModel):
    deal_id: int
    close_probability: float
    estimated_days_to_close: int
    risk_level: str
    risk_factors: List[str]
    recommendations: List[str]
    confidence: float


@router.get("/deals/{deal_id}", response_model=DealPredictionResponse)
async def predict_deal(deal_id: int):
    """
    Get ML-based prediction for a specific deal.

    Returns:
    - Close probability (0-1)
    - Estimated days to close
    - Risk level and factors
    - Recommendations
    """
    from services.predictive_scoring import get_predictive_scorer

    scorer = get_predictive_scorer()
    prediction = await scorer.predict_deal_outcome(deal_id)

    if not prediction:
        raise HTTPException(status_code=404, detail="Deal not found")

    return DealPredictionResponse(
        deal_id=prediction.deal_id,
        close_probability=prediction.close_probability,
        estimated_days_to_close=prediction.estimated_days_to_close,
        risk_level=prediction.risk_level,
        risk_factors=prediction.risk_factors,
        recommendations=prediction.recommendations,
        confidence=prediction.confidence
    )


@router.get("/portfolio")
async def predict_portfolio():
    """
    Get predictions for all active deals.

    Useful for portfolio management and resource allocation.
    """
    from services.predictive_scoring import get_predictive_scorer

    scorer = get_predictive_scorer()
    results = await scorer.predict_portfolio_outcomes()

    return results


@router.get("/at-risk")
async def get_at_risk_deals(threshold_days: int = 7):
    """
    Get deals at risk of stalling or failing.

    Uses predictive model rather than simple rules.
    """
    from services.predictive_scoring import get_predictive_scorer

    scorer = get_predictive_scorer()
    at_risk = await scorer.get_at_risk_deals(threshold_days)

    return {
        "count": len(at_risk),
        "deals": at_risk,
        "threshold_days": threshold_days
    }


@router.get("/health")
async def get_portfolio_health():
    """
    Get overall portfolio health metrics.

    Combines multiple predictive signals into health score.
    """
    from services.predictive_scoring import get_predictive_scorer

    scorer = get_predictive_scorer()
    portfolio = await scorer.predict_portfolio_outcomes()
    at_risk = await scorer.get_at_risk_deals()

    summary = portfolio.get("summary", {})

    # Calculate health score (0-100)
    avg_prob = summary.get("avg_close_probability", 0.5)
    high_risk = summary.get("high_risk_deals", 0)
    total = summary.get("total_active_deals", 1)

    health_score = int(
        (avg_prob * 50) +  # 50% from close probability
        ((1 - high_risk / total) * 50)  # 50% from risk distribution
    )

    return {
        "health_score": health_score,
        "status": "healthy" if health_score > 70 else "at_risk" if health_score > 40 else "critical",
        "metrics": summary,
        "at_risk_count": len(at_risk),
        "insights": [
            f"Average close probability: {avg_prob:.0%}",
            f"{high_risk} deals flagged as high risk",
            f"Estimated avg time to close: {summary.get('avg_days_to_close', 0)} days"
        ]
    }
