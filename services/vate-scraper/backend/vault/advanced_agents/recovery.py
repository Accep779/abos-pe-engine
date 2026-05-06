"""
Recovery and Self-Healing System

When the AI encounters ambiguity or low confidence, it:
1. Pauses autonomous action
2. Requests clarification from human supervisor
3. Receives guidance
4. Continues autonomously with adjusted parameters

This is the "self-healing" capability that makes the system truly autonomous.
"""

from typing import Optional, Dict, Any, List
from datetime import datetime
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from models import DealOpportunity, ThoughtLog, AIPreference
from database import async_session_maker
from services.socket_manager import socket_manager
import logging

logger = logging.getLogger(__name__)


class DealRecoveryAgent(BaseVateAgent):
    """
    Handles recovery when AI encounters situations it can't resolve autonomously.
    Manages the human-AI collaboration loop.
    """

    def __init__(self):
        identity = AgentIdentity(
            agent_id="RECOVERY_AGENT_v1",
            supervisor_id="SYSTEM",
            autonomy_level=AutonomyLevel.SEMI_AUTONOMOUS  # Requires human input
        )
        super().__init__(identity)
        self._pending_clarifications: Dict[int, Dict] = {}  # deal_id -> clarification_request

    async def check_recovery_needed(self, deal_id: int) -> Optional[Dict]:
        """
        Check if a deal needs recovery intervention.
        Called by DealManagerAgent when confidence is low.

        Returns clarification request if needed, None if deal can proceed.
        """
        async with async_session_maker() as db:
            self.db = db

            result = await db.execute(
                select(DealOpportunity).where(DealOpportunity.id == deal_id)
            )
            deal = result.scalar_one_or_none()

            if not deal:
                return None

            confidence = float(deal.match_score)

            # Determine what kind of recovery is needed
            if confidence < 0.40:
                return await self._create_rejection_review(deal)
            elif confidence < 0.60:
                return await self._create_match_review(deal)
            elif confidence < 0.75:
                return await self._create_data_enrichment_request(deal)

            return None

    async def _create_rejection_review(self, deal: DealOpportunity) -> Dict:
        """Deal has very low confidence - likely reject but ask human first."""
        clarification = {
            "deal_id": deal.id,
            "type": "REJECTION_REVIEW",
            "urgency": "high",
            "question": f"AI confidence is very low ({deal.match_score:.0%}). Should this deal be rejected?",
            "context": "Poor semantic match between buyer and seller profiles",
            "options": [
                {"id": "reject", "label": "Reject - poor fit", "action": "reject"},
                {"id": "review", "label": "Manual review needed", "action": "manual"},
                {"id": "rematch", "label": "Try rematching", "action": "rematch"}
            ],
            "auto_reject_at": (datetime.utcnow() + timedelta(hours=24)).isoformat()
        }

        await self._emit_clarification(deal, clarification)
        self._pending_clarifications[deal.id] = clarification

        await self.log_thought(
            f"Created rejection review for deal {deal.id} (score: {deal.match_score:.0%})",
            stage="RECOVERY",
            deal_id=deal.id,
            confidence=float(deal.match_score)
        )

        return clarification

    async def _create_match_review(self, deal: DealOpportunity) -> Dict:
        """Deal has marginal confidence - human should verify."""
        clarification = {
            "deal_id": deal.id,
            "type": "MATCH_REVIEW",
            "urgency": "medium",
            "question": f"AI confidence is borderline ({deal.match_score:.0%}). Please review this match:",
            "context": f"Match between {deal.seller_id} and {deal.buyer_id}",
            "rationale": deal.rationale,
            "options": [
                {"id": "approve", "label": "Approve - good fit", "action": "approve"},
                {"id": "reject", "label": "Reject - not aligned", "action": "reject"},
                {"id": "modify", "label": "Modify match score", "action": "modify"}
            ]
        }

        await self._emit_clarification(deal, clarification)
        self._pending_clarifications[deal.id] = clarification

        await self.log_thought(
            f"Created match review for deal {deal.id} (score: {deal.match_score:.0%})",
            stage="RECOVERY",
            deal_id=deal.id,
            confidence=float(deal.match_score)
        )

        return clarification

    async def _create_data_enrichment_request(self, deal: DealOpportunity) -> Dict:
        """Deal needs more data to make good decision."""
        clarification = {
            "deal_id": deal.id,
            "type": "DATA_ENRICHMENT",
            "urgency": "low",
            "question": "Insufficient data for confident matching. Enrich company profiles?",
            "context": "Missing revenue, industry, or profile data",
            "options": [
                {"id": "enrich", "label": "Auto-enrich profiles", "action": "enrich"},
                {"id": "manual", "label": "Manual data entry", "action": "manual"},
                {"id": "skip", "label": "Skip this match", "action": "skip"}
            ]
        }

        await self._emit_clarification(deal, clarification)
        self._pending_clarifications[deal.id] = clarification

        return clarification

    async def _emit_clarification(self, deal: DealOpportunity, clarification: Dict):
        """Send clarification request to assigned RM via Socket.IO."""
        if not deal.assigned_rm:
            return

        await socket_manager.emit_to_user(
            deal.assigned_rm,
            "clarification_needed",
            {
                **clarification,
                "timestamp": datetime.utcnow().isoformat(),
                "seller_id": deal.seller_id,
                "buyer_id": deal.buyer_id
            }
        )

    async def process_clarification(
        self,
        deal_id: int,
        response: str,
        rm_id: str,
        metadata: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Process human response to clarification request.
        This is where the system "heals" and continues autonomously.
        """
        async with async_session_maker() as db:
            self.db = db

            result = await db.execute(
                select(DealOpportunity).where(DealOpportunity.id == deal_id)
            )
            deal = result.scalar_one_or_none()

            if not deal:
                return {"error": "Deal not found"}

            # Log the human guidance
            await self.log_thought(
                f"Received clarification from {rm_id}: {response}",
                stage="RECOVERY_RESPONSE",
                deal_id=deal_id,
                confidence=1.0,
                metadata={"response": response, "rm_id": rm_id}
            )

            # Take autonomous action based on response
            action_result = await self._execute_recovery_action(deal, response, rm_id, metadata)

            # Learn from this interaction
            await self._learn_from_clarification(deal, response, rm_id)

            # Clear pending clarification
            self._pending_clarifications.pop(deal_id, None)

            return {
                "status": "success",
                "action_taken": action_result,
                "deal_id": deal_id
            }

    async def _execute_recovery_action(
        self,
        deal: DealOpportunity,
        response: str,
        rm_id: str,
        metadata: Optional[Dict]
    ) -> str:
        """Execute the appropriate action based on human guidance."""
        from services.deal_flow import get_deal_flow

        flow = get_deal_flow(self.db)

        if response == "approve":
            # Human approved despite low AI confidence
            await flow.transition_deal(
                deal_id=deal.id,
                new_stage="APPROVED",
                rm_id=rm_id,
                notes="Approved via clarification request (low AI confidence)",
                metadata={"source": "recovery_agent", "ai_confidence": float(deal.match_score)}
            )

            # Boost the match score slightly based on human validation
            deal.match_score = min(0.75, float(deal.match_score) + 0.15)
            await self.db.commit()

            return "approved"

        elif response == "reject":
            await flow.transition_deal(
                deal_id=deal.id,
                new_stage="REJECTED",
                rm_id=rm_id,
                notes="Rejected via clarification request",
                outcome_category="failure",
                rejection_reason="Low match confidence + human review"
            )
            return "rejected"

        elif response == "rematch":
            # Trigger rematching with different parameters
            from services.matcher import get_matcher
            matcher = get_matcher()

            # Try to find better matches
            new_matches = await matcher.find_matching_buyers(
                deal.seller_id,
                limit=5,
                min_score=0.5  # Lower threshold for rematch
            )

            if new_matches and new_matches[0]["match_score"] > float(deal.match_score):
                # Found better match, update deal
                best = new_matches[0]
                deal.buyer_id = best["buyer_id"]
                deal.match_score = best["match_score"] / 100
                deal.rationale = best.get("rationale", "Rematched via recovery")
                await self.db.commit()

                return f"rematched_to_{best['buyer_id']}"

            return "rematch_failed_no_better_matches"

        elif response == "enrich":
            # Trigger profile enrichment
            from tasks import profile_company_task
            profile_company_task.delay(deal.seller_id, "recovery_enrichment")
            return "enrichment_triggered"

        elif response == "modify":
            # Human wants to adjust the match score
            new_score = metadata.get("new_score", 0.75) if metadata else 0.75
            deal.match_score = new_score
            await self.db.commit()
            return f"score_modified_to_{new_score}"

        return "unknown_action"

    async def _learn_from_clarification(
        self,
        deal: DealOpportunity,
        response: str,
        rm_id: str
    ):
        """Learn from human feedback to improve future matching."""
        # Store preference for this RM
        preference = AIPreference(
            rm_id=rm_id,
            preference_type="recovery_pattern",
            preference_key=f"low_confidence_{deal.seller_id[:10]}",
            preference_value={
                "response": response,
                "match_score": float(deal.match_score),
                "seller_industry": deal.seller_id,  # Would extract actual industry
                "buyer_type": deal.buyer_id  # Would extract actual buyer type
            },
            learned_from_deal_id=deal.id,
            confidence=0.7
        )

        self.db.add(preference)
        await self.db.commit()

        await self.log_thought(
            f"Learned from clarification: RM {rm_id} typically {response}s deals with "
            f"score {deal.match_score:.0%}",
            stage="LEARNING",
            deal_id=deal.id,
            confidence=0.7
        )

    def get_pending_clarifications(self) -> Dict[int, Dict]:
        """Get all pending clarification requests."""
        return self._pending_clarifications.copy()


# Singleton instance
_recovery_agent: Optional[DealRecoveryAgent] = None


def get_recovery_agent() -> DealRecoveryAgent:
    """Get or create the recovery agent singleton."""
    global _recovery_agent
    if _recovery_agent is None:
        _recovery_agent = DealRecoveryAgent()
    return _recovery_agent
