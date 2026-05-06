"""
Buyer Engagement Scoring Service

Ranks external buyers by engagement level (likelihood to move deals forward).
Helps RMs allocate bandwidth to high-intent buyers.
"""

from datetime import datetime, timedelta
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from database import async_session_maker
from models import ExternalBuyer, DealOpportunity, DealStageHistory
from typing import Dict, List, Any
from decimal import Decimal


class BuyerEngagementScorer:
    """Score buyers by their engagement and response patterns."""
    
    async def score_all_buyers(self) -> List[Dict[str, Any]]:
        """Calculate engagement scores for all external buyers."""
        async with async_session_maker() as db:
            result = await db.execute(
                select(ExternalBuyer).order_by(ExternalBuyer.created_at.desc())
            )
            buyers = result.scalars().all()
            
            scored_buyers = []
            for buyer in buyers:
                score = await self.score_buyer(db, buyer.id)
                score["buyer_name"] = buyer.name
                score["buyer_type"] = buyer.buyer_type
                scored_buyers.append(score)
            
            # Sort by engagement score (descending)
            scored_buyers.sort(key=lambda x: x["engagement_score"], reverse=True)
            
            return {
                "scores": scored_buyers,
                "generated_at": datetime.utcnow().isoformat() + "Z"
            }
    
    async def score_buyer(self, db: AsyncSession, buyer_id: int) -> Dict[str, Any]:
        """
        Calculate engagement score for a single buyer.
        Factors:
        - Number of deals in pipeline (higher = more engaged)
        - Conversion rate (closed / offered)
        - Avg days to decision (lower = faster, more engaged)
        - Recency (recent activity = more engaged)
        """
        
        # Metrics
        deals_offered = await self._count_deals_offered(db, buyer_id)
        deals_closed = await self._count_deals_closed(db, buyer_id)
        avg_days_to_decision = await self._calc_avg_decision_time(db, buyer_id)
        last_activity = await self._get_last_activity_date(db, buyer_id)
        
        # Engagement formula
        conversion_rate = (deals_closed / deals_offered) if deals_offered > 0 else 0
        
        # Recency score (0-1, decays over 90 days)
        recency_score = 1.0
        if last_activity:
            days_since = (datetime.utcnow() - last_activity).days
            if days_since > 90:
                recency_score = 0.3  # Stale
            elif days_since > 30:
                recency_score = 0.7  # Medium
            # else: 1.0 (fresh)
        
        # Speed score (0-1, normalized to 30-day target)
        speed_score = 1.0
        if avg_days_to_decision > 0:
            target_days = 30
            if avg_days_to_decision > target_days:
                speed_score = max(0.3, 1.0 - (avg_days_to_decision - target_days) / 60)
            else:
                speed_score = min(1.0, (target_days / avg_days_to_decision))
        
        # Composite engagement score (0-100)
        # Weight: conversion (40%) + speed (35%) + recency (25%)
        engagement_score = (
            conversion_rate * 0.4 * 100 +
            speed_score * 0.35 * 100 +
            recency_score * 0.25 * 100
        )
        
        # Engagement tier
        if engagement_score >= 75:
            tier = "high"
        elif engagement_score >= 50:
            tier = "medium"
        else:
            tier = "low"
        
        return {
            "buyer_id": buyer_id,
            "engagement_score": round(engagement_score, 1),
            "engagement_tier": tier,
            "metrics": {
                "deals_offered": deals_offered,
                "deals_closed": deals_closed,
                "conversion_rate_pct": round(conversion_rate * 100, 1),
                "avg_days_to_decision": round(avg_days_to_decision, 1),
                "last_activity_days_ago": (datetime.utcnow() - last_activity).days if last_activity else None
            }
        }
    
    async def _count_deals_offered(self, db: AsyncSession, buyer_id: int) -> int:
        """Count deals offered to this buyer."""
        result = await db.execute(
            select(func.count(DealOpportunity.id)).where(
                DealOpportunity.buyer_id == buyer_id
            )
        )
        return result.scalar() or 0
    
    async def _count_deals_closed(self, db: AsyncSession, buyer_id: int) -> int:
        """Count deals closed by this buyer."""
        result = await db.execute(
            select(func.count(DealOpportunity.id)).where(
                and_(
                    DealOpportunity.buyer_id == buyer_id,
                    DealOpportunity.stage == "CLOSED"
                )
            )
        )
        return result.scalar() or 0
    
    async def _calc_avg_decision_time(self, db: AsyncSession, buyer_id: int) -> float:
        """Calculate average days from APPROVED to CONTACTED for this buyer."""
        # Query DealStageHistory directly for accurate stage duration
        result = await db.execute(
            select(func.avg(DealStageHistory.duration_seconds))
            .join(DealOpportunity, DealStageHistory.deal_id == DealOpportunity.id)
            .where(
                and_(
                    DealOpportunity.buyer_id == str(buyer_id),
                    DealOpportunity.stage == "CONTACTED",
                    DealStageHistory.stage == "APPROVED"
                )
            )
        )
        duration_seconds = result.scalar() or 0
        return duration_seconds / 86400 if duration_seconds > 0 else 0  # Convert to days

    async def _get_last_activity_date(self, db: AsyncSession, buyer_id: int) -> datetime | None:
        """Get the most recent deal activity for this buyer."""
        result = await db.execute(
            select(func.max(DealOpportunity.last_activity_at))
            .where(DealOpportunity.buyer_id == str(buyer_id))
        )
        return result.scalar()
