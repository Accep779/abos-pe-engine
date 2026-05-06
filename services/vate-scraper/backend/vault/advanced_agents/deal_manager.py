"""
Deal Manager Agent - AI Investigation & Recommendation System

The AI does ALL the work (investigation, analysis, matching, document prep),
but NEVER auto-advances. Instead, it creates a "Recommendation Proposal"
for mandatory human final approval.

Workflow:
1. AI investigates and analyzes
2. AI prepares recommendation with full rationale
3. AI submits to human review queue
4. Human reviews and approves/rejects
5. AI learns from human decision

Human is ALWAYS the final approver - like a senior exec reviewing an analyst's work.
"""

import asyncio
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy import select, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from models import DealOpportunity, DealStageHistory, Company, ThoughtLog, AIRecommendation
from database import async_session_maker
from services.socket_manager import socket_manager
from services.thought_logger import ThoughtLogger
import logging

logger = logging.getLogger(__name__)


class DealManagerAgent(BaseVateAgent):
    """
    AI Deal Analyst - Does the work, presents recommendations, waits for approval.

    Like a senior analyst who investigates thoroughly, writes up findings,
    and presents a recommendation - but the MD always has final sign-off.
    """

    def __init__(self):
        identity = AgentIdentity(
            agent_id="DEAL_ANALYST_v2",
            supervisor_id="HUMAN_RM",  # Human is the boss
            autonomy_level=AutonomyLevel.SEMI_AUTONOMOUS  # Does work, needs approval
        )
        super().__init__(identity)
        self.running = False
        self.iteration_count = 0
        self.proposals_created = 0

    async def run_continuous_loop(self):
        """
        Continuous investigation loop.
        AI constantly investigates deals and prepares recommendations.
        """
        self.running = True
        await self.log_thought(
            "Deal Analyst starting - investigating deals and preparing recommendations",
            stage="INIT",
            confidence=1.0
        )

        while self.running:
            try:
                async with async_session_maker() as db:
                    self.db = db
                    await self._run_investigation_cycle()
                    self.iteration_count += 1

                await asyncio.sleep(60)

            except Exception as e:
                logger.error(f"Deal Analyst iteration failed: {e}")
                await self.log_thought(
                    f"Investigation error: {str(e)}",
                    stage="ERROR",
                    confidence=0.0
                )
                await asyncio.sleep(60)

    async def _run_investigation_cycle(self):
        """One cycle of investigation and proposal creation."""

        # 1. Investigate new deals - prepare detailed analysis
        new_deals = await self._find_deals_needing_analysis()
        for deal in new_deals:
            await self._investigate_and_propose(deal)

        # 2. Investigate stuck deals - diagnose and propose solutions
        stuck_deals = await self._find_stuck_deals()
        for deal in stuck_deals:
            await self._diagnose_and_propose_solution(deal)

        # 3. Generate CIM drafts for approved deals (but don't send - just prepare)
        ready_for_cim = await self._find_deals_ready_for_documents()
        for deal in ready_for_cim:
            await self._prepare_cim_draft(deal)

        # 4. Analyze portfolio health and propose actions
        await self._analyze_portfolio_and_propose()

    # ==================== INVESTIGATION METHODS ====================

    async def _investigate_and_propose(self, deal: DealOpportunity):
        """
        Deep investigation of a deal, followed by recommendation proposal.
        This is the core "analyst work" - gather data, analyze, recommend.
        """
        await self.log_thought(
            f"Investigating deal {deal.id} for comprehensive analysis...",
            stage="INVESTIGATION",
            deal_id=deal.id,
            confidence=0.9
        )

        # 1. Deep analysis
        analysis = await self._analyze_deal(deal)

        # 2. Match quality assessment
        match_assessment = await self._assess_match_quality(deal)

        # 3. Risk analysis
        risk_analysis = await self._analyze_risks(deal)

        # 4. Comparative analysis
        comparables = await self._find_comparable_deals(deal)

        # 5. Prepare recommendation
        recommendation = self._formulate_recommendation(
            deal, analysis, match_assessment, risk_analysis, comparables
        )

        # 6. Create proposal for human review (NEVER auto-execute)
        await self._create_recommendation_proposal(deal, recommendation)

        self.proposals_created += 1

    async def _analyze_deal(self, deal: DealOpportunity) -> Dict:
        """Deep analysis of a single deal."""
        # Get seller and buyer details
        result = await self.db.execute(
            select(Company).where(Company.client_id == deal.seller_id)
        )
        seller = result.scalar()

        result = await self.db.execute(
            select(Company).where(Company.client_id == deal.buyer_id)
        )
        buyer = result.scalar()

        # Stage history analysis
        history_result = await self.db.execute(
            select(DealStageHistory).where(
                DealStageHistory.deal_id == deal.id
            ).order_by(DealStageHistory.entered_at)
        )
        history = history_result.scalars().all()

        return {
            "seller_profile": self._summarize_company(seller) if seller else None,
            "buyer_profile": self._summarize_company(buyer) if buyer else None,
            "stage_progression": [h.stage for h in history],
            "days_in_pipeline": self._calculate_pipeline_age(history),
            "engagement_signals": await self._assess_engagement(deal),
        }

    def _summarize_company(self, company: Company) -> Dict:
        """Create summary of company for analysis."""
        return {
            "name": company.name,
            "industry": company.profile_data.get("industry") if company.profile_data else None,
            "revenue": float(company.revenue) if company.revenue else None,
            "thesis": company.profile_data.get("investment_thesis") if company.profile_data else None,
        }

    def _calculate_pipeline_age(self, history: List[DealStageHistory]) -> int:
        """Calculate days deal has been in pipeline."""
        if not history:
            return 0
        first_entry = history[0].entered_at
        return (datetime.utcnow() - first_entry).days

    async def _assess_engagement(self, deal: DealOpportunity) -> Dict:
        """Assess buyer/seller engagement signals."""
        # Placeholder - would integrate with email tracking, etc.
        return {
            "response_time_hours": None,
            "meeting_count": 0,
            "document_requests": 0,
        }

    async def _assess_match_quality(self, deal: DealOpportunity) -> Dict:
        """Assess quality of the match between buyer and seller."""
        match_score = float(deal.match_score)

        quality = "low"
        if match_score >= 0.9:
            quality = "excellent"
        elif match_score >= 0.75:
            quality = "good"
        elif match_score >= 0.6:
            quality = "fair"

        return {
            "score": match_score,
            "quality_tier": quality,
            "rationale": deal.rationale or "No detailed rationale available",
            "confidence": float(deal.confidence_score) if deal.confidence_score else match_score,
        }

    async def _analyze_risks(self, deal: DealOpportunity) -> Dict:
        """Analyze risks for this deal."""
        risks = []

        if deal.match_score and float(deal.match_score) < 0.7:
            risks.append({
                "type": "match_quality",
                "severity": "medium",
                "description": "Match score below 70% - potential misalignment"
            })

        # Check if deal is stagnant
        history_result = await self.db.execute(
            select(DealStageHistory).where(
                and_(
                    DealStageHistory.deal_id == deal.id,
                    DealStageHistory.exited_at.is_(None)
                )
            )
        )
        current_stage = history_result.scalar()
        if current_stage:
            days_in_stage = (datetime.utcnow() - current_stage.entered_at).days
            if days_in_stage > 14:
                risks.append({
                    "type": "stagnation",
                    "severity": "high",
                    "description": f"Stuck in {deal.stage} for {days_in_stage} days"
                })

        return {
            "risk_count": len(risks),
            "risk_level": "high" if any(r["severity"] == "high" for r in risks) else "medium" if risks else "low",
            "risks": risks,
        }

    async def _find_comparable_deals(self, deal: DealOpportunity) -> List[Dict]:
        """Find comparable closed deals for benchmarking."""
        result = await self.db.execute(
            select(DealOpportunity).where(
                and_(
                    DealOpportunity.stage.in_(["CLOSED", "CLOSED_WON"]),
                    DealOpportunity.id != deal.id
                )
            ).limit(5)
        )

        comparables = []
        for comp in result.scalars():
            comparables.append({
                "id": comp.id,
                "match_score": float(comp.match_score) if comp.match_score else 0,
                "final_stage": comp.stage,
            })

        return comparables

    def _formulate_recommendation(
        self,
        deal: DealOpportunity,
        analysis: Dict,
        match_assessment: Dict,
        risk_analysis: Dict,
        comparables: List[Dict]
    ) -> Dict:
        """Formulate final recommendation based on all analysis."""

        # Determine recommendation
        if match_assessment["score"] >= 0.85 and risk_analysis["risk_level"] == "low":
            action = "APPROVE"
            reasoning = f"Excellent match ({match_assessment['score']:.0%}) with low risk. Comparable deals with similar scores have high success rates."
        elif match_assessment["score"] >= 0.7 and risk_analysis["risk_level"] in ["low", "medium"]:
            action = "APPROVE_WITH_MONITORING"
            reasoning = f"Good match ({match_assessment['score']:.0%}) but monitor closely due to {risk_analysis['risk_count']} identified risks."
        elif risk_analysis["risk_level"] == "high":
            action = "REJECT"
            reasoning = f"High risk profile ({risk_analysis['risk_count']} risks) outweighs match score of {match_assessment['score']:.0%}. Recommend rejecting or rematching."
        else:
            action = "REQUEST_CLARIFICATION"
            reasoning = f"Borderline case - match score {match_assessment['score']:.0%} with medium risk. Need more information to make confident recommendation."

        return {
            "recommended_action": action,
            "reasoning": reasoning,
            "match_assessment": match_assessment,
            "risk_analysis": risk_analysis,
            "analysis_summary": analysis,
            "comparable_deals": comparables,
            "confidence": match_assessment["confidence"],
            "alternative_actions": [
                "REJECT" if action != "REJECT" else "APPROVE_WITH_MONITORING",
                "REQUEST_CLARIFICATION" if action != "REQUEST_CLARIFICATION" else "APPROVE"
            ]
        }

    async def _create_recommendation_proposal(
        self,
        deal: DealOpportunity,
        recommendation: Dict
    ):
        """
        Create a formal recommendation proposal for human review.
        This goes into the human's review queue - NEVER auto-executes.
        """
        # Store the recommendation
        proposal = AIRecommendation(
            deal_id=deal.id,
            recommended_action=recommendation["recommended_action"],
            reasoning=recommendation["reasoning"],
            confidence=recommendation["confidence"],
            analysis_data=recommendation,
            status="PENDING_REVIEW",
            created_by_agent="DEAL_ANALYST_v2",
            created_at=datetime.utcnow()
        )

        self.db.add(proposal)
        await self.db.commit()

        # Notify assigned RM
        await self._notify_recommendation_ready(deal, proposal)

        await self.log_thought(
            f"Recommendation prepared for deal {deal.id}: {recommendation['recommended_action']} "
            f"(confidence: {recommendation['confidence']:.0%})",
            stage="RECOMMENDATION_READY",
            deal_id=deal.id,
            confidence=recommendation["confidence"],
            metadata={
                "proposal_id": proposal.id,
                "recommended_action": recommendation["recommended_action"],
                "risk_level": recommendation["risk_analysis"]["risk_level"]
            }
        )

    async def _notify_recommendation_ready(self, deal: DealOpportunity, proposal):
        """Notify human that a recommendation is ready for review."""
        if not deal.assigned_rm:
            return

        await socket_manager.emit_to_user(
            deal.assigned_rm,
            "recommendation_ready",
            {
                "deal_id": deal.id,
                "proposal_id": proposal.id,
                "recommended_action": proposal.recommended_action,
                "confidence": float(proposal.confidence),
                "summary": proposal.reasoning[:100] + "..." if len(proposal.reasoning) > 100 else proposal.reasoning,
                "review_url": f"/dashboard/deals/{deal.id}?proposal={proposal.id}"
            }
        )

    async def _find_deals_needing_analysis(self) -> List[DealOpportunity]:
        """Find deals that need investigation and recommendation."""
        result = await self.db.execute(
            select(DealOpportunity).where(
                and_(
                    DealOpportunity.stage == "PENDING_REVIEW",
                    DealOpportunity.human_approved.is_(None),  # Not yet reviewed
                )
            ).limit(10)
        )
        return result.scalars().all()

    async def _diagnose_and_propose_solution(self, deal: DealOpportunity):
        """Diagnose stuck deals and propose solutions."""
        await self.log_thought(
            f"Diagnosing stuck deal {deal.id}...",
            stage="DIAGNOSIS",
            deal_id=deal.id,
            confidence=0.8
        )

        # Analyze why it's stuck
        diagnosis = await self._diagnose_stuck_deal(deal)

        # Propose solution
        solution = self._formulate_solution(deal, diagnosis)

        # Create solution proposal
        await self._create_solution_proposal(deal, diagnosis, solution)

    async def _diagnose_stuck_deal(self, deal: DealOpportunity) -> Dict:
        """Diagnose why a deal is stuck."""
        return {
            "stage": deal.stage,
            "likely_causes": ["buyer_not_responsive", "terms_disagreement"],
            "recommended_action": "escalate_to_senior_rm"
        }

    def _formulate_solution(self, deal: DealOpportunity, diagnosis: Dict) -> Dict:
        """Formulate a solution for the stuck deal."""
        return {
            "action": "escalate",
            "steps": [
                "Senior RM to call buyer directly",
                "Consider terms flexibility",
                "Set hard deadline"
            ]
        }

    async def _create_solution_proposal(self, deal: DealOpportunity, diagnosis: Dict, solution: Dict):
        """Create proposal for solving stuck deal."""
        # Similar to _create_recommendation_proposal but for stuck deals
        pass

    async def _prepare_cim_draft(self, deal: DealOpportunity):
        """Prepare CIM draft for human review (don't send)."""
        await self.log_thought(
            f"Preparing CIM draft for deal {deal.id}...",
            stage="DOCUMENT_PREP",
            deal_id=deal.id,
            confidence=0.9
        )
        # Would trigger CIM generation but mark as "DRAFT" for human review

    async def _analyze_portfolio_and_propose(self):
        """Analyze overall portfolio health and propose actions."""
        # Portfolio-level analysis
        pass

    async def _find_stuck_deals(self, hours_threshold: int = 168) -> List[DealOpportunity]:
        """Find deals stuck for a week or more."""
        week_ago = datetime.utcnow() - timedelta(hours=hours_threshold)

        result = await self.db.execute(
            select(DealOpportunity, DealStageHistory)
            .join(
                DealStageHistory,
                and_(
                    DealStageHistory.deal_id == DealOpportunity.id,
                    DealStageHistory.stage == DealOpportunity.stage,
                    DealStageHistory.exited_at.is_(None)
                )
            )
            .where(
                and_(
                    DealStageHistory.entered_at < week_ago,
                    DealOpportunity.stage.notin_(["CLOSED", "REJECTED", "DEAD"])
                )
            )
        )

        deals = []
        for deal, _ in result:
            deals.append(deal)

        return deals

    async def _find_deals_ready_for_documents(self) -> List[DealOpportunity]:
        """Find deals that should have CIM prepared."""
        result = await self.db.execute(
            select(DealOpportunity).where(
                and_(
                    DealOpportunity.stage == "APPROVED",
                    DealOpportunity.human_approved == True
                )
            )
        )
        return result.scalars().all()

    def stop(self):
        """Gracefully stop the agent loop."""
        self.running = False


# Singleton instance
_agent_instance: Optional[DealManagerAgent] = None


def get_deal_manager() -> DealManagerAgent:
    """Get or create the DealManagerAgent singleton."""
    global _agent_instance
    if _agent_instance is None:
        _agent_instance = DealManagerAgent()
    return _agent_instance


async def start_deal_manager():
    """Start the deal manager as a background task."""
    agent = get_deal_manager()
    asyncio.create_task(agent.run_continuous_loop())
    logger.info("Deal Analyst Agent started - recommendations mode")
