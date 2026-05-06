"""
Built-in closing skill for the sales agent.

Handles call wrap-up, summary generation, and next steps.
"""
from typing import List, Optional, Dict, Any
import logging
from datetime import datetime, timedelta

from ..base_skill import BaseSkill, Tool, ToolParameter, ToolType, SkillState


logger = logging.getLogger(__name__)


class ClosingSkill(BaseSkill):
    """Handles call closing and follow-up scheduling.

    This skill:
    1. Summarizes the conversation
    2. Confirms next steps
    3. Schedules follow-ups if appropriate
    4. Records call outcome

    Example:
        ```python
        skill = ClosingSkill()
        engine.register_skill_class("closing", ClosingSkill)
        ```
    """

    def __init__(self, config=None):
        super().__init__("closing", "1.0.0", config)

        self.offer_scheduling = True
        self.send_summary = True
        self.max_duration = 60

        if config and config.config:
            self.offer_scheduling = config.config.get("offer_scheduling", True)
            self.send_summary = config.config.get("send_summary_email", True)
            self.max_duration = config.config.get("max_closing_duration", 60)

    def get_tools(self) -> List[Tool]:
        """Get closing skill tools."""
        return [
            Tool(
                name="summarize_call",
                description="Generate a summary of the call",
                parameters=[
                    ToolParameter(
                        name="transcript",
                        type="array",
                        description="Call transcript segments",
                        required=True
                    ),
                    ToolParameter(
                        name="qualification_data",
                        type="object",
                        description="Qualification responses if available",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._summarize_call
            ),
            Tool(
                name="schedule_followup",
                description="Schedule a follow-up task or meeting",
                parameters=[
                    ToolParameter(
                        name="lead_id",
                        type="string",
                        description="Lead identifier",
                        required=True
                    ),
                    ToolParameter(
                        name="suggested_times",
                        type="array",
                        description="Suggested meeting times (ISO format)",
                        required=False
                    ),
                    ToolParameter(
                        name="notes",
                        type="string",
                        description="Notes for the follow-up",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._schedule_followup
            ),
            Tool(
                name="record_outcome",
                description="Record the final call outcome",
                parameters=[
                    ToolParameter(
                        name="outcome",
                        type="string",
                        description="Call outcome: qualified, unqualified, callback, no_answer, not_interested",
                        required=True,
                        enum=["qualified", "unqualified", "callback", "no_answer", "not_interested"]
                    ),
                    ToolParameter(
                        name="score",
                        type="number",
                        description="Qualification score if available",
                        required=False
                    ),
                    ToolParameter(
                        name="notes",
                        type="string",
                        description="Additional notes",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._record_outcome
            ),
            Tool(
                name="get_closing_message",
                description="Generate appropriate closing message",
                parameters=[
                    ToolParameter(
                        name="outcome",
                        type="string",
                        description="Call outcome",
                        required=True
                    ),
                    ToolParameter(
                        name="next_steps",
                        type="string",
                        description="Description of next steps",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._get_closing_message
            )
        ]

    def get_prompt(self) -> Optional[str]:
        """Get system prompt addition for closing."""
        return """You are wrapping up the sales call.

CLOSING FRAMEWORK:
1. RECAP: "To summarize, you're struggling with {pain_point} and looking to fix it by {timeline}."
2. CONFIRM NEXT STEP: "We've scheduled the demo for {appointment_time}. You'll receive a calendar invite shortly."
3. END POSITIVELY: "I'm really excited to see what you think of the platform. Have a great day!"

SCENARIOS:
- IF QUALIFIED (Meeting Set): Emphasize the value of the upcoming meeting.
- IF NOT INTERESTED: "No problem at all. I'll send you a one-pager just in case things change down the road. Thanks for your time."
- IF DISQUALIFIED (Bad Fit): Be honest. "It sounds like we might not be the best fit right now because of {reason}, but I'll keep you in mind."

GUIDELINES:
- Keep it under 45 seconds.
- Leave the door open (plant a seed for 6 months out).
"""

    def on_call_end(self, state: SkillState) -> None:
        """Handle call ending."""
        state.set("call_ended_at", datetime.utcnow().isoformat())
        logger.info(f"Call {state.execution_id} closing")

    async def _summarize_call(
        self,
        transcript: List[Dict[str, Any]],
        qualification_data: Dict[str, Any] = None,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Generate call summary using LLM.
        """
        import os
        import json
        from openai import AsyncOpenAI
        
        # Initialize client with same config as Supervisor
        llm_provider = os.getenv("LLM_PROVIDER", "openai")
        base_url = None
        api_key = os.getenv("OPENAI_API_KEY")
        model = "gpt-4o"
        
        if llm_provider == "ollama":
            ollama_url = os.getenv("OLLAMA_HOST", "http://localhost:11434")
            if not ollama_url.startswith("http"):
                ollama_url = f"http://{ollama_url}"
            base_url = f"{ollama_url}/v1" if not ollama_url.endswith("/v1") else ollama_url
            api_key = "ollama"
            model = os.getenv("OLLAMA_MODEL", "minimax-m2.5:cloud")

        client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        
        # Prepare transcript text
        transcript_text = "\n".join([
            f"{'Agent' if t.get('role') == 'assistant' else 'User'}: {t.get('text', '')}"
            for t in transcript
        ])

        system_prompt = """You are a professional sales analyst.
Summarize the sales call transcript into a structured format.
Extract key insights, sentiment, and a concise summary.
Format the output as JSON."""

        user_prompt = f"""CORE TRANSCRIPT:
{transcript_text}

QUALIFICATION DATA:
{json.dumps(qualification_data or {}, indent=2)}

Please return JSON with:
- summary: A 2-3 sentence overview of the call.
- key_insights: List of the top 3-5 specific findings.
- sentiment: Overall tone (positive, neutral, negative).
- recommendation: Next step recommendation (e.g. "Move to LOI", "Disqualify")."""

        try:
            response = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.3
            )
            llm_result = json.loads(response.choices[0].message.content)
            
            summary = {
                "summary": llm_result.get("summary", "Summarization failed."),
                "key_insights": llm_result.get("key_insights", []),
                "sentiment": llm_result.get("sentiment", "neutral"),
                "duration_seconds": len(transcript) * 30, # Estimated
                "qualification_score": state.get("qualification_score"),
                "recommendation": llm_result.get("recommendation", state.get("recommendation"))
            }

        except Exception as e:
            logger.error(f"LLM Summarization failed: {e}")
            # Fallback to placeholder if LLM fails
            summary = {
                "summary": f"Call summary generation failed (error: {e}).",
                "key_insights": ["Error during LLM analysis"],
                "sentiment": "unknown",
                "duration_seconds": len(transcript) * 30,
                "qualification_score": state.get("qualification_score"),
                "recommendation": state.get("recommendation")
            }

        if state:
            state.set("call_summary", summary)

        return summary

    def _schedule_followup(
        self,
        lead_id: str,
        suggested_times: List[str] = None,
        notes: str = None,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Schedule a follow-up and emit event."""
        logger.info(f"Scheduling follow-up for lead {lead_id}")

        # Generate default times if not provided
        if not suggested_times:
            now = datetime.utcnow()
            suggested_times = [
                (now + timedelta(days=1)).isoformat(),
                (now + timedelta(days=2)).isoformat(),
                (now + timedelta(days=3)).isoformat()
            ]

        # TODO: Integrate with calendar/scheduling system

        result = {
            "scheduled": True,
            "lead_id": lead_id,
            "suggested_times": suggested_times,
            "notes": notes or "Follow-up from sales call",
            "calendar_link": None  # Would be generated in real implementation
        }

        if state:
            state.set("follow_up_scheduled", True)
            state.set("follow_up_times", suggested_times)
            state.set("next_steps", {
                "action": "schedule_followup",
                "scheduled_date": suggested_times[0] if suggested_times else None
            })

        # Emit follow-up scheduled event
        print(f"[EVENT] followup.scheduled - Lead: {lead_id}, Times: {suggested_times}")

        return result

    def _record_outcome(
        self,
        outcome: str,
        score: float = None,
        notes: str = None,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Record call outcome and emit completion event."""
        logger.info(f"Recording outcome: {outcome} (score: {score})")

        outcome_data = {
            "outcome": outcome,
            "score": score,
            "notes": notes,
            "recorded_at": datetime.utcnow().isoformat()
        }

        if state:
            state.set("call_outcome", outcome)
            state.set("outcome_data", outcome_data)
            state.set("closing_completed", True)

        # Emit call completed event
        print(f"[EVENT] call.completed - Outcome: {outcome}, Score: {score}")

        return {
            "outcome": outcome,
            "score": score,
            "notes": notes,
            "recorded_at": outcome_data["recorded_at"],
            "event_emitted": "call.completed"
        }

    def _get_closing_message(
        self,
        outcome: str,
        next_steps: str = None,
        state: SkillState = None
    ) -> str:
        """Generate closing message based on outcome."""
        caller_name = state.get("caller_name", "there") if state else "there"

        messages = {
            "qualified": (
                f"Thanks so much for your time today, {caller_name}! "
                f"Based on what we discussed, I think we can really help you. "
                f"{next_steps or 'A specialist will be reaching out shortly to schedule a demo.'} "
                f"Have a great day!"
            ),
            "unqualified": (
                f"Thank you for chatting with me today, {caller_name}. "
                f"I appreciate you taking the time. "
                f"{next_steps or 'If anything changes in the future, please feel free to reach out.'} "
                f"Take care!"
            ),
            "callback": (
                f"Thanks {caller_name}, I understand now is not the best time. "
                f"{next_steps or 'I will make sure someone follows up with you at a better time.'} "
                f"Have a wonderful day!"
            ),
            "not_interested": (
                f"No problem at all, {caller_name}. I appreciate your honesty. "
                f"If you ever need help with this in the future, we're here. Take care!"
            ),
            "no_answer": "It looks like we got disconnected. We'll try reaching out again soon."
        }

        return messages.get(outcome, f"Thanks for your time, {caller_name}. Have a great day!")
