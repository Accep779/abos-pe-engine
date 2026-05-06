from typing import Optional, Dict, Any, List
from enum import Enum
import json
import uuid
from datetime import datetime
from sqlalchemy.orm import Session
from services.subsystem_logger import get_logger
from models import ThoughtLog

logger = get_logger("intelligence.base")

class AutonomyLevel(str, Enum):
    SUPERVISED = "SUPERVISED"
    SEMI_AUTONOMOUS = "SEMI_AUTONOMOUS"
    AUTONOMOUS = "AUTONOMOUS"

class AgentIdentity:
    """
    Represents the identity of an AI agent acting within VATE.
    Ensures traceability to both the agent's logic and its human supervisor.
    """
    def __init__(
        self,
        agent_id: str,
        supervisor_id: str,
        autonomy_level: AutonomyLevel = AutonomyLevel.SUPERVISED
    ):
        self.agent_id = agent_id
        self.supervisor_id = supervisor_id
        self.autonomy_level = autonomy_level

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "supervisor_id": self.supervisor_id,
            "autonomy_level": self.autonomy_level.value
        }

class BaseVateAgent:
    """
    Tier 4 Base Agent for VATE Intelligence.
    Natively supports reasoning transparency, dynamic planning, and self-correction.
    """
    def __init__(
        self, 
        identity: AgentIdentity, 
        db: Optional[Session] = None, 
        llm_manager: Optional[Any] = None
    ):
        self.identity = identity
        self.db = db
        self.llm_manager = llm_manager
        self.agent_name = self.identity.agent_id
        self.session_id = str(uuid.uuid4())

    async def log_thought(
        self,
        thought: str,
        metadata: Optional[Dict[str, Any]] = None,
        stage: str = "processing",
        confidence: Optional[float] = None
    ):
        """Log agent reasoning for transparency and traceability"""
        logger.info(f"[{self.agent_name}][{stage}] {thought}")
        
        if self.db:
            try:
                log_entry = ThoughtLog(
                    agent_id=self.agent_name,
                    session_id=self.session_id,
                    thought=thought,
                    stage=stage,
                    confidence=confidence,
                    metadata_json=json.dumps(metadata or {}),
                    subsystem=f"{self.agent_name}.{stage}"
                )
                self.db.add(log_entry)
                # We usually commit in the caller or use a context manager, 
                # but for thoughts we might want immediate persistence.
                await self.db.commit()
            except Exception as e:
                logger.error(f"Failed to persist thought log: {e}")

    async def decompose_goal(self, goal_intent: str, context: Dict) -> List[Dict]:
        """
        Autonomous Goal Decomposition (Tier 4).
        Allows the agent to plan its own execution sequence based on LLM reasoning.
        """
        if not self.llm_manager:
            logger.warning("No LLM clients provided for goal decomposition. Falling back to default plan.")
            return []

        # This will be implemented with specific prompt engineering in sub-agents
        # or kept generic here if specialized in the implementation guide.
        await self.log_thought(
            f"Decomposing goal: {goal_intent}",
            metadata={"context_keys": list(context.keys())},
            stage="PLANNING"
        )
        return []

    async def execute_with_reasoning(self, steps: List[Dict]) -> Dict:
        """
        Adaptive Execution Loop with Reasoning (Tier 4).
        Executes planned steps with transparent reasoning and error fallbacks.
        """
        results = {}
        for step in steps:
            action = step.get("action")
            await self.log_thought(
                f"Executing action: {action}",
                metadata={"step": step},
                stage="EXECUTION"
            )
            # Dispatch to method...
            # Implementation details handled in subclasses
        return results

    def get_audit_ctx(self) -> Dict[str, Any]:
        return self.identity.to_metadata()
