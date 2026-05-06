"""
Pipeline Health Analytics Service

Provides metrics on deal velocity, stage progression, and autopilot effectiveness.
Inspired by OffDeal's speed-focused positioning.
"""

from datetime import datetime, timedelta
from sqlalchemy import select, func, and_, distinct
from sqlalchemy.ext.asyncio import AsyncSession
from database import async_session_maker
from models import DealOpportunity, DealStageHistory, Company
from decimal import Decimal
from typing import Dict, List, Any


class PipelineHealthAnalytics:
    """Calculate pipeline health and velocity metrics."""
    
    async def get_pipeline_health(self, organization_id: str = None) -> Dict[str, Any]:
        """
        Returns pipeline health across all deal stages.
        Includes count, avg duration, autopilot conversion rates.
        """
        async with async_session_maker() as db:
            stages = [
                "PENDING_REVIEW",
                "APPROVED",
                "CONTACTED",
                "QUALIFIED",
                "CLOSED",
                "DEAD",
                "REJECTED"
            ]
            
            pipeline_data = {}
            total_deals = 0
            total_duration = 0
            closed_deals = 0
            
            for stage in stages:
                stage_deals = await self._get_deals_in_stage(db, stage)
                count = len(stage_deals)
                total_deals += count
                
                if count > 0:
                    avg_duration = sum(d.get("duration", 0) for d in stage_deals) / count
                    autopilot_enabled = sum(1 for d in stage_deals if d.get("autopilot", False))
                    total_duration += sum(d.get("duration", 0) for d in stage_deals)
                    
                    if stage == "CLOSED":
                        closed_deals = count
                    
                    pipeline_data[stage] = {
                        "count": count,
                        "avg_duration_days": round(avg_duration / 86400, 1),  # Convert seconds to days
                        "autopilot_enabled_pct": round((autopilot_enabled / count) * 100, 1) if count > 0 else 0
                    }
                else:
                    pipeline_data[stage] = {
                        "count": 0,
                        "avg_duration_days": 0,
                        "autopilot_enabled_pct": 0
                    }
            
            # Calculate overall metrics
            total_duration_days = round(total_duration / 86400, 1) if total_duration > 0 else 0
            autopilot_success_rate = 0
            if closed_deals > 0:
                closed_with_autopilot = await self._count_closed_with_autopilot(db)
                autopilot_success_rate = round((closed_with_autopilot / closed_deals) * 100, 1)
            
            return {
                "summary": {
                    "total_deals": total_deals,
                    "closed_deals": closed_deals,
                    "closed_rate_pct": round((closed_deals / total_deals) * 100, 1) if total_deals > 0 else 0,
                    "median_cycle_days": total_duration_days,
                    "autopilot_success_rate": autopilot_success_rate
                },
                "stages": pipeline_data,
                "generated_at": datetime.utcnow().isoformat() + "Z"
            }
    
    async def get_velocity_metrics(self) -> Dict[str, Any]:
        """
        Returns time-to-X metrics (matching OffDeal's speed focus).
        """
        async with async_session_maker() as db:
            # Time to first interest (PENDING_REVIEW -> APPROVED)
            time_to_approve = await self._calc_stage_transition_time(db, "PENDING_REVIEW", "APPROVED")
            
            # Time to qualified (APPROVED -> QUALIFIED)
            time_to_qualified = await self._calc_stage_transition_time(db, "APPROVED", "QUALIFIED")
            
            # Time to closed (QUALIFIED -> CLOSED)
            time_to_closed = await self._calc_stage_transition_time(db, "QUALIFIED", "CLOSED")
            
            # Total cycle time
            total_cycle = await self._calc_total_cycle_time(db)
            
            # Autopilot acceleration
            autopilot_cycle = await self._calc_cycle_time_by_autopilot(db, True)
            manual_cycle = await self._calc_cycle_time_by_autopilot(db, False)
            acceleration_pct = 0
            if manual_cycle > 0 and autopilot_cycle > 0:
                acceleration_pct = round(((manual_cycle - autopilot_cycle) / manual_cycle) * 100, 1)
            
            return {
                "time_to_first_interest_days": time_to_approve,
                "time_to_qualified_days": time_to_qualified,
                "time_to_closed_days": time_to_closed,
                "total_median_cycle_days": total_cycle,
                "autopilot_acceleration_pct": acceleration_pct,
                "generated_at": datetime.utcnow().isoformat() + "Z"
            }
    
    async def _get_deals_in_stage(self, db: AsyncSession, stage: str) -> List[Dict[str, Any]]:
        """Get all deals in a given stage with duration."""
        result = await db.execute(
            select(
                DealOpportunity.id,
                DealOpportunity.autopilot_enabled,
                DealStageHistory.duration_seconds
            ).outerjoin(
                DealStageHistory,
                and_(
                    DealOpportunity.id == DealStageHistory.deal_id,
                    DealStageHistory.stage == stage
                )
            ).where(DealOpportunity.stage == stage)
        )
        
        deals = []
        for row in result:
            deals.append({
                "id": row[0],
                "autopilot": row[1],
                "duration": row[2] or 0
            })
        return deals
    
    async def _count_closed_with_autopilot(self, db: AsyncSession) -> int:
        """Count deals that closed with autopilot enabled."""
        result = await db.execute(
            select(func.count(DealOpportunity.id)).where(
                and_(
                    DealOpportunity.stage == "CLOSED",
                    DealOpportunity.autopilot_enabled == True
                )
            )
        )
        return result.scalar() or 0
    
    async def _calc_stage_transition_time(self, db: AsyncSession, from_stage: str, to_stage: str) -> float:
        """Calculate median time to transition between two stages."""
        # Simplified: use DealStageHistory to find avg duration in from_stage
        result = await db.execute(
            select(func.avg(DealStageHistory.duration_seconds)).where(
                DealStageHistory.stage == from_stage
            )
        )
        duration_seconds = result.scalar() or 0
        return round(duration_seconds / 86400, 1) if duration_seconds > 0 else 0
    
    async def _calc_total_cycle_time(self, db: AsyncSession) -> float:
        """Calculate total median cycle time from creation to close."""
        result = await db.execute(
            select(
                func.avg(
                    func.extract('epoch', DealOpportunity.created_at) -
                    func.extract('epoch', DealStageHistory.entered_at)
                )
            ).where(
                DealOpportunity.stage == "CLOSED"
            ).join(
                DealStageHistory,
                DealStageHistory.deal_id == DealOpportunity.id
            )
        )
        duration_seconds = result.scalar() or 0
        return round(duration_seconds / 86400, 1) if duration_seconds > 0 else 0
    
    async def _calc_cycle_time_by_autopilot(self, db: AsyncSession, autopilot: bool) -> float:
        """Calculate cycle time for autopilot-enabled vs disabled deals."""
        result = await db.execute(
            select(func.avg(DealStageHistory.duration_seconds)).where(
                and_(
                    DealOpportunity.autopilot_enabled == autopilot,
                    DealOpportunity.stage == "CLOSED"
                )
            ).select_from(DealOpportunity).join(
                DealStageHistory,
                DealStageHistory.deal_id == DealOpportunity.id
            )
        )
        duration_seconds = result.scalar() or 0
        return round(duration_seconds / 86400, 1) if duration_seconds > 0 else 0
