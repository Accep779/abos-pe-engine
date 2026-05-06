#!/usr/bin/env python3
"""
Call and Campaign models
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, Boolean, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import TSVECTOR

from models.base import BaseModel


class Call(BaseModel):
    """Call record model."""
    __tablename__ = "calls"

    # Relations
    lead_id = Column(String(36), ForeignKey("leads.id"), nullable=False)
    campaign_id = Column(String(36), ForeignKey("campaigns.id"))

    # Phone numbers
    from_number = Column(String(20), nullable=False)
    to_number = Column(String(20), nullable=False)

    # Call metadata
    status = Column(String(20), default="scheduled")  # scheduled, queued, ringing, in_progress, completed, failed, no_answer, voicemail
    direction = Column(String(10), default="outbound")  # outbound, inbound
    started_at = Column(DateTime)
    ended_at = Column(DateTime)
    duration = Column(Integer, default=0)  # seconds
    answered_at = Column(DateTime)

    # Twilio/Provider data
    twilio_call_sid = Column(String(50), unique=True, index=True)
    twilio_parent_call_sid = Column(String(50))
    provider = Column(String(20), default="twilio")  # twilio, telnyx, etc.
    provider_metadata = Column(JSON, default=dict)

    # Media
    recording_url = Column(String(500))
    recording_duration = Column(Integer)
    recording_downloaded = Column(Boolean, default=False)

    # AI data
    transcript = Column(JSON, default=list)  # [{"speaker": "agent/lead", "text": "...", "timestamp": ..., "confidence": 0.95}]
    summary = Column(Text)
    sentiment_score = Column(Integer)  # -100 to 100

    # Qualification results
    qualification_data = Column(JSON, default=dict)
    qualification_complete = Column(Boolean, default=False)
    qualification_score = Column(Integer, default=0)

    # Outcomes
    outcome = Column(String(20))  # qualified, not_interested, callback, meeting_booked, no_answer, wrong_number, dnc
    outcome_reason = Column(Text)
    next_action = Column(String(50))
    next_action_date = Column(DateTime)
    meeting_booked = Column(Boolean, default=False)
    meeting_date = Column(DateTime)

    # Agent info
    agent_version = Column(String(20))
    agent_prompt_variant = Column(String(50))
    confidence_score = Column(Integer)  # AI confidence in assessment

    # Quality metrics
    talk_time_agent = Column(Integer, default=0)  # seconds
    talk_time_lead = Column(Integer, default=0)
    silence_duration = Column(Integer, default=0)
    interruptions = Column(Integer, default=0)

    # Cost tracking
    cost_cents = Column(Integer, default=0)  # Total cost in cents
    ai_cost_cents = Column(Integer, default=0)  # AI services cost
    telecom_cost_cents = Column(Integer, default=0)  # Telecom cost

    # Retry tracking
    attempt_number = Column(Integer, default=1)  # Which attempt this is (1, 2, 3)
    max_attempts = Column(Integer, default=3)  # Maximum retry attempts
    previous_call_id = Column(String(36), ForeignKey("calls.id"), nullable=True)  # Link to previous attempt
    next_scheduled_attempt = Column(DateTime, nullable=True)  # When to retry next
    retry_reason = Column(String(50), nullable=True)  # no_answer, busy, voicemail, error
    is_retry = Column(Boolean, default=False)  # Whether this is a retry call

    # AMD (Answering Machine Detection) results
    amd_status = Column(String(20), nullable=True)  # human, machine, unknown
    amd_confidence = Column(Integer, nullable=True)  # 0-100 confidence score
    voicemail_detected = Column(Boolean, default=False)
    voicemail_beep_detected = Column(Boolean, default=False)  # Beep after greeting

    # Relationships
    organization = relationship("Organization", back_populates="calls")
    lead = relationship("Lead", back_populates="calls")
    campaign = relationship("Campaign", back_populates="calls")
    transcripts = relationship("CallTranscript", back_populates="call", lazy="dynamic")

    def calculate_duration(self):
        """Calculate call duration from start and end times."""
        if self.started_at and self.ended_at:
            delta = self.ended_at - self.started_at
            self.duration = int(delta.total_seconds())

    def calculate_cost(self):
        """Calculate total call cost."""
        self.cost_cents = self.ai_cost_cents + self.telecom_cost_cents

    def to_dict(self, include_transcript=False):
        data = {
            "id": self.id,
            "organization_id": self.organization_id,
            "lead_id": self.lead_id,
            "campaign_id": self.campaign_id,
            "from_number": self.from_number,
            "to_number": self.to_number,
            "status": self.status,
            "direction": self.direction,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "duration": self.duration,
            "recording_url": self.recording_url,
            "recording_duration": self.recording_duration,
            "summary": self.summary,
            "sentiment_score": self.sentiment_score,
            "qualification_data": self.qualification_data,
            "qualification_complete": self.qualification_complete,
            "qualification_score": self.qualification_score,
            "outcome": self.outcome,
            "outcome_reason": self.outcome_reason,
            "next_action": self.next_action,
            "next_action_date": self.next_action_date.isoformat() if self.next_action_date else None,
            "meeting_booked": self.meeting_booked,
            "meeting_date": self.meeting_date.isoformat() if self.meeting_date else None,
            "agent_version": self.agent_version,
            "confidence_score": self.confidence_score,
            "cost_cents": self.cost_cents,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_transcript:
            data["transcript"] = self.transcript
            # Removed synchronous self.transcripts access to avoid async errors
            # Transcripts should be fetched via separate query if needed
            data["transcripts"] = []
        return data


class CallTranscript(BaseModel):
    """Individual transcript segments."""
    __tablename__ = "call_transcripts"

    call_id = Column(String(36), ForeignKey("calls.id"), nullable=False)
    speaker = Column(String(20), nullable=False)  # agent, lead, system
    text = Column(Text, nullable=False)
    timestamp = Column(DateTime, nullable=False)
    confidence = Column(String(10))
    sequence_number = Column(Integer, nullable=False)
    word_timings = Column(JSON)  # Detailed word-level timestamps

    # Full-text search vector for PostgreSQL (use Text for SQLite testing)
    import os
    if os.environ.get("ENV") == "test" or "sqlite" in os.environ.get("DATABASE_URL", ""):
        from sqlalchemy import Text
        search_vector = Column(Text)
    else:
        search_vector = Column(TSVECTOR)

    # Relationships
    call = relationship("Call", back_populates="transcripts")

    __table_args__ = (
        Index("ix_call_transcripts_search_vector", "search_vector", postgresql_using="gin"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "call_id": self.call_id,
            "speaker": self.speaker,
            "text": self.text,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "confidence": self.confidence,
            "sequence_number": self.sequence_number,
            "word_timings": self.word_timings,
        }


