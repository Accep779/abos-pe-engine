"""
CallSession model for tracking LiveKit room status and call state transitions.
Phase 1.2: Call Status Webhooks

This model tracks the lifecycle of PE seller qualification calls.
"""

import uuid
from datetime import datetime
from enum import Enum
from sqlalchemy import Column, String, DateTime, Text, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID

from models.base import BaseModel


class CallStatus(str, Enum):
    """Call session status values."""
    INITIATED = "initiated"      # Room created, waiting for participant
    RINGING = "ringing"           # Outbound call in progress
    CONNECTED = "connected"       # Participant joined, call active
    COMPLETED = "completed"       # Call ended normally (skill completed)
    FAILED = "failed"             # Call ended prematurely
    NO_ANSWER = "no_answer"       # Call rang but no answer
    TIMEOUT = "timeout"           # Call timed out
    DISCONNECTED = "disconnected" # Participant disconnected


class CallSession(BaseModel):
    """
    Tracks LiveKit room sessions for PE seller qualification calls.

    Created when a call is initiated via /api/deals/:dealId/trigger-seller-call.
    Updated by LiveKit webhooks as call status changes.
    """
    __tablename__ = "call_sessions"

    # Primary key
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Foreign key to deal
    deal_id = Column(String(36), ForeignKey("deals.id"), nullable=False, index=True)

    # LiveKit room identification
    room_name = Column(String(255), nullable=False, unique=True, index=True)
    room_sid = Column(String(255), nullable=True)

    # Call status
    status = Column(String(50), default=CallStatus.INITIATED.value, nullable=False, index=True)

    # Participant information
    participant_identity = Column(String(255), nullable=True)
    participant_sid = Column(String(255), nullable=True)

    # SIP information
    sip_uri = Column(String(255), nullable=True)
    caller_id = Column(String(50), nullable=True)

    # Timing
    started_at = Column(DateTime, nullable=True)
    connected_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, nullable=True)

    # Failure handling
    failure_reason = Column(Text, nullable=True)
    disconnect_code = Column(String(50), nullable=True)

    # Qualification result (populated by AI agent)
    skill_completed = Column(String(10), default="false")
    skill_outcome = Column(String(50), nullable=True)  # qualified, not_qualified, callback
    qualification_result = Column(JSON, nullable=True)

    # Metadata
    call_metadata = Column(JSON, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<CallSession {self.id} deal={self.deal_id} status={self.status}>"

    def to_dict(self):
        """Convert to dictionary for API responses."""
        return {
            "id": str(self.id),
            "deal_id": self.deal_id,
            "room_name": self.room_name,
            "room_sid": self.room_sid,
            "status": self.status,
            "participant_identity": self.participant_identity,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "connected_at": self.connected_at.isoformat() if self.connected_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "duration_seconds": self.duration_seconds,
            "failure_reason": self.failure_reason,
            "skill_completed": self.skill_completed,
            "skill_outcome": self.skill_outcome,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None
        }

    @classmethod
    def create_from_call_request(cls, deal_id: str, room_name: str, sip_uri: str, caller_id: str = None):
        """Factory method to create a new call session."""
        return cls(
            deal_id=deal_id,
            room_name=room_name,
            sip_uri=sip_uri,
            caller_id=caller_id,
            status=CallStatus.INITIATED.value,
            started_at=datetime.utcnow()
        )

    def mark_ringing(self):
        """Mark call as ringing."""
        self.status = CallStatus.RINGING.value
        self.updated_at = datetime.utcnow()

    def mark_connected(self, participant_identity: str, participant_sid: str = None):
        """Mark call as connected."""
        self.status = CallStatus.CONNECTED.value
        self.participant_identity = participant_identity
        self.participant_sid = participant_sid
        self.connected_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()

    def mark_completed(self, skill_outcome: str = None, qualification_result: dict = None):
        """Mark call as completed successfully."""
        self.status = CallStatus.COMPLETED.value
        self.skill_completed = "true"
        self.skill_outcome = skill_outcome
        self.qualification_result = qualification_result
        self.ended_at = datetime.utcnow()
        if self.connected_at:
            self.duration_seconds = int((self.ended_at - self.connected_at).total_seconds())
        self.updated_at = datetime.utcnow()

    def mark_failed(self, reason: str, disconnect_code: str = None):
        """Mark call as failed."""
        self.status = CallStatus.FAILED.value
        self.failure_reason = reason
        self.disconnect_code = disconnect_code
        self.ended_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()

    def mark_no_answer(self):
        """Mark call as no answer."""
        self.status = CallStatus.NO_ANSWER.value
        self.ended_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()

    def mark_timeout(self):
        """Mark call as timed out."""
        self.status = CallStatus.TIMEOUT.value
        self.ended_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()


# Import Integer at module level for duration_seconds
from sqlalchemy import Integer