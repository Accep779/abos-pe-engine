"""
PE Seller Qualification Skill for the Callum Voice Agent.

This skill replaces the generic BANT buyer-qualification flow with
PE-specific exit-intent questions designed to qualify business owners
as potential acquisition targets.

When a call completes:
- If the owner shows exit interest → POST /api/deals/{deal_id}/seller-result {"outcome": "qualified"}
- If the owner is not interested → POST /api/deals/{deal_id}/seller-result {"outcome": "not_interested"}

The deal_id is injected into the call context by Cephly when triggering outbound calls.
"""

import os
import logging
import httpx
from typing import List, Optional, Dict, Any
from datetime import datetime

from ..base_skill import BaseSkill, Tool, ToolParameter, ToolType, SkillState

logger = logging.getLogger(__name__)

CEPHLY_URL = os.getenv("CEPHLY_URL", "http://cephly-temporal:8000")
SELLER_RESULT_TIMEOUT = 5.0  # seconds


class PESellerQualificationSkill(BaseSkill):
    """
    Seller Exit-Intent Qualification Skill.

    Conducts a structured discovery call with a business owner to determine
    if they are open to a PE acquisition approach. Uses 4 focused questions
    to assess exit readiness, ownership structure, timeline, and advisor status.

    On completion, signals back to the Cephly Temporal workflow via HTTP.
    """

    PE_QUALIFICATION_QUESTIONS = [
        "I'm reaching out because we occasionally invest in well-run businesses in your sector. "
        "Out of curiosity, have you ever given thought to a transition or exit for the business?",
        "That's helpful context. Just to understand the situation better — are you the primary owner, "
        "or are there other partners or stakeholders involved?",
        "If a transition were to happen, roughly what timeframe would make sense for you — "
        "something in the next year, or more of a longer-term plan?",
        "Are you currently working with any business brokers, M&A advisors, or investment bankers "
        "on this?"
    ]

    def __init__(self, config=None):
        super().__init__("pe_seller_qualification", "1.0.0", config)
        self.min_interest_score = 40  # Out of 100

    def get_tools(self) -> List[Tool]:
        return [
            Tool(
                name="record_seller_response",
                description="Record the owner's answer to a qualification question",
                parameters=[
                    ToolParameter(name="question_id", type="string",
                                  description="Index of the question (0-3)", required=True),
                    ToolParameter(name="answer", type="string",
                                  description="Owner's verbatim response", required=True),
                    ToolParameter(name="interest_signal",
                                  type="string",
                                  description="Detected interest level: positive, neutral, or negative",
                                  required=False,
                                  enum=["positive", "neutral", "negative"]),
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._record_seller_response
            ),
            Tool(
                name="finalize_seller_qualification",
                description="Score the seller and signal result back to the PE engine",
                parameters=[
                    ToolParameter(name="deal_id", type="string",
                                  description="The Cephly deal ID this call is for", required=True),
                    ToolParameter(name="owner_name", type="string",
                                  description="Owner's name as used during the call", required=False),
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._finalize_qualification
            ),
            Tool(
                name="get_next_pe_question",
                description="Get the next PE seller qualification question to ask",
                parameters=[
                    ToolParameter(name="current_index", type="number",
                                  description="Current question index", required=False, default=0),
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._get_next_question
            ),
        ]

    def get_prompt(self) -> Optional[str]:
        return """You are a discreet, professional representative from a private investment firm.
Your goal is NOT to sell anything — it is to gently explore whether this business owner might
be open to a future conversation about a business transition or exit.

TONE: Warm, consultative, never pushy. You are doing them a favour by exploring fit.
PACING: One question at a time. Let silence work for you after you ask.

APPROACH:
1. Open by acknowledging you are calling about their specific business — not a generic pitch.
2. If they are resistant or busy, respect that immediately. Do not push.
3. If they show any interest (even mild), continue naturally to the next question.
4. never mention "private equity" or "acquisition" directly in the opening — use "transition" or "investment partnership".

DISQUALIFIERS (end call gracefully if any of these are true):
- They have a broker and are in an active process → note it, end politely.
- They have strong partners who would oppose a sale → note it, end politely.
- They have zero interest → thank them, end immediately.

When all 4 questions are asked or disqualifier is hit, use the finalize_seller_qualification tool."""

    def on_call_start(self, state: SkillState) -> None:
        state.set("pe_q_index", 0)
        state.set("pe_responses", {})
        state.set("pe_interest_signals", [])
        state.set("pe_qualification_complete", False)

    def _record_seller_response(
        self,
        question_id: str,
        answer: str,
        interest_signal: str = "neutral",
        state: SkillState = None
    ) -> Dict[str, Any]:
        if state is None:
            return {"error": "State required"}

        responses = state.get("pe_responses", {})
        responses[str(question_id)] = {"answer": answer, "signal": interest_signal}
        state.set("pe_responses", responses)

        signals = state.get("pe_interest_signals", [])
        signals.append(interest_signal)
        state.set("pe_interest_signals", signals)

        next_q = int(question_id) + 1
        state.set("pe_q_index", next_q)
        if next_q >= len(self.PE_QUALIFICATION_QUESTIONS):
            state.set("pe_qualification_complete", True)

        logger.info(f"[PESeller] Q{question_id} answered. Signal: {interest_signal}")
        return {
            "success": True,
            "next_question": next_q if next_q < len(self.PE_QUALIFICATION_QUESTIONS) else None,
            "qualification_complete": next_q >= len(self.PE_QUALIFICATION_QUESTIONS)
        }

    async def _finalize_qualification(
        self,
        deal_id: str,
        owner_name: str = None,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Score responses and signal Cephly with outcome."""
        signals = state.get("pe_interest_signals", []) if state else []

        positive_count = signals.count("positive")
        negative_count = signals.count("negative")
        total = len(signals) or 1

        # Simple scoring: each positive = 25pts, neutral = 12pts, negative = 0
        score = (positive_count * 25 + (total - positive_count - negative_count) * 12)
        interest_level = score / total if total else 0

        outcome = "qualified" if positive_count >= 1 and negative_count < total else "not_interested"

        if state:
            state.set("pe_outcome", outcome)
            state.set("pe_score", score)
            state.set("pe_qualification_complete", True)

        # Signal back to Cephly — fire and forget with timeout
        await self._notify_cephly(deal_id, outcome, score, owner_name, signals)

        logger.info(f"[PESeller] Deal {deal_id}: {outcome} (score={score})")
        return {
            "outcome": outcome,
            "score": score,
            "deal_id": deal_id,
            "event_emitted": "seller.qualification_complete"
        }

    async def _notify_cephly(
        self,
        deal_id: str,
        outcome: str,
        score: int,
        owner_name: Optional[str],
        signals: list
    ) -> None:
        """POST seller result to Cephly, with graceful failure."""
        url = f"{CEPHLY_URL}/api/deals/{deal_id}/seller-result"
        payload = {
            "outcome": outcome,
            "score": score,
            "owner_name": owner_name,
            "signals": signals,
            "completed_at": datetime.utcnow().isoformat()
        }
        try:
            async with httpx.AsyncClient(timeout=SELLER_RESULT_TIMEOUT) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                logger.info(f"[PESeller] Notified Cephly: {url} → {resp.status_code}")
        except Exception as e:
            logger.warning(
                f"[PESeller] Could not reach Cephly at {url}: {e}. "
                f"Outcome '{outcome}' logged locally but workflow signal not sent."
            )

    def _get_next_question(
        self,
        current_index: int = 0,
        state: SkillState = None
    ) -> Dict[str, Any]:
        idx = int(current_index)
        if idx < len(self.PE_QUALIFICATION_QUESTIONS):
            return {
                "question": self.PE_QUALIFICATION_QUESTIONS[idx],
                "index": idx,
                "total": len(self.PE_QUALIFICATION_QUESTIONS),
                "is_last": idx == len(self.PE_QUALIFICATION_QUESTIONS) - 1
            }
        return {"question": None, "index": idx, "qualification_complete": True}
