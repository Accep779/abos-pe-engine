"""
Shared workflow signal schemas for the aBOS PE Engine.

These models define the contracts for Temporal workflow signals and
HTTP signal proxies routed through the OpenClaw Gateway.

Phase 2.3: All signals now include tenant_id for tenant isolation.
"""

from typing import Optional, Dict, Any
from pydantic import BaseModel, Field


class WorkflowSignal(BaseModel):
    """
    Generic Temporal workflow signal payload.

    Used by:
      - command-center: when sending NDA, funding, or approval signals
      - openclaw-gateway: when proxying signals to cephly-temporal
      - cephly-temporal: when receiving signals at /api/deals/signal

    Phase 2.3: Includes tenant_id for signal verification.
    """
    workflow_id: str = Field(..., description="The Temporal workflow ID to signal")
    signal_name: str = Field(
        ...,
        description="Signal handler name, e.g. 'nda_signed', 'fund_transfer_confirmed', 'human_approved'"
    )
    tenant_id: Optional[str] = Field(
        default=None,
        description="Tenant ID for signal verification (Phase 2.3 tenant isolation)"
    )
    payload: Optional[Dict[str, Any]] = Field(
        default={},
        description="Optional signal data passed to the workflow handler"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "workflow_id": "acme-fund::Acquire-abc123",
                "signal_name": "human_approved",
                "tenant_id": "acme-fund",
                "payload": {"reviewer": "admin", "notes": "Checked legal docs"}
            }
        }


class HumanApprovalSignal(WorkflowSignal):
    """
    Specialized signal for human deal approval, extending the generic signal contract.
    Pre-fills signal_name and includes typed approval metadata.
    """
    signal_name: str = "human_approved"
    deal_id: str = Field(..., description="The deal ID being approved")
    notes: Optional[str] = Field(
        default=None,
        description="Optional reviewer notes attached to the approval"
    )
