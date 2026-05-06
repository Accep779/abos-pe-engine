#!/usr/bin/env python3
"""
Lead models with tenant isolation
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, Boolean, Text, ForeignKey, JSON, Numeric
from sqlalchemy.orm import relationship

from models.base import BaseModel


class Lead(BaseModel):
    """Lead/Prospect model."""
    __tablename__ = "leads"

    # Basic info
    name = Column(String(255), nullable=False)
    phone = Column(String(20), nullable=False)
    email = Column(String(255))
    company = Column(String(255))
    title = Column(String(100))

    # Source tracking
    source = Column(String(50), default="outbound")  # outbound, inbound, referral, campaign
    source_detail = Column(String(255))  # Campaign name, referral source, etc.
    utm_campaign = Column(String(100))
    utm_source = Column(String(100))
    utm_medium = Column(String(100))

    # Status
    status = Column(String(20), default="new")  # new, contacted, qualified, hot, warm, cold, converted, lost
    score = Column(Integer, default=0)  # 0-100 qualification score
    temperature = Column(String(10), default="cold")  # hot, warm, cold

    # Qualification data
    timeline = Column(String(50))  # Immediate, 1-3 months, 3-6 months, 6+ months
    budget = Column(String(50))
    budget_currency = Column(String(3), default="USD")
    decision_maker = Column(Boolean, default=False)
    pain_points = Column(JSON, default=list)
    competitors = Column(JSON, default=list)

    # Real Estate specific fields
    property_condition = Column(Text)
    timeline_score = Column(Integer)  # 1-10 priority
    asking_price = Column(Numeric(12, 2))
    motivation_score = Column(Integer)  # 1-10 priority

    # Engagement
    last_contact_at = Column(DateTime)
    next_follow_up_at = Column(DateTime)
    call_count = Column(Integer, default=0)
    email_count = Column(Integer, default=0)

    # Custom fields
    custom_fields = Column(JSON, default=dict)

    # CRM IDs
    hubspot_id = Column(String(50))
    pipedrive_id = Column(String(50))
    salesforce_id = Column(String(50))

    # Assigned to
    assigned_to = Column(String(36), ForeignKey("users.id"))

    # Relationships
    organization = relationship("Organization", back_populates="leads")
    calls = relationship("Call", back_populates="lead", lazy="dynamic")
    notes = relationship("LeadNote", back_populates="lead", lazy="dynamic")
    activities = relationship("LeadActivity", back_populates="lead", lazy="dynamic")
    assigned_user = relationship("User", foreign_keys=[assigned_to])

    def calculate_temperature(self):
        """Calculate lead temperature based on score."""
        if self.score >= 70:
            self.temperature = "hot"
        elif self.score >= 40:
            self.temperature = "warm"
        else:
            self.temperature = "cold"

    def to_dict(self, include_notes=False):
        data = {
            "id": self.id,
            "organization_id": self.organization_id,
            "name": self.name,
            "phone": self.phone,
            "email": self.email,
            "company": self.company,
            "title": self.title,
            "source": self.source,
            "source_detail": self.source_detail,
            "status": self.status,
            "score": self.score,
            "temperature": self.temperature,
            "timeline": self.timeline,
            "budget": self.budget,
            "decision_maker": self.decision_maker,
            "pain_points": self.pain_points,
            "competitors": self.competitors,
            "property_condition": self.property_condition,
            "timeline_score": self.timeline_score,
            "asking_price": self.asking_price,
            "motivation_score": self.motivation_score,
            "last_contact_at": self.last_contact_at.isoformat() if self.last_contact_at else None,
            "next_follow_up_at": self.next_follow_up_at.isoformat() if self.next_follow_up_at else None,
            "call_count": self.call_count,
            "assigned_to": self.assigned_to,
            "custom_fields": self.custom_fields,
            "hubspot_id": self.hubspot_id,
            "pipedrive_id": self.pipedrive_id,
            "salesforce_id": self.salesforce_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_notes:
            data["notes"] = [note.to_dict() for note in self.notes]
        return data


class LeadNote(BaseModel):
    """Notes attached to leads."""
    __tablename__ = "lead_notes"

    lead_id = Column(String(36), ForeignKey("leads.id"), nullable=False)
    content = Column(Text, nullable=False)
    note_type = Column(String(20), default="general")  # general, call, meeting, email
    created_by = Column(String(36), ForeignKey("users.id"))

    # Relationships
    lead = relationship("Lead", back_populates="notes")
    author = relationship("User", foreign_keys=[created_by])

    def to_dict(self):
        return {
            "id": self.id,
            "lead_id": self.lead_id,
            "content": self.content,
            "note_type": self.note_type,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class LeadActivity(BaseModel):
    """Activity log for leads."""
    __tablename__ = "lead_activities"

    lead_id = Column(String(36), ForeignKey("leads.id"), nullable=False)
    activity_type = Column(String(50), nullable=False)  # call_made, email_sent, status_changed, etc.
    description = Column(Text)
    activity_metadata = Column("metadata", JSON, default=dict)
    performed_by = Column(String(36), ForeignKey("users.id"))

    # Relationships
    lead = relationship("Lead", back_populates="activities")
    user = relationship("User", foreign_keys=[performed_by])

    def to_dict(self):
        return {
            "id": self.id,
            "lead_id": self.lead_id,
            "activity_type": self.activity_type,
            "description": self.description,
            "metadata": self.metadata,
            "performed_by": self.performed_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
