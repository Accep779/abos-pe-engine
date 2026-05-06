from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from datetime import datetime, timedelta

from database import get_db, get_async_db
from schemas.speed_schemas import (
    StageTransition, StageHistoryEntry, DealVelocityMetrics,
    VelocityBenchmarks, BottleneckAlert, SpeedDashboardData,
    DealStage
)
from services.speed_analytics import SpeedAnalytics
from sqlalchemy import text

router = APIRouter(prefix="/speed", tags=["Speed Analytics"])


@router.post("/transition", response_model=StageHistoryEntry)
async def log_stage_transition(
    transition: StageTransition,
    db: AsyncSession = Depends(get_db)
):
    """Log a deal stage transition."""
    analytics = SpeedAnalytics(db)
    
    entry = await analytics.track_stage_transition(
        deal_id=transition.deal_id,
        from_stage=transition.from_stage,
        to_stage=transition.to_stage,
        rm_id=transition.rm_id,
        metadata=transition.metadata
    )
    
    return entry


@router.get("/deal/{deal_id}", response_model=DealVelocityMetrics)
async def get_deal_velocity(
    deal_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get velocity metrics for a specific deal."""
    analytics = SpeedAnalytics(db)
    return await analytics.get_deal_velocity(deal_id)


@router.get("/deal/{deal_id}/time-to-offer")
async def get_time_to_offer(
    deal_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get time to first offer for a deal."""
    analytics = SpeedAnalytics(db)
    duration = await analytics.get_time_to_offer(deal_id)
    
    if duration:
        return {
            "deal_id": deal_id,
            "time_to_offer_days": round(duration.total_seconds() / (24 * 3600), 2),
            "status": "offer_received"
        }
    
    return {
        "deal_id": deal_id,
        "time_to_offer_days": None,
        "status": "pending"
    }


@router.get("/deal/{deal_id}/history", response_model=List[StageHistoryEntry])
async def get_deal_stage_history(
    deal_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get full stage history for a deal."""
    result = await db.execute(text("""
        SELECT id, deal_id, stage, entered_at, exited_at, 
               duration_seconds, rm_id, blocking_events
        FROM deal_stage_history
        WHERE deal_id = :deal_id
        ORDER BY entered_at
    """), {"deal_id": deal_id})
    
    entries = []
    for row in result.fetchall():
        entries.append(StageHistoryEntry(
            id=row[0],
            deal_id=row[1],
            stage=row[2],
            entered_at=row[3],
            exited_at=row[4],
            duration_seconds=row[5],
            rm_id=row[6],
            blocking_events=row[7] or []
        ))
    
    return entries


@router.get("/benchmarks", response_model=VelocityBenchmarks)
async def get_velocity_benchmarks(
    period_days: int = 30,
    bank_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """Get aggregate velocity benchmarks."""
    analytics = SpeedAnalytics(db)
    return await analytics.get_velocity_benchmarks(period_days)


@router.get("/bottlenecks", response_model=List[BottleneckAlert])
async def get_active_bottlenecks(
    threshold_hours: int = 48,
    db: AsyncSession = Depends(get_db)
):
    """Get all active bottlenecks (deals stuck in a stage)."""
    result = await db.execute(text("""
        SELECT deal_id, stage, entered_at, 
               EXTRACT(EPOCH FROM (NOW() - entered_at))/3600 as duration_hours
        FROM deal_stage_history
        WHERE exited_at IS NULL
        AND EXTRACT(EPOCH FROM (NOW() - entered_at))/3600 > :threshold
        ORDER BY duration_hours DESC
    """), {"threshold": threshold_hours})
    
    bottlenecks = []
    for row in result.fetchall():
        bottlenecks.append(BottleneckAlert(
            deal_id=row[0],
            stage=row[1],
            duration_hours=float(row[3]),
            threshold_hours=threshold_hours
        ))
    
    return bottlenecks


@router.get("/dashboard", response_model=SpeedDashboardData)
async def get_speed_dashboard(
    bank_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """Get complete speed analytics dashboard data."""
    analytics = SpeedAnalytics(db)
    return await analytics.get_dashboard_data(bank_id)


@router.get("/at-risk", response_model=List[DealVelocityMetrics])
async def get_at_risk_deals(
    days_threshold: int = 35,
    db: AsyncSession = Depends(get_db)
):
    """
    Get deals at risk of missing the <40 day target.
    
    These are deals that:
    - Have been open for >35 days
    - Have not received an offer yet
    """
    result = await db.execute(text("""
        SELECT DISTINCT deal_id 
        FROM deal_stage_history dsh
        WHERE NOT EXISTS (
            SELECT 1 FROM deal_stage_history 
            WHERE deal_id = dsh.deal_id AND stage = 'offer_received'
        )
        GROUP BY deal_id
        HAVING EXTRACT(DAY FROM (NOW() - MIN(entered_at))) > :threshold
    """), {"threshold": days_threshold})
    
    analytics = SpeedAnalytics(db)
    at_risk = []
    
    for row in result.fetchall():
        velocity = await analytics.get_deal_velocity(row[0])
        at_risk.append(velocity)
    
    return at_risk


@router.get("/stages")
async def get_stage_definitions():
    """Get all valid deal stages."""
    return {
        "stages": [stage.value for stage in DealStage],
        "target_days": 40,
        "offdeal_benchmark": 45
    }


@router.post("/deal/{deal_id}/block")
async def log_blocking_event(
    deal_id: int,
    event: str,
    db: AsyncSession = Depends(get_db)
):
    """Log a blocking event for the current stage of a deal."""
    await db.execute(text("""
        UPDATE deal_stage_history
        SET blocking_events = blocking_events || :event::jsonb
        WHERE deal_id = :deal_id AND exited_at IS NULL
    """), {"deal_id": deal_id, "event": f'["{event}"]'})
    
    await db.commit()
    return {"status": "logged", "event": event}
