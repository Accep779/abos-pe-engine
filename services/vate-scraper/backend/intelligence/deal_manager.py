"""
Simple Deal Matching Engine

MVP Version: Just matching and recommendation, no autonomy.

Workflow:
1. Bank uploads companies
2. AI finds matches using vector similarity
3. Presents to human for approval
4. Human clicks approve/reject

No auto-advance. No multi-agent. No autonomy.
Just smart matching with human control.
"""

from typing import List, Dict, Any, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from models import DealOpportunity, Company
from services.matcher import get_matcher
from services.thought_logger import ThoughtLogger
import logging

logger = logging.getLogger(__name__)


class SimpleDealManager:
    """
    Simple matching engine.
    Does one thing well: find the best matches for a seller.
    """

    async def find_matches_for_seller(
        self,
        db: AsyncSession,
        seller_id: str,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Find matching buyers for a seller.
        Returns matches with scores and rationale.
        """
        logger.info(f"Finding matches for seller: {seller_id}")

        matcher = get_matcher()
        matches = await matcher.find_matching_buyers(seller_id, limit=limit)

        # Log the matching activity
        thought_logger = ThoughtLogger(db)
        await thought_logger.log_thought(
            agent_id="SimpleMatcher",
            thought=f"Found {len(matches)} potential buyers for {seller_id}",
            deal_id=None,
            stage="MATCHING",
            confidence=0.85
        )

        return matches

    async def create_deal_from_match(
        self,
        db: AsyncSession,
        seller_id: str,
        buyer_id: str,
        match_score: float,
        rationale: str
    ) -> DealOpportunity:
        """
        Create a deal opportunity from a match.
        This goes to human review queue.
        """
        deal = DealOpportunity(
            seller_id=seller_id,
            buyer_id=buyer_id,
            match_score=match_score,
            stage="PENDING_REVIEW",
            synergy_type="STRATEGIC",
            rationale=rationale,
            confidence_score=match_score,
            autopilot_enabled=False,  # Never auto - human must approve
            human_approved=None  # NULL = waiting for human
        )

        db.add(deal)
        await db.flush()

        logger.info(f"Created deal {deal.id} for human review")

        return deal

    async def get_deals_pending_review(
        self,
        db: AsyncSession,
        limit: int = 50
    ) -> List[DealOpportunity]:
        """Get all deals waiting for human approval."""
        result = await db.execute(
            select(DealOpportunity)
            .where(DealOpportunity.human_approved.is_(None))
            .where(DealOpportunity.stage == "PENDING_REVIEW")
            .order_by(DealOpportunity.match_score.desc())
            .limit(limit)
        )
        return result.scalars().all()

    async def approve_deal(
        self,
        db: AsyncSession,
        deal_id: int,
        rm_id: str,
        notes: Optional[str] = None
    ) -> DealOpportunity:
        """Human approves a deal."""
        result = await db.execute(
            select(DealOpportunity).where(DealOpportunity.id == deal_id)
        )
        deal = result.scalar_one_or_none()

        if not deal:
            raise ValueError(f"Deal {deal_id} not found")

        deal.human_approved = True
        deal.stage = "APPROVED"
        deal.assigned_rm = rm_id
        deal.rm_notes = notes or f"Approved by {rm_id}"

        await db.commit()

        logger.info(f"Deal {deal_id} approved by {rm_id}")

        return deal

    async def reject_deal(
        self,
        db: AsyncSession,
        deal_id: int,
        rm_id: str,
        reason: str
    ) -> DealOpportunity:
        """Human rejects a deal."""
        result = await db.execute(
            select(DealOpportunity).where(DealOpportunity.id == deal_id)
        )
        deal = result.scalar_one_or_none()

        if not deal:
            raise ValueError(f"Deal {deal_id} not found")

        deal.human_approved = False
        deal.stage = "REJECTED"
        deal.assigned_rm = rm_id
        deal.rm_notes = f"Rejected by {rm_id}: {reason}"

        await db.commit()

        logger.info(f"Deal {deal_id} rejected by {rm_id}")

        return deal


# Singleton
_manager: Optional[SimpleDealManager] = None


def get_deal_manager() -> SimpleDealManager:
    """Get the simple deal manager."""
    global _manager
    if _manager is None:
        _manager = SimpleDealManager()
    return _manager
