from datetime import datetime
from typing import Optional, List
from decimal import Decimal
import uuid
from sqlalchemy import String, Numeric, DateTime, Boolean, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB
from pgvector.sqlalchemy import Vector
from database import Base

class Organization(Base):
    __tablename__ = 'organization'
    
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255))
    plan: Mapped[str] = mapped_column(String(50), default="free")
    
    users = relationship("User", back_populates="organization")

class User(Base):
    __tablename__ = 'users'
    
    id: Mapped[str] = mapped_column(String(100), primary_key=True) # UUID or Auth0 ID
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(255))
    organization_id: Mapped[Optional[int]] = mapped_column(ForeignKey("organization.id"))
    role: Mapped[str] = mapped_column(String(50), default="viewer") # admin, rm, viewer
    
    # Billing / Usage
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(String(100))
    stripe_subscription_id: Mapped[Optional[str]] = mapped_column(String(100))
    companies_remaining: Mapped[Optional[int]] = mapped_column(default=5)
    
    organization = relationship("Organization", back_populates="users")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Bank(Base):
    __tablename__ = "banks"
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Company(Base):
    """Represents a bank client (Potential Seller or Buyer)"""
    __tablename__ = "companies"
    client_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    bank_id: Mapped[str] = mapped_column(ForeignKey("banks.id"))
    name: Mapped[Optional[str]] = mapped_column(String(255))
    
    # AI Profile Data (Vector + JSONB)
    embedding: Mapped[Optional[Vector]] = mapped_column(Vector(768)) # nomic-embed-text
    profile_data: Mapped[Optional[dict]] = mapped_column(type_=JSONB) # Simplified for now, should be JSONB in prod
    # Alias for Plan compatibility
    metadata_json = profile_data
    
    role: Mapped[str] = mapped_column(String(20), default="NEUTRAL") # BUYER, SELLER, NEUTRAL
    revenue: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    cash_available: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    
    # Ownership
    uploaded_by: Mapped[Optional[str]] = mapped_column(String(100)) # User ID
    status: Mapped[str] = mapped_column(String(50), default="PROCESSING") # PROCESSING, MATCHED, ERROR
    
    indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class TransactionRaw(Base):
    """Raw transaction data from bank CSV exports"""
    __tablename__ = "transactions_raw"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    bank_id: Mapped[str] = mapped_column(ForeignKey("banks.id"))
    client_id: Mapped[str] = mapped_column(ForeignKey("companies.client_id"))
    date: Mapped[datetime] = mapped_column(DateTime)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    description: Mapped[Optional[str]] = mapped_column(Text)
    balance: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    counterparty: Mapped[Optional[str]] = mapped_column(String(255))
    is_suspicious: Mapped[bool] = mapped_column(Boolean, default=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class DealOpportunity(Base):
    """Matched M&A opportunity with Human-in-the-Loop workflow"""
    __tablename__ = "deal_opportunities"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seller_id: Mapped[str] = mapped_column(ForeignKey("companies.client_id"))
    buyer_id: Mapped[str] = mapped_column(ForeignKey("companies.client_id"))
    
    match_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    synergy_type: Mapped[Optional[str]] = mapped_column(String(50))
    rationale: Mapped[Optional[str]] = mapped_column(Text)
    
    # Workflow Stages: PENDING_REVIEW, APPROVED, REJECTED, CONTACTED, QUALIFIED, CLOSED, DEAD
    stage: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW")
    
    # Review Metadata
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100))
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text)
    rm_notes: Mapped[Optional[str]] = mapped_column(Text)
    
    # Pitch Generation
    pitch_deck_path: Mapped[Optional[str]] = mapped_column(String(512))
    pitch_generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    assigned_rm: Mapped[Optional[str]] = mapped_column(String(100))
    
    # AI Autopilot (Phase 8)
    autopilot_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_auto_action_at: Mapped[Optional[datetime]] = mapped_column(DateTime)

    # Activity Tracking
    last_activity_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)

    # Speed Instrumentation (Phase 6)
    stage_history = relationship("DealStageHistory", back_populates="deal", cascade="all, delete-orphan")

    # AI Recommendations
    recommendations: Mapped[List["AIRecommendation"]] = relationship("AIRecommendation", back_populates="deal")

    def validate_transition(self, new_stage: str) -> bool:
        """
        Enforce strict state machine transitions.
        Returns True if valid, raises ValueError if invalid.
        """
        # Allowed transitions map {current_stage: {allowed_next_stages}}
        transitions = {
            "PENDING_REVIEW": {"APPROVED", "REJECTED"},
            "APPROVED": {"CONTACTED", "DEAD"},
            "CONTACTED": {"QUALIFIED", "DEAD"},
            "QUALIFIED": {"CLOSED", "DEAD"},
            "REJECTED": set(), # Terminal
            "DEAD": {"PENDING_REVIEW"}, # Allow re-activation via manual review
            "CLOSED": set() # Terminal
        }
        
        current = self.stage
        allowed = transitions.get(current, set())
        
        if new_stage not in allowed:
            raise ValueError(f"Invalid transition: Cannot move from {current} to {new_stage}. Allowed: {allowed}")
        
        return True

class RMAction(Base):
    """Immutable log of RM interactions with the system"""
    __tablename__ = "rm_actions"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    rm_id: Mapped[str] = mapped_column(String(100), index=True)
    action_type: Mapped[str] = mapped_column(String(50)) # REVIEW, APPROVE, REJECT, CONTACT, NOTE
    deal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deal_opportunities.id"))
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    metadata_json: Mapped[Optional[dict]] = mapped_column(type_=JSONB) # JSON context

class ExternalBuyer(Base):
    """Track PE firms, strategic buyers, and aggregators outside the bank's core portfolio"""
    __tablename__ = "external_buyers"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    buyer_type: Mapped[str] = mapped_column(String(50)) # PE_FIRM, STRATEGIC, AGGREGATOR
    
    # Investment Criteria
    min_revenue: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    max_revenue: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    target_industries: Mapped[Optional[str]] = mapped_column(Text) # CSV or JSON list
    
    # Semantic Matching focus
    investment_thesis: Mapped[Optional[str]] = mapped_column(Text)
    investment_thesis_embedding: Mapped[Optional[Vector]] = mapped_column(Vector(768))
    
    # Contact metadata
    website: Mapped[Optional[str]] = mapped_column(String(255))
    contact_email: Mapped[Optional[str]] = mapped_column(String(255))
    
    # Enrichment Metadata (Tier 4)
    enrichment_confidence: Mapped[Optional[Decimal]] = mapped_column(Numeric(3, 2))
    implicit_thesis: Mapped[Optional[str]] = mapped_column(Text)
    last_research_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class ThoughtLog(Base):
    """Persistent log for agent reasoning and decision transparency"""
    __tablename__ = "thought_logs"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    deal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deal_opportunities.id"), index=True)
    agent_id: Mapped[str] = mapped_column(String(100), index=True) # Unified field
    session_id: Mapped[str] = mapped_column(String(100), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    
    thought: Mapped[str] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(String(50)) # PLANNING, EXECUTION, CONFLICT_RESOLUTION, ERROR_RECOVERY
    confidence: Mapped[Optional[Decimal]] = mapped_column(Numeric(3, 2))
    
    metadata_json: Mapped[Optional[dict]] = mapped_column(type_=JSONB)
    context = metadata_json # Alias for AuditExporter compatibility
    subsystem: Mapped[Optional[str]] = mapped_column(String(100))
    is_sealed: Mapped[bool] = mapped_column(Boolean, default=False)

class AIPreference(Base):
    """Persistent storage for agent learning from RM feedback"""
    __tablename__ = "ai_preferences"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    rm_id: Mapped[str] = mapped_column(String(100), index=True)

    # What was learned
    preference_type: Mapped[str] = mapped_column(String(50), index=True) # match_scoring, exit_detection
    preference_key: Mapped[str] = mapped_column(String(100)) # cross_industry_penalty, cash_threshold
    preference_value: Mapped[dict] = mapped_column(type_=JSONB) # Score adjustments

    # Learning provenance
    learned_from_deal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deal_opportunities.id"))
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text)

    times_applied: Mapped[int] = mapped_column(default=0)
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("0.70"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AIRecommendation(Base):
    """AI-generated recommendations pending human final approval"""
    __tablename__ = "ai_recommendations"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal_opportunities.id"), index=True)

    # The recommendation
    recommended_action: Mapped[str] = mapped_column(String(50)) # APPROVE, REJECT, REQUEST_CLARIFICATION, etc.
    reasoning: Mapped[str] = mapped_column(Text) # Detailed explanation
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2)) # AI confidence 0-1
    analysis_data: Mapped[Optional[dict]] = mapped_column(type_=JSONB) # Full analysis

    # Status
    status: Mapped[str] = mapped_column(String(50), default="PENDING_REVIEW") # PENDING_REVIEW, APPROVED, REJECTED, IMPLEMENTED

    # Human review
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100))
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    human_decision: Mapped[Optional[str]] = mapped_column(String(50)) # What human actually decided
    human_notes: Mapped[Optional[str]] = mapped_column(Text)

    # Tracking
    created_by_agent: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    implemented_at: Mapped[Optional[datetime]] = mapped_column(DateTime)

    # Relationship
    deal: Mapped["DealOpportunity"] = relationship("DealOpportunity", back_populates="recommendations")


class AuditLog(Base):
    """System-wide security and access audit log"""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(100), index=True)
    action: Mapped[str] = mapped_column(String(100)) # e.g. LOGIN_SUCCESS, VIEW_DEAL, DELETE_USER
    resource_id: Mapped[Optional[str]] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(50)) # SUCCESS, FAILURE, DENIED
    ip_address: Mapped[Optional[str]] = mapped_column(String(50))
    metadata_json: Mapped[Optional[dict]] = mapped_column(type_=JSONB)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProcessedWebhookEvent(Base):
    """Track processed Stripe webhook events for idempotency"""
    __tablename__ = "processed_webhook_events"
    
    event_id: Mapped[str] = mapped_column(String(255), primary_key=True)  # Stripe event ID
    event_type: Mapped[str] = mapped_column(String(100), index=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(50), default="processed")  # processed, failed
    error_message: Mapped[Optional[str]] = mapped_column(Text)


class AuditExport(Base):
    """Track generated audit reports for compliance"""
    __tablename__ = "audit_exports"
    
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal_opportunities.id"), index=True)
    export_type: Mapped[str] = mapped_column(String(50)) # pdf, csv, json
    file_path: Mapped[Optional[str]] = mapped_column(String(512))
    file_hash: Mapped[Optional[str]] = mapped_column(String(64))
    file_size_bytes: Mapped[Optional[int]] = mapped_column()
    exported_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    exported_by: Mapped[str] = mapped_column(String(100)) # user_id or 'system'


class AuditRetentionPolicy(Base):
    """Manage data retention settings for compliance"""
    __tablename__ = "audit_retention_policy"
    
    data_type: Mapped[str] = mapped_column(String(100), primary_key=True)
    retention_years: Mapped[int] = mapped_column(default=7)
    auto_archive: Mapped[bool] = mapped_column(Boolean, default=True)
    compliance_standard: Mapped[str] = mapped_column(String(100)) # SEC 17a-4, GDPR, etc
    last_reviewed: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    next_review: Mapped[datetime] = mapped_column(DateTime)
class DealStageHistory(Base):
    """Tracks duration and audit trail of deal stage transitions"""
    __tablename__ = "deal_stage_history"
    
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal_opportunities.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(30), index=True)
    
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    exited_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    duration_seconds: Mapped[Optional[int]] = mapped_column()
    
    rm_id: Mapped[Optional[str]] = mapped_column(String(100))
    metadata_json: Mapped[Optional[dict]] = mapped_column(type_=JSONB)
    blocking_events: Mapped[Optional[list]] = mapped_column(type_=JSONB, default=[])
    
    # Outcome Tracking (Phase 7)
    outcome_category: Mapped[Optional[str]] = mapped_column(String(30))
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text)
    rejection_category: Mapped[Optional[str]] = mapped_column(String(50))
    recovery_action_taken: Mapped[Optional[str]] = mapped_column(String(50))
    recovery_success: Mapped[Optional[bool]] = mapped_column(Boolean)
    
    deal = relationship("DealOpportunity", back_populates="stage_history")
