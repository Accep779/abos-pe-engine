"""
Built-in setter skill for the sales agent.

Handles appointment setting and scheduling.
Loaded from skills/setter.skill.md configuration.
"""
from typing import List, Optional, Dict, Any
import logging
from datetime import datetime, timedelta

from ..base_skill import BaseSkill, Tool, ToolParameter, SkillState, ToolType

logger = logging.getLogger(__name__)

class SetterSkill(BaseSkill):
    """Handles appointment booking and scheduling.
    
    Tools:
    - check_availability: Check for open slots
    - book_appointment: Confirm a booking
    """

    def __init__(self, config=None):
        super().__init__("setter", "1.0.0", config)
        self.calendar_provider = "mock" # or "google", "outlook"

    def get_tools(self) -> List[Tool]:
        """Get setter skill tools."""
        return [
            Tool(
                name="check_availability",
                description="Check for available appointment slots",
                parameters=[
                    ToolParameter(
                        name="preferred_date",
                        type="string",
                        description="Preferred date (YYYY-MM-DD) or 'tomorrow', 'next week'",
                        required=False
                    ),
                    ToolParameter(
                        name="preferred_time",
                        type="string",
                        description="Preferred time of day (morning, afternoon, or specific time)",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._check_availability
            ),
            Tool(
                name="book_appointment",
                description="Book a specific appointment slot",
                parameters=[
                    ToolParameter(
                        name="slot_time",
                        type="string",
                        description="The specific ISO timestamp of the slot to book",
                        required=True
                    ),
                    ToolParameter(
                        name="email",
                        type="string",
                        description="Lead's email address for confirmation",
                        required=True
                    ),
                    ToolParameter(
                        name="name",
                        type="string",
                        description="Lead's name",
                        required=False
                    )
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._book_appointment
            )
        ]

    def get_prompt(self) -> Optional[str]:
        """Get system prompt addition for setter."""
        return """You are an expert appointment setter.
Your GOAL is to get the user to agree to a specific time for a follow-up meeting.

PERSUASION FRAMEWORK:
1. Recap Value: "Based on what you said about {pain_point}, I think our Specialist can show you how to fix that."
2. Commitment Escalation: "Does it make sense to see a 15-min demo?" (Get a 'Yes' first)
3. Urgency: "Our team is pretty booked, but I have two slots tomorrow. Morning or afternoon?"

GUIDELINES:
- Offer 2-3 specific times (e.g., "Tuesday at 2pm EST").
- Be persuasive but respectful.
- Once a time is agreed, IMMEDIATELY call the `book_appointment` tool.
- Confirm the email address before booking.

FALLBACK:
- If they can't commit: "Totally fine. Can I send you a case study instead? What's the best email?"
"""

    def on_enter(self, state: SkillState) -> None:
        """Called when this skill becomes active."""
        logger.info(f"Entered Setter skill for call {state.execution_id}")

    def _check_availability(self, preferred_date: str = None, preferred_time: str = None, state: SkillState = None) -> Dict[str, Any]:
        """Mock availability check."""
        logger.info(f"Checking availability: {preferred_date} {preferred_time}")
        
        # Mock logic: Generate 3 slots for tomorrow
        tomorrow = datetime.now() + timedelta(days=1)
        slots = [
            (tomorrow.replace(hour=10, minute=0), "10:00 AM"),
            (tomorrow.replace(hour=14, minute=0), "2:00 PM"),
            (tomorrow.replace(hour=16, minute=30), "4:30 PM"),
        ]
        
        formatted_slots = [
            {"iso": dt.isoformat(), "display": f"{dt.strftime('%A, %B %d')} at {lbl}"}
            for dt, lbl in slots
        ]

        return {
            "available_slots": formatted_slots,
            "message": f"I have the following times available for {preferred_date or 'tomorrow'}: " + ", ".join([s['display'] for s in formatted_slots])
        }

    def _book_appointment(self, slot_time: str, email: str, name: str = None, state: SkillState = None) -> Dict[str, Any]:
        """Mock appointment booking."""
        logger.info(f"Booking appointment: {slot_time} for {email}")
        
        # In a real app, this would call Google Calendar API or CRM
        
        success_msg = f"Great! I have confirmed your appointment for {slot_time}. A confirmation email has been sent to {email}."
        
        if state:
            state.set("appointment_booked", True)
            state.set("appointment_time", slot_time)
        
        return {
            "success": True,
            "confirmation_code": "BK-" + datetime.now().strftime("%H%M%S"),
            "slot_time": slot_time,
            "message": success_msg,
            "next_skill": "closing" # Suggest moving to closing after booking
        }
