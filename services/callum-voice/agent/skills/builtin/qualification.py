"""
Built-in qualification skill for the sales agent.

Implements BANT qualification methodology (Budget, Authority, Need, Timeline).
"""
from typing import List, Optional, Dict, Any
import logging

from ..base_skill import BaseSkill, Tool, ToolParameter, ToolType, SkillState


logger = logging.getLogger(__name__)


class QualificationSkill(BaseSkill):
    """Qualifies leads through structured BANT questioning.

    This skill asks qualification questions and scores leads based on:
    - Budget (30%): Do they have budget allocated?
    - Authority (25%): Can they make the decision?
    - Need (25%): Do they have a clear need?
    - Timeline (20%): When do they need a solution?

    Example:
        ```python
        skill = QualificationSkill()
        engine.register_skill_class("qualification", QualificationSkill)
        ```
    """

    DEFAULT_QUESTIONS = [
        "What challenges are you currently facing with your current solution?",
        "What's your timeline for implementing a new solution?",
        "Do you have a budget allocated for this project?",
        "Are you the person who would make the final decision on this?",
        "Have you looked at other solutions? What did you think of them?"
    ]

    def __init__(self, config=None):
        super().__init__("qualification", "1.0.0", config)

        # Load questions from config or use defaults
        self.questions = self.DEFAULT_QUESTIONS
        self.min_score = 60
        self.weights = {
            "budget": 30,
            "authority": 25,
            "need": 25,
            "timeline": 20
        }

        if config and config.config:
            self.questions = config.config.get("questions", self.DEFAULT_QUESTIONS)
            self.min_score = config.config.get("min_qualification_score", 60)
            self.weights = config.config.get("scoring_weights", self.weights)

    def get_tools(self) -> List[Tool]:
        """Get qualification skill tools."""
        return [
            Tool(
                name="record_answer",
                description="Record the answer to a qualification question",
                parameters=[
                    ToolParameter(
                        name="question_id",
                        type="string",
                        description="Index or ID of the question (0-4)",
                        required=True
                    ),
                    ToolParameter(
                        name="answer",
                        type="string",
                        description="The caller's response",
                        required=True
                    ),
                    ToolParameter(
                        name="insights",
                        type="object",
                        description="Extracted insights (budget, timeline, authority, need)",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._record_answer
            ),
            Tool(
                name="calculate_score",
                description="Calculate qualification score based on gathered data",
                parameters=[
                    ToolParameter(
                        name="qualification_data",
                        type="object",
                        description="All qualification responses",
                        required=True
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._calculate_score
            ),
            Tool(
                name="get_next_question",
                description="Get the next qualification question to ask",
                parameters=[
                    ToolParameter(
                        name="current_index",
                        type="number",
                        description="Current question index",
                        required=False,
                        default=0
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._get_next_question
            ),
            Tool(
                name="escalate_to_human",
                description="Escalate hot lead to human sales rep",
                parameters=[
                    ToolParameter(
                        name="reason",
                        type="string",
                        description="Why escalation is needed",
                        required=True
                    ),
                    ToolParameter(
                        name="urgency",
                        type="string",
                        description="Urgency level: low, medium, high",
                        required=True,
                        enum=["low", "medium", "high"]
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._escalate_to_human
            ),
            Tool(
                name="silence_anchor",
                description="Force a deterministic period of silence (e.g., after price delivery)",
                parameters=[
                    ToolParameter(
                        name="duration",
                        type="number",
                        description="Duration of silence in seconds (default: 3.0)",
                        required=False,
                        default=3.0
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._silence_anchor
            )
        ]

    def get_prompt(self) -> Optional[str]:
        """Get system prompt addition for qualification."""
        return """You are qualifying the caller using a blend of BANT and SPIN selling methodologies.

METHODOLOGY:
1. SITUATION: Understand their current setup.
2. PROBLEM: Identify pain points ("What's broken?").
3. IMPLICATION: Explore the cost of that problem ("How much is that costing you?").
4. NEED-PAYOFF: Get them to articulate the value of a solution.

BANT CHECKLIST (Fill these subtly):
- Budget: "Have you set aside resources for fixing this?"
- Authority: "Who else would need to weigh in on this decision?"
- Need: (Covered by SPIN)
- Timeline: "Ideally, when would you want this solved?"

RESISTANCE HANDLING:
- If they are vague about Budget: "I understand. We have options ranging from start-up friendly to enterprise. Are you looking to keep this under $X or...?"
- If they are vague about Timeline: "No rush. But if we found the perfect fit, is this something you'd want in place for Q3?"

SCORING:
- Focus on PAIN and AUTHORITY. If they have a big problem and can sign a check, they are a Hot Lead.
"""

    def on_call_start(self, state: SkillState) -> None:
        """Initialize qualification state."""
        state.set("qualification_started", False)
        state.set("qualification_completed", False)
        state.set("current_question", 0)
        state.set("responses", {})
        state.set("qualification_score", 0)

    def _record_answer(
        self,
        question_id: str,
        answer: str,
        insights: Dict[str, Any] = None,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Record a qualification answer."""
        if state is None:
            return {"error": "State required"}

        responses = state.get("responses", {})
        responses[question_id] = {
            "answer": answer,
            "insights": insights or {}
        }
        state.set("responses", responses)

        # Map insights to real-estate fields if present
        if insights:
            if "property_condition" in insights:
                state.set("property_condition", insights["property_condition"])
            if "timeline_score" in insights:
                state.set("timeline_score", int(insights["timeline_score"]))
            if "asking_price" in insights:
                state.set("asking_price", insights["asking_price"])
            if "motivation_score" in insights:
                state.set("motivation_score", int(insights["motivation_score"]))

        # Update current question
        current = int(question_id) + 1
        state.set("current_question", current)

        # Check if qualification is complete
        if current >= len(self.questions):
            state.set("qualification_completed", True)

            # Calculate score
            score_result = self._calculate_score(responses, state)
            state.set("qualification_score", score_result.get("score", 0))
            state.set("recommendation", score_result.get("recommendation"))

        logger.info(f"Recorded answer for question {question_id}")

        return {
            "success": True,
            "question_id": question_id,
            "next_question": current if current < len(self.questions) else None,
            "qualification_complete": current >= len(self.questions)
        }

    def _calculate_score(
        self,
        qualification_data: Dict[str, Any],
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Calculate BANT qualification score and emit events."""
        # Extract insights from responses
        bant = {
            "budget": {"score": 0, "evidence": []},
            "authority": {"score": 0, "evidence": []},
            "need": {"score": 0, "evidence": []},
            "timeline": {"score": 0, "evidence": []}
        }

        # Analyze responses for BANT signals
        for q_id, response in qualification_data.items():
            answer = response.get("answer", "").lower()
            insights = response.get("insights", {})

            # Budget indicators
            if any(word in answer for word in ["budget", "$", "dollar", "cost", "price", "afford"]):
                if "yes" in answer or "allocated" in answer or "have" in answer:
                    bant["budget"]["score"] = 30
                elif "planning" in answer or "working on" in answer:
                    bant["budget"]["score"] = 15
                bant["budget"]["evidence"].append(answer[:100])

            # Authority indicators
            if any(word in answer for word in ["decision", "approve", "authorize", "buy", "purchase"]):
                if "me" in answer or "i am" in answer or "i can" in answer:
                    bant["authority"]["score"] = 25
                elif "team" in answer or "manager" in answer or "committee" in answer:
                    bant["authority"]["score"] = 15
                bant["authority"]["evidence"].append(answer[:100])

            # Need indicators
            if any(word in answer for word in ["problem", "challenge", "pain", "issue", "struggle", "difficult"]):
                if "critical" in answer or "urgent" in answer or "serious" in answer:
                    bant["need"]["score"] = 25
                else:
                    bant["need"]["score"] = 15
                bant["need"]["evidence"].append(answer[:100])

            # Timeline indicators
            if any(word in answer for word in ["month", "week", "year", "asap", "soon", "immediate", "quarter"]):
                if "immediate" in answer or "asap" in answer or "0-1" in answer or "this month" in answer:
                    bant["timeline"]["score"] = 20
                elif "1-3" in answer or "next month" in answer or "quarter" in answer:
                    bant["timeline"]["score"] = 15
                elif "3-6" in answer:
                    bant["timeline"]["score"] = 10
                else:
                    bant["timeline"]["score"] = 5
                bant["timeline"]["evidence"].append(answer[:100])

                bant["timeline"]["evidence"].append(answer[:100])

        # Integrate real-estate specific metrics if available in state
        if state:
            motivation_score = state.get("motivation_score")
            if motivation_score is not None:
                # motivation_score (1-10) -> normalize to weight if needed, 
                # or just use it to override/influence the 'need' or 'total'
                # For real estate, motivation is 25% weight in user's prompt
                bant["need"]["score"] = int(motivation_score) * 2.5 # Scale to 25
                bant["need"]["evidence"].append(f"Structured Motivation Score: {motivation_score}")

            timeline_score = state.get("timeline_score")
            if timeline_score is not None:
                # timeline is 30% weight in user prompt close logic
                bant["timeline"]["score"] = int(timeline_score) * 2.0 # Scale to 20 (max for timeline in BANT weight)
                bant["timeline"]["evidence"].append(f"Structured Timeline Score: {timeline_score}")

        # Calculate total score
        total_score = sum(bant[k]["score"] for k in bant)

        # Determine recommendation
        if total_score >= 80:
            recommendation = "hot"
        elif total_score >= self.min_score:
            recommendation = "warm"
        else:
            recommendation = "cold"

        if state:
            state.set("bant_criteria", {k: v["score"] > 0 for k, v in bant.items()})
            state.set("qualification_score", total_score)
            state.set("recommendation", recommendation)
            state.set("qualification_data", qualification_data)
            state.set("qualification_completed", True)

        # Log qualification result (events would be broadcast by the agent)
        logger.info(f"[QUALIFICATION] Score: {total_score}, Recommendation: {recommendation}")

        # Emit event log for qualification complete
        print(f"[EVENT] lead.qualified - Score: {total_score}, BANT: {bant}")

        if recommendation == "hot":
            print(f"[EVENT] lead.hot - Score {total_score} >= 80")
        elif recommendation == "cold":
            print(f"[EVENT] lead.cold - Score {total_score} < {self.min_score}")

        return {
            "score": total_score,
            "bant_breakdown": {
                k: {"score": v["score"], "max": self.weights.get(k, 25)}
                for k, v in bant.items()
            },
            "recommendation": recommendation,
            "evidence": {k: v["evidence"] for k, v in bant.items() if v["evidence"]},
            "event_emitted": "lead.qualified"
        }

    def _get_next_question(self, current_index: int = 0, state: SkillState = None) -> Dict[str, Any]:
        """Get the next question to ask."""
        idx = int(current_index)

        if idx < len(self.questions):
            return {
                "question": self.questions[idx],
                "index": idx,
                "total": len(self.questions),
                "is_last": idx == len(self.questions) - 1
            }

        return {
            "question": None,
            "index": idx,
            "total": len(self.questions),
            "is_last": True,
            "qualification_complete": True
        }

    def _escalate_to_human(
        self,
        reason: str,
        urgency: str,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Escalate lead to human sales rep."""
        logger.info(f"Escalating lead: {reason} (urgency: {urgency})")

        if state:
            state.set("escalated", True)
            state.set("escalation_reason", reason)
            state.set("escalation_urgency", urgency)

        # Emit escalation event
        print(f"[EVENT] lead.escalated - Reason: {reason}, Urgency: {urgency}")

        return {
            "escalated": True,
            "reason": reason,
            "urgency": urgency,
            "assigned_to": None,  # Would be populated in real implementation
            "estimated_response_time": "15 minutes" if urgency == "high" else "2 hours",
            "message": f"I'll connect you with a specialist who can help with {reason}. Please hold."
        }

    async def _silence_anchor(
        self,
        duration: float = 3.0,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Force a deterministic period of silence."""
        import asyncio
        logger.info(f"Executing Silence Anchor for {duration}s")
        # Deterministic pause: blocking the LLM/TTS pipeline
        await asyncio.sleep(float(duration))
        return {"success": True, "duration": duration}
