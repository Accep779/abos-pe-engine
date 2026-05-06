"""
Speed Analytics Service - Deal velocity tracking and bottleneck detection
Phase 2: OffDeal Competitive Response

Target: Beat OffDeal's <45 days to offer with <40 days instrumented
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from decimal import Decimal
import json # Added for json.dumps
from sqlalchemy import select, update, text, func, and_, desc # Added desc
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.speed_schemas import (
    StageTransition, StageHistoryEntry, DealVelocityMetrics,
    VelocityBenchmarks, BottleneckAlert, OptimizationOpportunity,
    SpeedDashboardData, DEFAULT_ALERT_RULES, DealStage
)
from services.subsystem_logger import get_logger

logger = get_logger("services.speed_analytics")


class SpeedAnalytics:
    """
    Tracks and optimizes time-to-offer across the entire deal lifecycle.
    Identifies bottlenecks in Inquiry Loops and agent execution.
    
    Phase 2 Deliverable: Instrument entire deal flow to beat OffDeal's <45 days.
    """
    
    def __init__(self, db: AsyncSession):
        self.db = db
        self.bottleneck_threshold_hours = 48  # Flag stages > 48h
        self.target_days = 40  # OffDeal is <45, we aim for <40
    
    async def track_stage_transition(
        self,
        deal_id: int,
        from_stage: Optional[str],
        to_stage: str,
        rm_id: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> StageHistoryEntry:
        """
        Log stage transition and calculate duration of previous stage in seconds.
        """
        now = datetime.utcnow()
        metadata = metadata or {}
        
        # Close previous stage if exists
        if from_stage:
            close_stmt = text("""
                UPDATE deal_stage_history 
                SET exited_at = :now, 
                    duration_seconds = EXTRACT(EPOCH FROM (:now - entered_at))
                WHERE deal_id = :deal_id 
                AND stage = :from_stage 
                AND exited_at IS NULL
            """)
            await self.db.execute(close_stmt, {
                "now": now, 
                "deal_id": deal_id, 
                "from_stage": from_stage
            })
        
        # Open new stage
        insert_stmt = text("""
            INSERT INTO deal_stage_history 
            (deal_id, stage, entered_at, rm_id, metadata_json)
            VALUES (:deal_id, :stage, :now, :rm_id, :metadata)
            RETURNING id, deal_id, stage, entered_at, rm_id
        """)
        result = await self.db.execute(insert_stmt, {
            "deal_id": deal_id,
            "stage": to_stage,
            "now": now,
            "rm_id": rm_id,
            "metadata": json.dumps(metadata) if metadata else None
        })
        
        row = result.fetchone()
        
        # Check for bottleneck on closed stage (>48h)
        if from_stage:
            await self._check_and_alert_bottleneck(deal_id, from_stage)
        
        await self.db.commit()
        
        logger.info(f"Stage transition: Deal {deal_id} [{from_stage}] → [{to_stage}] by {rm_id}")
        
        return StageHistoryEntry(
            id=row[0],
            deal_id=row[1],
            stage=row[2],
            entered_at=row[3],
            rm_id=row[4]
        )
    
    async def get_time_to_offer(self, deal_id: int) -> Optional[timedelta]:
        """
        Calculate total time from deal creation to first offer.
        """
        result = await self.db.execute(text("""
            SELECT 
                MIN(entered_at) as deal_start,
                MIN(CASE WHEN stage = 'offer_received' THEN entered_at END) as first_offer
            FROM deal_stage_history
            WHERE deal_id = :deal_id
        """), {"deal_id": deal_id})
        
        row = result.fetchone()
        if row and row[1]:
            return row[1] - row[0]
        return None
    
    async def get_deal_velocity(self, deal_id: int) -> DealVelocityMetrics:
        """
        Get comprehensive velocity metrics for a single deal.
        """
        result = await self.db.execute(text("""
            SELECT stage, entered_at, exited_at, duration_seconds
            FROM deal_stage_history
            WHERE deal_id = :deal_id
            ORDER BY entered_at
        """), {"deal_id": deal_id})
        
        stages_list = result.fetchall()
        
        if not stages_list:
            return DealVelocityMetrics(
                deal_id=deal_id,
                total_days_elapsed=0,
                current_stage="unknown",
                stages_completed=0
            )
        
        first_entry = stages_list[0][1]
        last_entry = stages_list[-1]
        current_stage = last_entry[0]
        
        total_elapsed = (datetime.utcnow() - first_entry).total_seconds() / (24 * 3600)
        
        # Find bottlenecks (stages > 48h = 172800s)
        bottlenecks = [
            {"stage": row[0], "duration_hours": round(float(row[3]) / 3600, 2)}
            for row in stages_list 
            if row[3] and float(row[3]) > 172800
        ]
        
        # Check for offer
        time_to_offer = await self.get_time_to_offer(deal_id)
        
        # Check if at risk (>35 days, no offer)
        is_at_risk = total_elapsed > 35 and time_to_offer is None
        
        return DealVelocityMetrics(
            deal_id=deal_id,
            total_days_elapsed=round(total_elapsed, 2),
            time_to_first_offer_days=round(time_to_offer.total_seconds() / (24 * 3600), 2) if time_to_offer else None,
            current_stage=current_stage,
            stages_completed=len([s for s in stages_list if s[2] is not None]),
            bottlenecks=bottlenecks,
            is_at_risk=is_at_risk
        )
    
    async def get_velocity_benchmarks(self, period_days: int = 30) -> VelocityBenchmarks:
        """
        Aggregate metrics for speed dashboard.
        """
        result = await self.db.execute(text(f"""
            SELECT 
                AVG(CASE WHEN stage = 'profiling' THEN duration_seconds END) as avg_profiling,
                AVG(CASE WHEN stage = 'matching' THEN duration_seconds END) as avg_matching,
                AVG(CASE WHEN stage = 'buyer_outreach' THEN duration_seconds END) as avg_outreach,
                AVG(CASE WHEN stage IN ('nda_pending', 'nda_signed') THEN duration_seconds END) as avg_nda,
                COUNT(CASE WHEN duration_seconds > 172800 THEN 1 END) as bottleneck_count
            FROM deal_stage_history
            WHERE entered_at > NOW() - INTERVAL '{period_days} days'
        """))
        
        row = result.fetchone()
        
        # Calculate avg time to offer separately
        offer_result = await self.db.execute(text(f"""
            SELECT AVG(EXTRACT(DAY FROM (offer_time - start_time))) as avg_days
            FROM (
                SELECT 
                    deal_id,
                    MIN(entered_at) as start_time,
                    MIN(CASE WHEN stage = 'offer_received' THEN entered_at END) as offer_time
                FROM deal_stage_history
                WHERE entered_at > NOW() - INTERVAL '{period_days} days'
                GROUP BY deal_id
                HAVING MIN(CASE WHEN stage = 'offer_received' THEN entered_at END) IS NOT NULL
            ) subq
        """))
        
        offer_row = offer_result.fetchone()
        
        return VelocityBenchmarks(
            avg_profiling_hours=float(row[0] or 0) / 3600,
            avg_matching_hours=float(row[1] or 0) / 3600,
            avg_outreach_hours=float(row[2] or 0) / 3600,
            avg_nda_hours=float(row[3] or 0) / 3600,
            avg_time_to_offer_days=float(offer_row[0] or 0) if offer_row else 0,
            bottleneck_count=row[4] or 0,
            period_days=period_days
        )
    
    async def identify_optimization_opportunities(
        self, 
        limit: int = 5
    ) -> List[OptimizationOpportunity]:
        """
        AI-driven bottleneck analysis.
        Find patterns in slow stages and recommend optimizations.
        """
        # Find common blocking events from JSONB blocking_events
        result = await self.db.execute(text("""
            SELECT 
                stage,
                jsonb_array_elements_text(blocking_events) as event,
                COUNT(*) as frequency,
                AVG(duration_seconds) as avg_delay_s
            FROM deal_stage_history
            WHERE duration_seconds > 86400 -- > 24h
            AND entered_at > NOW() - INTERVAL '30 days'
            GROUP BY stage, event
            ORDER BY frequency DESC
            LIMIT :limit
        """), {"limit": limit})
        
        opportunities = []
        for row in result.fetchall():
            stage, event, frequency, avg_delay_s = row
            avg_delay_h = float(avg_delay_s) / 3600
            
            # Generate recommendation based on pattern
            recommendation = self._generate_recommendation(stage, event, avg_delay_h)
            
            opportunities.append(OptimizationOpportunity(
                blocking_event=event or f"{stage}_general_delay",
                frequency=frequency,
                avg_delay_hours=round(avg_delay_h, 2),
                recommendation=recommendation,
                estimated_savings_hours=round(avg_delay_h * 0.3, 2)
            ))
        
        return opportunities
    
    async def get_dashboard_data(self, bank_id: Optional[str] = None) -> SpeedDashboardData:
        """
        Complete speed analytics dashboard data.
        """
        benchmarks = await self.get_velocity_benchmarks()
        
        # Get active deals (not closed/rejected)
        active_deals_result = await self.db.execute(text("""
            SELECT DISTINCT deal_id 
            FROM deal_stage_history
            WHERE stage NOT IN ('closed', 'rejected', 'withdrawn')
            AND entered_at > NOW() - INTERVAL '90 days'
        """))
        
        active_deal_ids = [row[0] for row in active_deals_result.fetchall()]
        
        active_deals = []
        bottlenecks = []
        
        for deal_id in active_deal_ids[:50]:
            velocity = await self.get_deal_velocity(deal_id)
            active_deals.append(velocity)
            
            if velocity.bottlenecks:
                for bn in velocity.bottlenecks:
                    bottlenecks.append(BottleneckAlert(
                        deal_id=deal_id,
                        stage=bn["stage"],
                        duration_hours=bn["duration_hours"]
                    ))
        
        optimization_opportunities = await self.identify_optimization_opportunities()
        
        return SpeedDashboardData(
            benchmarks=benchmarks,
            active_deals=active_deals,
            bottlenecks=bottlenecks,
            optimization_opportunities=optimization_opportunities,
            target_days=self.target_days
        )
    
    async def _check_and_alert_bottleneck(
        self, 
        deal_id: int, 
        stage: str
    ):
        """
        Check if the closed stage was a bottleneck (>48h) and trigger alerts.
        """
        result = await self.db.execute(text("""
            SELECT duration_seconds 
            FROM deal_stage_history
            WHERE deal_id = :deal_id AND stage = :stage
            ORDER BY entered_at DESC
            LIMIT 1
        """), {"deal_id": deal_id, "stage": stage})
        
        row = result.fetchone()
        if row and row[0] and float(row[0]) > 172800:
            logger.warning(
                f"Bottleneck detected: Deal {deal_id} spent {float(row[0])/3600:.1f}h in {stage} "
                f"(threshold: {self.bottleneck_threshold_hours}h)"
            )
    
    def _generate_recommendation(
        self, 
        stage: str, 
        event: str, 
        avg_delay_h: float
    ) -> str:
        """
        Generate optimization recommendation based on bottleneck pattern.
        """
        recommendations = {
            "profiling": f"Enable predictive warmup at 60% confidence to reduce profiling time by {avg_delay_h * 0.4:.0f}h",
            "matching": f"Run parallel inquiry loops to cut matching time. Current avg: {avg_delay_h:.0f}h",
            "buyer_outreach": f"Pre-warm buyer universe during profiling. Estimated savings: {avg_delay_h * 0.3:.0f}h",
            "nda_pending": f"Implement automated NDA follow-ups after 24h. Current avg wait: {avg_delay_h:.0f}h",
        }
        
        return recommendations.get(
            event, 
            f"Review {event} stage workflow. Average delay: {avg_delay_h:.0f}h exceeds target"
        )

    async def get_rejection_insights(self, period_days: int = 30) -> List[Dict[str, Any]]:
        """
        Analyze rejection patterns to power the FailureReflector and Learning Dashboard.
        """
        since = datetime.utcnow() - timedelta(days=period_days)
        result = await self.db.execute(text("""
            SELECT 
                rejection_category,
                COUNT(*) as count,
                AVG(duration_seconds) / 3600 as avg_hours_to_rejection
            FROM deal_stage_history
            WHERE outcome_category = 'rejection'
            AND entered_at >= :since
            GROUP BY rejection_category
            ORDER BY count DESC
        """), {"since": since})
        
        return [
            {"category": row[0], "count": row[1], "avg_hours": round(float(row[2]), 2)}
            for row in result.fetchall()
        ]

    async def get_recovery_success_rate(self, period_days: int = 30) -> Dict[str, Any]:
        """
        Measure the effectiveness of AI autonomous recovery vs manual intervention.
        """
        since = datetime.utcnow() - timedelta(days=period_days)
        result = await self.db.execute(text("""
            SELECT 
                COUNT(*) as total_recoveries,
                COUNT(CASE WHEN recovery_success = TRUE THEN 1 END) as successful_recoveries
            FROM deal_stage_history
            WHERE stage = 'RECOVERY'
            AND entered_at >= :since
        """), {"since": since})
        
        row = result.fetchone()
        total = row[0] or 0
        success = row[1] or 0
        rate = (success / total * 100) if total > 0 else 0
        
        return {
            "total_attempts": total,
            "success_rate_percent": round(rate, 2),
            "period_days": period_days
        }


def get_speed_analytics(db: AsyncSession) -> SpeedAnalytics:
    """Factory function for speed analytics."""
    return SpeedAnalytics(db)
