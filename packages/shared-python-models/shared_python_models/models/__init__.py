"""
Models submodule for shared_python_models.

Exposes all canonical Pydantic schemas for cross-service contract conformity.

Usage:
    from shared_python_models.models.deal import DealIntakePayload, DealStatus
    from shared_python_models.models.agent import AgentThoughtSchema, HumanApprovalTelemetry
    from shared_python_models.models.workflow import WorkflowSignal, HumanApprovalSignal
"""
from shared_python_models.models.deal import (
    DealStatus,
    DealIntakePayload,
    DealAuditResult,
    DealResponse,
)
from shared_python_models.models.agent import (
    AgentThoughtSchema,
    AgentResultSchema,
    HumanApprovalTelemetry,
)
from shared_python_models.models.workflow import (
    WorkflowSignal,
    HumanApprovalSignal,
)

__all__ = [
    # Deal
    "DealStatus",
    "DealIntakePayload",
    "DealAuditResult",
    "DealResponse",
    # Agent
    "AgentThoughtSchema",
    "AgentResultSchema",
    "HumanApprovalTelemetry",
    # Workflow
    "WorkflowSignal",
    "HumanApprovalSignal",
]
