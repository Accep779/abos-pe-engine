"""
Built-in greeting skill for the sales agent.

Handles initial caller greeting and identification.
Loaded from skills/greeting.skill.md configuration.
"""
from typing import List, Optional, Dict, Any
import logging
import re

from ..base_skill import BaseSkill, Tool, ToolParameter, SkillState, ToolType


logger = logging.getLogger(__name__)


class GreetingSkill(BaseSkill):
    """Greets callers and attempts to identify them.

    This is a built-in implementation that can be used directly
    or extended for custom greeting behavior.

    Example:
        ```python
        skill = GreetingSkill()
        engine.register_skill_class("greeting", GreetingSkill)
        ```
    """

    def __init__(self, config=None):
        super().__init__("greeting", "1.0.0", config)
        self.greeting_style = "friendly"
        self.agent_name = "Alex"

        if config and config.config:
            self.greeting_style = config.config.get("greeting_style", "friendly")
            self.agent_name = config.config.get("agent_name", "Alex")

    def get_tools(self) -> List[Tool]:
        """Get greeting skill tools."""
        return [
            Tool(
                name="lookup_caller",
                description="Look up caller by phone number",
                parameters=[
                    ToolParameter(
                        name="phone_number",
                        type="string",
                        description="The caller's phone number",
                        required=True
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._lookup_caller
            ),
            Tool(
                name="confirm_identity",
                description="Confirm and record caller identity",
                parameters=[
                    ToolParameter(
                        name="name",
                        type="string",
                        description="Caller's confirmed name",
                        required=True
                    ),
                    ToolParameter(
                        name="company",
                        type="string",
                        description="Company name if provided",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._confirm_identity
            ),
            Tool(
                name="get_greeting_message",
                description="Get the appropriate greeting message",
                parameters=[
                    ToolParameter(
                        name="identified",
                        type="boolean",
                        description="Whether caller has been identified",
                        required=False,
                        default=False
                    ),
                    ToolParameter(
                        name="name",
                        type="string",
                        description="Caller's name if known",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._get_greeting_message
            )
        ]

    def get_prompt(self) -> Optional[str]:
        """Get system prompt addition for greeting."""
        return f"""You are {self.agent_name}, starting a call.

CONTEXT AWARENESS:
- If 'source' is 'inbound': They called you. Be helpful, grateful, and ask how to assist immediately.
- If 'source' is 'outbound': You called them. Be respectful of time, get to the point, and bridge to value quickly.

OPENING FRAMEWORK:
1. Confirm you are speaking to the right person (if outbound).
2. State who you are and why you are calling (warmly).
3. Check if they have a brief moment: "Did I catch you at a bad time?" (Psychological trigger: people say "No" which means "Go ahead").

RAPPORT BUILDING:
- Mirror their energy (if they are fast, speak fast; if slow, speak slow).
- If they sound busy, acknowledge it: "I promise to be brief."

EARLY OBJECTIONS:
- "Who is this?": "It's {self.agent_name} from {{organization_id}}. I was reaching out because..."
- "I'm busy": "I completely understand. I can send an email, or is there a better time to chat for 2 minutes?"
- "Not interested": "That's fair. I haven't even told you why I called yet! Give me 30 seconds, and if it's not for you, I'll hang up. Fair?"
"""

    def on_call_start(self, state: SkillState) -> None:
        """Initialize greeting state at call start."""
        state.set("greeting_started", True)
        state.set("greeting_completed", False)
        state.set("caller_identified", False)
        logger.info(f"Greeting started for call {state.execution_id}")

    def _lookup_caller(self, phone_number: str, state: SkillState) -> Dict[str, Any]:
        """Look up caller by phone number.

        In production, this would query the database.
        For now, returns simulated data.
        """
        logger.info(f"Looking up caller: {phone_number}")

        # TODO: Integrate with actual database lookup
        # For now, return a placeholder response
        return {
            "found": False,
            "name": None,
            "company": None,
            "previous_calls": 0,
            "lead_status": "new"
        }

    def _confirm_identity(self, name: str, company: str = None, from_database: bool = False, state: SkillState = None) -> Dict[str, Any]:
        """Confirm caller identity and mark greeting as complete."""
        if state:
            state.set("caller_name", name)
            state.set("caller_company", company)
            state.set("caller_identified", True)
            state.set("greeting_completed", True)

            if from_database:
                state.set("lead_status", state.get("lead_status", "existing"))
            else:
                state.set("lead_status", "new")

        logger.info(f"Caller identified: {name} ({company or 'no company'})")

        return {
            "success": True,
            "confirmed": True,
            "state_updated": True,
            "name": name,
            "company": company,
            "caller_name": name,
            "caller_company": company,
            "next_skill": "qualification",
            "message": f"Welcome {name}! Let's discuss how we can help you."
        }

    def _get_greeting_message(self, identified: bool = False, name: str = None, state: SkillState = None) -> str:
        """Generate appropriate greeting message."""
        if identified and name:
            greetings = {
                "friendly": f"Hi {name}! This is {self.agent_name}. Thanks for calling! How can I help you today?",
                "professional": f"Good day {name}, this is {self.agent_name} speaking. How may I assist you today?",
                "casual": f"Hey {name}! {self.agent_name} here. What's up?"
            }
        else:
            greetings = {
                "friendly": f"Hello! This is {self.agent_name}. Thanks for calling! May I ask who's calling?",
                "professional": f"Good day, this is {self.agent_name}. May I know who's calling please?",
                "casual": f"Hi there! {self.agent_name} speaking. Who's this?"
            }

        return greetings.get(self.greeting_style, greetings["friendly"])


