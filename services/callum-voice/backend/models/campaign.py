#!/usr/bin/env python3
"""
Campaign model
"""
from sqlalchemy import Column, String, Integer, Boolean, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from models.base import BaseModel

class Campaign(BaseModel):
    """Campaign for batch calling."""
    __tablename__ = "campaigns"

    name = Column(String(255), nullable=False)
    description = Column(Text)

    # Configuration
    script_template_id = Column(String(36))
    lead_source = Column(String(50))
    max_calls_per_day = Column(Integer, default=100)
    time_window_start = Column(String(5))  # HH:MM format
    time_window_end = Column(String(5))
    timezone = Column(String(50), default="UTC")

    # Targeting
    target_lead_status = Column(String(20))  # Only call leads with this status
    exclude_recently_called = Column(Boolean, default=True)  # Days since last call
    min_days_since_last_call = Column(Integer, default=3)

    # Status
    status = Column(String(20), default="draft")  # draft, scheduled, active, paused, completed
    scheduled_start = Column(DateTime)
    actual_start = Column(DateTime)
    completed_at = Column(DateTime)

    # Stats
    total_leads = Column(Integer, default=0)
    leads_processed = Column(Integer, default=0)
    calls_made = Column(Integer, default=0)
    calls_completed = Column(Integer, default=0)
    calls_failed = Column(Integer, default=0)
    hot_leads_generated = Column(Integer, default=0)
    meetings_booked = Column(Integer, default=0)
    total_duration = Column(Integer, default=0)
    total_cost_cents = Column(Integer, default=0)

    # Created by
    created_by = Column(String(36), ForeignKey("users.id"))

    # Relationships
    calls = relationship("Call", back_populates="campaign", lazy="dynamic")
    creator = relationship("User", foreign_keys=[created_by])

    def calculate_progress(self):
        """Calculate campaign progress percentage."""
        if self.total_leads > 0:
            return (self.leads_processed / self.total_leads) * 100
        return 0

# Note: to_dict is inherited from BaseModel but overridden here with specific fields
    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "name": self.name,
            "description": self.description,
            "status": self.status,
            "script_template_id": self.script_template_id,
            "max_calls_per_day": self.max_calls_per_day,
            "time_window_start": self.time_window_start,
            "time_window_end": self.time_window_end,
            "total_leads": self.total_leads,
            "leads_processed": self.leads_processed,
            "calls_made": self.calls_made,
            "calls_completed": self.calls_completed,
            "hot_leads_generated": self.hot_leads_generated,
            "meetings_booked": self.meetings_booked,
            "progress": self.calculate_progress(),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
