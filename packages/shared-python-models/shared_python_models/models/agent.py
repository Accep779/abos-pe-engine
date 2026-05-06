"""
Shared agent communication schemas for the aBOS PE Engine.

These schemas define the contract for inter-agent and agent-to-human data flows.
"""

from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class AgentThoughtSchema(BaseModel):
    """
    Serialized form of an AgentThought record.
    Used when the MemoryService returns recalled thoughts to agents.
    
    The ORM model (AgentThought) stays in cephly-temporal.
    This Pydantic schema is the read contract.
    """
    agent: str = Field(..., description="Agent type identifier, e.g. 'financial', 'human'")
    type: str = Field(..., description="Thought category: 'analysis', 'observation', 'approval_telemetry'")
    summary: str = Field(..., description="Human-readable summary of the thought")
    reasoning: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Detailed agent reasoning stored as JSON"
    )
    confidence_score: Optional[float] = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Agent's self-reported confidence in this thought"
    )
    created_at: Optional[str] = Field(
        default=None,
        description="ISO 8601 timestamp of when this thought was recorded"
    )


class AgentResultSchema(BaseModel):
    """
    Generic structured output from any specialist agent.
    Used as the base return type for Financial, Legal, and Strategy agents.
    """
    agent_type: str = Field(..., description="Which agent produced this result")
    success: bool = Field(..., description="Whether the agent completed without error")
    summary: Optional[str] = Field(default=None, description="Plain text result summary")
    data: Optional[Dict[str, Any]] = Field(default=None, description="Full structured output")
    error: Optional[str] = Field(default=None, description="Error message if success=False")


class HumanApprovalTelemetry(BaseModel):
    """
    Rich telemetry captured from the DealApprovalModal in the Command Center.
    Stored as an AgentThought with agent_type='human' for adaptive learning.
    
    Used by:
      - command-center: emitted on deal approval/rejection
      - cephly-temporal: received at /api/deals/{id}/approve, stored for FinancialAuditor recall
    """
    deal_id: str
    approved: bool
    time_spent_ms: Optional[int] = Field(
        default=None,
        description="Milliseconds the reviewer spent on the modal"
    )
    viewed_reasoning: Optional[bool] = Field(
        default=None,
        description="Whether the reviewer expanded the AI reasoning section"
    )
    approval_as_is: Optional[bool] = Field(
        default=None,
        description="True if approved without any modifications"
    )
    scrutiny_level: Optional[str] = Field(
        default=None,
        description="Derived: 'high' if viewed_reasoning and time > 30s, else 'low'"
    )
