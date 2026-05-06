from typing import Literal, Optional, List, Dict
from pydantic import BaseModel, Field
import os
import json
from openai import AsyncOpenAI

# Define the structured output for the Supervisor
class SupervisorDecision(BaseModel):
    next_skill: str = Field(
        description="The technical name of the skill to transition to (e.g., 'greeting', 'qualification', 'setter', 'closing')."
    )
    should_switch: bool = Field(
        description="Whether we should switch from the current skill to the new one."
    )
    reasoning: str = Field(
        description="Brief explanation of why this transition is necessary based on conversation state."
    )
    confidence: float = Field(
        description="Confidence score (0.0-1.0) in this decision."
    )

class Supervisor:
    """
    The 'Brain' of the agent. 
    Decides which skill should be active based on conversation history and current state.
    """
    def __init__(self, model: str = "gpt-4o", base_url: str = None, api_key: str = None):
        # We use standard OpenAI client for the Supervisor as it's a discrete logic step
        # independent of the LiveKit voice loop.
        self.client = AsyncOpenAI(
            api_key=api_key or os.getenv("OPENAI_API_KEY"),
            base_url=base_url
        )
        self.model = model
        
        # Define available skills with detailed triggers and examples
        self.skills = {
            "greeting": {
                "purpose": "Opening the call, building rapport, and establishing context.",
                "triggers": [
                    "Call just started",
                    "Caller needs to re-introduce themselves",
                    "Context was lost and needs re-establishing",
                ],
                "examples": ["Hi, who am I speaking with?", "Can you remind me what this is about?"],
            },
            "qualification": {
                "purpose": "Gathering information, assessing needs, and evaluating fit using BANT + SPIN methodology.",
                "triggers": [
                    "Greeting phase complete — caller is engaged",
                    "Caller describes a business problem or need",
                    "Caller asks about pricing, features, or capabilities",
                    "Need to assess budget, authority, need, or timeline",
                ],
                "examples": [
                    "What's your biggest challenge right now?",
                    "How are you currently handling this?",
                    "What budget range are you working with?",
                ],
            },
            "setter": {
                "purpose": "Booking a concrete follow-up meeting or demo when the lead is qualified and interested.",
                "triggers": [
                    "Lead is qualified (score >= 60) AND showing buying signals",
                    "Caller explicitly asks to schedule or book something",
                    "Caller says 'let's set something up' or similar commitment language",
                ],
                "examples": [
                    "Can we schedule a demo?",
                    "I'd like to see this in action",
                    "When can we meet?",
                ],
            },
            "closing": {
                "purpose": "Wrapping up the conversation with clear next steps and a positive ending.",
                "triggers": [
                    "Meeting is booked — summarize and close",
                    "Caller is not interested — graceful exit",
                    "All qualification questions answered — provide next steps",
                    "Caller signals they need to go",
                ],
                "examples": [
                    "Thanks, I'll think about it",
                    "I need to run",
                    "Send me some info",
                    "Not interested right now",
                ],
            },
            "objection_box": {
                "purpose": "Handling deep resistance or major objections using the Objection Box framework (STRIP method).",
                "triggers": [
                    "User raises a major objection: Money, Partner, Time, Fear, or 'Need to Think'",
                    "User is stalling or hesitant but not fully saying no",
                    "User needs psychological reframing to see value",
                ],
                "examples": [
                    "It's too expensive",
                    "I need to talk to my spouse",
                    "I don't have time right now",
                    "I'm scared it won't work",
                    "I need to think about it",
                ],
            },
        }

        # Forbidden transitions (from -> disallowed targets)
        self.forbidden_transitions = {
            "greeting": ["closing"],      # Never jump from greeting straight to closing
        }

    async def decide_next_step(
        self, 
        current_skill: str, 
        transcript_summary: str,
        last_user_message: str,
        session_state: Dict[str, Any] = None
    ) -> SupervisorDecision:
        """
        Analyze the situation and decide the next best skill.
        """
        
        skills_description = json.dumps(self.skills, indent=2)
        forbidden_desc = json.dumps(self.forbidden_transitions, indent=2)
        state_summary = json.dumps(session_state or {}, indent=2)

        system_prompt = f"""You are the Supervisor for an AI Sales Agent.
Your job is to route the conversation to the correct specialized skill based on the caller's intent, emotional state, and structured qualification data.

AVAILABLE SKILLS:
{skills_description}

CURRENT STATUS:
- Active Skill: {current_skill}
- SESSION STATE:
{state_summary}

FORBIDDEN TRANSITIONS (never make these jumps):
{forbidden_desc}

SENTIMENT AWARENESS:
Before deciding, assess the caller's emotional state from their last message:
- FRUSTRATED / ANNOYED: Stay in current skill, do NOT switch. Let the agent de-escalate first.
- CONFUSED: Stay in current skill and clarify before moving on.
- EAGER / INTERESTED: If qualified, consider moving to 'setter'. If not yet qualified, stay in 'qualification'.
- DISENGAGED / WANTS TO LEAVE: Move to 'closing' gracefully.
- NEUTRAL: Follow normal routing logic below.

RAPPORT REVERSION RULE:
If the caller's sentiment is VOICING HOSTILITY, DEFENSIVENESS, or EXTREME CONFUSED (Sentiment < 0.3) while in 'setter' or 'closing', you MUST trigger a transition back to 'greeting' to re-establish trust. David Choi methodology requires dropping the offer to save the relationship.

ROUTING RULES:
1. Analyze the 'Last User Message' and 'Transcript Summary' together.
2. Check if the current skill is still the best fit.
3. Only switch if the user's intent CLEARLY matches a different skill better.
4. If in doubt, STAY in the current skill (stability > responsiveness).
5. NEVER switch with confidence below 0.7 — set should_switch=false instead.
6. Check FORBIDDEN TRANSITIONS — never make a disallowed jump.
7. Prefer the natural flow: greeting -> qualification -> setter -> closing.

OUTPUT FORMAT:
Return a JSON object conforming to SupervisorDecision schema.
Include a brief 'reasoning' explaining your sentiment read and routing logic."""

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"TRANSCRIPT SUMMARY:\n{transcript_summary}\n\nLAST USER MESSAGE:\n{last_user_message}"}
                ],
                tools=[{
                    "type": "function",
                    "function": {
                        "name": "route_conversation",
                        "description": "Output the routing decision",
                        "parameters": SupervisorDecision.model_json_schema()
                    }
                }],
                tool_choice={"type": "function", "function": {"name": "route_conversation"}},
                temperature=0.0 # Strict reasoning
            )

            # Parse tool call
            tool_call = response.choices[0].message.tool_calls[0]
            decision_data = json.loads(tool_call.function.arguments)
            decision = SupervisorDecision(**decision_data)

            # Enforce confidence threshold
            if decision.should_switch and decision.confidence < 0.7:
                print(f"[SUPERVISOR] Blocked low-confidence switch ({decision.confidence:.2f}) to '{decision.next_skill}' — staying in '{current_skill}'")
                decision.should_switch = False
                decision.next_skill = current_skill
                decision.reasoning += f" (Blocked: confidence {decision.confidence:.2f} < 0.7 threshold)"

            # Enforce forbidden transitions
            forbidden = self.forbidden_transitions.get(current_skill, [])
            if decision.should_switch and decision.next_skill in forbidden:
                print(f"[SUPERVISOR] Blocked forbidden transition: {current_skill} -> {decision.next_skill}")
                decision.should_switch = False
                decision.next_skill = current_skill
                decision.reasoning += f" (Blocked: forbidden transition {current_skill} -> {decision.next_skill})"

            return decision

        except Exception as e:
            print(f"[SUPERVISOR ERROR] {e}")
            # Fallback: Stay in current skill
            return SupervisorDecision(
                next_skill=current_skill,
                should_switch=False,
                reasoning=f"Error during supervision: {e}",
                confidence=0.0
            )
