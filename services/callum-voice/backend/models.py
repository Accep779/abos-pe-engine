#!/usr/bin/env python3
"""
Database models for AI Sales Agent
"""
from sqlalchemy import create_engine, Column, String, Integer, DateTime, Text, Boolean, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import os

Base = declarative_base()

class Lead(Base):
    __tablename__ = "leads"
    
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    email = Column(String)
    company = Column(String)
    source = Column(String, default="outbound")
    status = Column(String, default="new")  # new, contacted, qualified, hot, warm, cold, converted, lost
    score = Column(Integer, default=0)  # 0-100 qualification score
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_contact = Column(DateTime)
    notes = Column(Text)
    custom_fields = Column(JSON)  # Flexible fields for different industries
    
    # CRM sync fields
    hubspot_id = Column(String)
    pipedrive_id = Column(String)
    salesforce_id = Column(String)

class Call(Base):
    __tablename__ = "calls"
    
    id = Column(String, primary_key=True)
    lead_id = Column(String, nullable=False)
    lead_phone = Column(String, nullable=False)
    
    # Call metadata
    status = Column(String, default="scheduled")  # scheduled, ringing, in_progress, completed, failed, no_answer
    direction = Column(String, default="outbound")  # outbound, inbound
    started_at = Column(DateTime)
    ended_at = Column(DateTime)
    duration = Column(Integer, default=0)  # seconds
    
    # Media
    recording_url = Column(String)
    recording_duration = Column(Integer)
    
    # AI data
    transcript = Column(JSON)  # [{"speaker": "agent/lead", "text": "...", "timestamp": ...}]
    summary = Column(Text)  # AI-generated call summary
    
    # Qualification data
    qualification_answers = Column(JSON)  # Store qualification script responses
    pain_points = Column(JSON)
    timeline = Column(String)
    budget = Column(String)
    decision_maker = Column(Boolean)
    competitors_mentioned = Column(JSON)
    
    # Outcomes
    outcome = Column(String)  # qualified, not_interested, callback, meeting_booked, no_answer
    next_action = Column(String)
    next_action_date = Column(DateTime)
    
    # Agent metrics
    agent_version = Column(String)
    confidence_score = Column(Integer)  # AI confidence in qualification
    
    created_at = Column(DateTime, default=datetime.utcnow)

class Campaign(Base):
    __tablename__ = "campaigns"
    
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    description = Column(Text)
    
    # Targeting
    script_template = Column(String)  # Which qualification script to use
    lead_source = Column(String)
    max_calls_per_day = Column(Integer, default=100)
    
    # Status
    status = Column(String, default="draft")  # draft, active, paused, completed
    
    # Stats
    total_leads = Column(Integer, default=0)
    calls_made = Column(Integer, default=0)
    calls_completed = Column(Integer, default=0)
    hot_leads_generated = Column(Integer, default=0)
    meetings_booked = Column(Integer, default=0)
    
    # Timing
    start_date = Column(DateTime)
    end_date = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String)

class QualificationScript(Base):
    __tablename__ = "qualification_scripts"
    
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    industry = Column(String)  # real_estate, saas, financial_services, etc.
    
    # Script content (JSON array of questions)
    questions = Column(JSON)
    
    # AI behavior
    system_prompt = Column(Text)
    voice_tone = Column(String, default="professional")  # professional, friendly, consultative
    
    # Scoring rules
    scoring_criteria = Column(JSON)  # How to calculate lead score from answers
    
    created_at = Column(DateTime, default=datetime.utcnow)
    is_default = Column(Boolean, default=False)

class CRMWebhookLog(Base):
    __tablename__ = "crm_webhook_logs"
    
    id = Column(String, primary_key=True)
    crm_type = Column(String)  # hubspot, pipedrive, salesforce
    event_type = Column(String)  # lead_created, lead_updated, call_logged
    payload = Column(JSON)
    response_status = Column(Integer)
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

# Database initialization
def init_db():
    db_url = os.getenv("DATABASE_URL", "sqlite:///./sales_agent.db")
    engine = create_engine(db_url, echo=False)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)

SessionLocal = None

def get_db():
    global SessionLocal
    if SessionLocal is None:
        SessionLocal = init_db()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
