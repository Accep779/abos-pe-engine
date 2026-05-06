from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from intelligence.base import AgentIdentity, AutonomyLevel
# from services.analytics import AnalyticsEngine # Removed to use MVPMetrics
from typing import Dict, Any, List

router = APIRouter(prefix="/analytics", tags=["analytics"])

@router.get("/summary")
async def get_portfolio_summary():
    """
    Returns aggregate metrics for the executive dashboard.
    """
    from services.analytics import MVPMetrics
    metrics = MVPMetrics()
    try:
        return await metrics.get_daily_metrics()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/portfolio")
async def get_portfolio_analytics():
    """
    Enterprise Portfolio Analytics (Simulated).
    """
    return {
        "total_portfolio_value": "$5.2B",
        "companies_tracked": 142,
        "active_mandates": 12,
        "sector_breakdown": {
            "SaaS": 45,
            "Fintech": 30,
            "Healthcare": 25
        },
        "trends": "positive"
    }

@router.get("/leaderboard")
async def get_rm_leaderboard():
    """
    Returns Relationship Manager performance benchmarks.
    """
    # Assuming AnalyticsEngine exists or placeholder
    return {"leaderboard": []}

@router.get("/velocity")
async def get_deal_velocity_benchmarks(
    db: AsyncSession = Depends(get_db)
):
    """
    Returns speed benchmarks comparing VATE against OffDeal (45-day target).
    Phase 6: Integration & Polish
    """
    from services.pipeline_health import PipelineHealthAnalytics
    analytics = PipelineHealthAnalytics()
    try:
        return await analytics.get_velocity_metrics()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/pipeline-health")
async def get_pipeline_health():
    """
    Returns deal pipeline health across all stages.
    Includes count, avg duration, and autopilot conversion rates.
    """
    from services.pipeline_health import PipelineHealthAnalytics
    analytics = PipelineHealthAnalytics()
    try:
        return await analytics.get_pipeline_health()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/buyer-engagement")
async def get_buyer_engagement_scores():
    """
    Score all external buyers by engagement level.
    Higher scores = more likely to close deals quickly.
    Helps RMs prioritize allocation of buyer bandwidth.
    """
    from services.buyer_engagement import BuyerEngagementScorer
    
    scorer = BuyerEngagementScorer()
    try:
        return await scorer.score_all_buyers()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
