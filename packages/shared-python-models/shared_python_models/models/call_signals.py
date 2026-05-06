"""
Call Status Signal for Temporal Workflow
Phase 1.2: Call Status Webhooks

Defines the signal structure for call status changes from LiveKit webhooks.
"""

from typing import Optional
from pydantic import Field
from shared_python_models.models.workflow import WorkflowSignal


class CallStatusSignal(WorkflowSignal):
    """
    Signal for call status changes from LiveKit webhooks.

    Sent by the Callum webhook handler when:
    - Call fails (participant_left before skill completed)
    - Call times out
    - Call has no answer

    The AcquisitionWorkflow handles this signal to gracefully
    transition the deal state.
    """
    signal_name: str = Field(
        default="call_status",
        description="Signal name for call status updates"
    )

    deal_id: str = Field(
        ...,
        description="The deal ID associated with the call"
    )

    room_name: str = Field(
        ...,
        description="The LiveKit room name"
    )

    status: str = Field(
        ...,
        description="Call status: initiated, connected, completed, failed, no_answer, timeout"
    )

    failure_reason: Optional[str] = Field(
        default=None,
        description="Reason for failure if status is 'failed'"
    )

    disconnect_code: Optional[str] = Field(
        default=None,
        description="LiveKit disconnect code"
    )

    duration_seconds: Optional[int] = Field(
        default=None,
        description="Call duration in seconds if available"
    )

    skill_completed: Optional[bool] = Field(
        default=False,
        description="Whether the AI skill completed before disconnect"
    )


class CallFailedSignal(WorkflowSignal):
    """
    Signal specifically for call failure events.

    This is a specialized version of CallStatusSignal for
    explicit failure handling in the workflow.
    """
    signal_name: str = Field(
        default="call_failed",
        description="Signal name for call failures"
    )

    deal_id: str = Field(
        ...,
        description="The deal ID associated with the failed call"
    )

    room_name: str = Field(
        ...,
        description="The LiveKit room name"
    )

    reason: str = Field(
        ...,
        description="Reason for call failure: no_answer, timeout, participant_left_early, sip_error"
    )

    timestamp: Optional[str] = Field(
        default=None,
        description="ISO timestamp of when the failure occurred"
    )

    # The workflow should set auto_qualify based on the failure reason
    # Most failures should NOT auto-qualify - they should retry or require manual intervention


# ============================================================================
# Export
# ============================================================================

__all__ = ["CallStatusSignal", "CallFailedSignal"]