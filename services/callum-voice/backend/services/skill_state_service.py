#!/usr/bin/env python3
"""
Skill State Service

Handles persistence of skill state to database and updates to lead qualification data.
"""
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from models.skill import Skill, SkillState, SkillExecution
from models.lead import Lead
from models.call import Call

logger = logging.getLogger(__name__)


class SkillStateService:
    """Service for managing skill state persistence."""

    def __init__(self, db: AsyncSession, organization_id: str):
        self.db = db
        self.organization_id = organization_id

    async def get_or_create_skill(self, skill_name: str) -> Skill:
        """Get existing skill or create placeholder for built-in skills."""
        result = await self.db.execute(
            select(Skill).where(
                Skill.name == skill_name,
                Skill.organization_id == self.organization_id
            )
        )
        skill = result.scalar_one_or_none()

        if not skill:
            # Create placeholder for built-in skills
            skill = Skill(
                organization_id=self.organization_id,
                name=skill_name,
                version="1.0.0",
                description=f"Built-in skill: {skill_name}",
                source_type="builtin",
                is_active=True,
                is_loaded=True
            )
            self.db.add(skill)
            await self.db.flush()
            logger.info(f"Created skill record for {skill_name}")

        return skill

    async def load_skill_state(
        self,
        skill_name: str,
        call_id: Optional[str] = None,
        lead_id: Optional[str] = None,
        default_data: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Load skill state from database.

        Returns state_data dict. If no state exists, returns default_data.
        """
        skill = await self.get_or_create_skill(skill_name)

        # Build query based on context
        query = select(SkillState).where(
            SkillState.skill_id == skill.id,
            SkillState.organization_id == self.organization_id,
            SkillState.is_active == True
        )

        if call_id:
            query = query.where(SkillState.call_id == call_id)
        if lead_id:
            query = query.where(SkillState.lead_id == lead_id)

        query = query.order_by(SkillState.updated_at.desc())

        result = await self.db.execute(query)
        state = result.scalar_one_or_none()

        if state:
            state.access()
            await self.db.flush()
            logger.debug(f"Loaded skill state for {skill_name}")
            return state.state_data or {}

        logger.debug(f"No existing state for {skill_name}, using defaults")
        return default_data or {}

    async def save_skill_state(
        self,
        skill_name: str,
        state_data: Dict[str, Any],
        call_id: Optional[str] = None,
        lead_id: Optional[str] = None,
        execution_id: Optional[str] = None
    ) -> SkillState:
        """Save skill state to database."""
        skill = await self.get_or_create_skill(skill_name)

        # Look for existing state
        query = select(SkillState).where(
            SkillState.skill_id == skill.id,
            SkillState.organization_id == self.organization_id,
            SkillState.is_active == True
        )

        if call_id:
            query = query.where(SkillState.call_id == call_id)
        if lead_id:
            query = query.where(SkillState.lead_id == lead_id)

        result = await self.db.execute(query)
        state = result.scalar_one_or_none()

        if state:
            # Update existing state
            state.update_state(state_data, merge=False)
            logger.debug(f"Updated skill state for {skill_name}")
        else:
            # Create new state
            state = SkillState(
                organization_id=self.organization_id,
                skill_id=skill.id,
                call_id=call_id,
                lead_id=lead_id,
                execution_id=execution_id,
                state_data=state_data,
                context_type="call" if call_id else "lead" if lead_id else "global",
                is_active=True
            )
            self.db.add(state)
            logger.info(f"Created new skill state for {skill_name}")

        await self.db.flush()
        return state

    async def record_skill_execution(
        self,
        skill_name: str,
        tool_name: str,
        input_data: Dict[str, Any],
        output_data: Dict[str, Any],
        call_id: Optional[str] = None,
        lead_id: Optional[str] = None,
        state_snapshot: Optional[Dict[str, Any]] = None,
        duration_ms: Optional[int] = None,
        success: bool = True,
        error_message: Optional[str] = None
    ) -> SkillExecution:
        """Record a skill tool execution."""
        skill = await self.get_or_create_skill(skill_name)

        # Update skill execution stats
        skill.record_execution(success=success, error_message=error_message)

        # Create execution record
        execution = SkillExecution(
            organization_id=self.organization_id,
            skill_id=skill.id,
            call_id=call_id,
            lead_id=lead_id,
            tool_name=tool_name,
            input_data=input_data,
            output_data=output_data,
            state_snapshot=state_snapshot or {},
            started_at=datetime.utcnow(),
            status="completed" if success else "failed",
            error_message=error_message,
            duration_ms=duration_ms
        )

        self.db.add(execution)
        await self.db.flush()

        logger.info(f"Recorded execution of {skill_name}.{tool_name} - {execution.status}")
        return execution

    async def update_lead_qualification(
        self,
        lead_id: str,
        qualification_data: Dict[str, Any]
    ) -> Optional[Lead]:
        """Update lead with qualification data from skill.

        Extracts BANT criteria and updates lead model.
        Uses row-level locking (FOR UPDATE) to prevent race conditions during concurrent calls.
        """
        # --- CRITICAL REMEDIATION: Concurrent State Protection ---
        query = select(Lead).where(
            Lead.id == lead_id,
            Lead.organization_id == self.organization_id
        )
        
        # PostgreSQL supports FOR UPDATE, SQLite (used in tests) does not
        # Check dialect safely from the engine or session
        bind = self.db.get_bind()
        if bind.dialect.name != "sqlite":
            query = query.with_for_update()
            
        result = await self.db.execute(query)
        lead = result.scalar_one_or_none()

        if not lead:
            logger.warning(f"Lead {lead_id} not found for qualification update")
            return None

        # Extract data from qualification skill state
        responses = qualification_data.get("responses", {})
        bant = qualification_data.get("bant_criteria", {})
        score = qualification_data.get("qualification_score", 0)
        recommendation = qualification_data.get("recommendation", "cold")

        # Update lead fields
        lead.score = score

        # Map recommendation to status/temperature
        if recommendation == "hot":
            lead.temperature = "hot"
            lead.status = "hot"
        elif recommendation == "warm":
            lead.temperature = "warm"
            lead.status = "qualified"
        else:
            lead.temperature = "cold"
            lead.status = "contacted"

        # Extract real-estate specific fields from state data
        if "property_condition" in qualification_data:
            lead.property_condition = qualification_data["property_condition"]
        if "timeline_score" in qualification_data:
            lead.timeline_score = qualification_data["timeline_score"]
        if "asking_price" in qualification_data:
            lead.asking_price = qualification_data["asking_price"]
        if "motivation_score" in qualification_data:
            lead.motivation_score = qualification_data["motivation_score"]

        # Extract timeline from responses
        for q_id, response in responses.items():
            answer = response.get("answer", "").lower()

            # Timeline detection
            if any(word in answer for word in ["immediate", "asap", "right away", "this week"]):
                lead.timeline = "immediate"
            elif any(word in answer for word in ["1-3", "next month", "few weeks"]):
                lead.timeline = "1-3 months"
            elif any(word in answer for word in ["3-6", "quarter", "few months"]):
                lead.timeline = "3-6 months"
            elif any(word in answer for word in ["6+", "next year", "long term"]):
                lead.timeline = "6+ months"

            # Budget detection
            if any(word in answer for word in ["budget", "$", "allocated", "approved"]):
                if "yes" in answer or "have" in answer:
                    lead.budget = "confirmed"
                elif "working" in answer or "planning" in answer:
                    lead.budget = "in_progress"

            # Decision maker detection
            if any(word in answer for word in ["decision", "approve", "authorize"]):
                if "me" in answer or "i am" in answer:
                    lead.decision_maker = True

        # Update pain points from responses
        pain_points = []
        for q_id, response in responses.items():
            answer = response.get("answer", "")
            if len(answer) > 10:  # Only substantial answers
                pain_points.append(answer[:200])  # Limit length
        if pain_points:
            lead.pain_points = pain_points[:5]  # Store top 5

        # Update call count
        lead.call_count = lead.call_count + 1 if lead.call_count else 1
        lead.last_contact_at = datetime.utcnow()

        # Store qualification data in custom_fields
        if not lead.custom_fields:
            lead.custom_fields = {}
        lead.custom_fields["qualification_data"] = qualification_data
        lead.custom_fields["bant_criteria"] = bant

        await self.db.flush()
        logger.info(f"Updated lead {lead_id} - Score: {score}, Temp: {lead.temperature}")
        return lead

    async def get_call_qualification_summary(
        self,
        call_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get qualification summary for a completed call."""
        # Get qualification skill state
        skill = await self.get_or_create_skill("qualification")

        result = await self.db.execute(
            select(SkillState).where(
                SkillState.skill_id == skill.id,
                SkillState.call_id == call_id,
                SkillState.organization_id == self.organization_id
            ).order_by(SkillState.updated_at.desc())
        )
        state = result.scalar_one_or_none()

        if not state:
            return None

        return {
            "qualification_completed": state.state_data.get("qualification_completed", False),
            "score": state.state_data.get("qualification_score", 0),
            "recommendation": state.state_data.get("recommendation", "cold"),
            "bant_criteria": state.state_data.get("bant_criteria", {}),
            "responses": state.state_data.get("responses", {}),
            "current_question": state.state_data.get("current_question", 0),
        }

    async def get_lead_qualification_history(
        self,
        lead_id: str
    ) -> list:
        """Get qualification history for a lead across all calls."""
        result = await self.db.execute(
            select(SkillExecution).where(
                SkillExecution.lead_id == lead_id,
                SkillExecution.organization_id == self.organization_id,
                SkillExecution.tool_name.in_([
                    "record_answer",
                    "calculate_score",
                    "escalate_to_human"
                ])
            ).order_by(SkillExecution.started_at.desc())
        )
        executions = result.scalars().all()

        return [
            {
                "tool_name": e.tool_name,
                "status": e.status,
                "started_at": e.started_at.isoformat() if e.started_at else None,
                "output_data": e.output_data,
                "call_id": e.call_id
            }
            for e in executions
        ]
