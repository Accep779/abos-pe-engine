"""
Base Models for aBOS PE Engine.

These are the core business models for the autonomous PE M&A engine.
All models include tenant_id for multi-tenancy support.

Models:
- Deal: M&A acquisition targets
- Customer: Customers of acquired businesses
- Merchant: Acquired business sub-accounts
- LLMUsageLog: LLM call tracking for billing
- AgentClient: M2M identity for autonomous agents
- StoreDNA: Strategic identity of acquired businesses
- Campaign: Growth campaigns run by Matchmaker
- TouchLog: Customer interaction logs
- AgentThought: Persistent reasoning log for agents
"""

import uuid
from datetime import datetime
from typing import Optional, List
from decimal import Decimal

from sqlalchemy import String, DateTime, Numeric, Boolean, ForeignKey, Text, JSON
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.tenant import Tenant


# ============================================================================
# DEAL MODEL (Autonomous PE Pipeline)
# ============================================================================

class Deal(Base):
    """
    Represents an active M&A target scraped by Vate.
    Status transitions: Radar → LOI Sent → Due Diligence → Acquired

    Multi-Tenancy: Each deal belongs to a specific tenant.
    """
    __tablename__ = "deals"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="Radar")
    valuation: Mapped[Optional[str]] = mapped_column(String(50))
    seller_motivation: Mapped[Optional[str]] = mapped_column(String(50), default="Medium")

    # Phase 9: Seller contact fields for Callum outbound calls
    seller_phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Phase 5: Audit Results
    financial_audit: Mapped[Optional[dict]] = mapped_column(type_=JSON)
    legal_audit: Mapped[Optional[dict]] = mapped_column(type_=JSON)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class Customer(Base):
    """Represents a customer of an acquired business (Merchant).

    Multi-Tenancy: Each customer belongs to a specific tenant.
    """
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    merchant_id: Mapped[str] = mapped_column(String(100), index=True)
    email: Mapped[Optional[str]] = mapped_column(String(255))
    rfm_segment: Mapped[str] = mapped_column(String(50), default="potential")  # champions, loyal, etc.
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class Merchant(Base):
    """Represents an acquired business sub-account.

    Multi-Tenancy: Each merchant belongs to a specific tenant.
    """
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    store_name: Mapped[str] = mapped_column(String(255))
    max_auto_discount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.25"))
    governor_aggressive_mode: Mapped[bool] = mapped_column(Boolean, default=False)

    # LLM Budgeting
    monthly_llm_budget: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("50.00"))
    current_llm_spend: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"))

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class LLMUsageLog(Base):
    """Tracks every LLM call for billing and performance audit.

    Multi-Tenancy: Each log belongs to a specific tenant.
    """
    __tablename__ = "llm_usage_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    merchant_id: Mapped[Optional[str]] = mapped_column(String(100), index=True)
    task_type: Mapped[str] = mapped_column(String(50))
    provider: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 5), default=Decimal("0.00"))
    latency: Mapped[float] = mapped_column(default=0.0)
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    metadata_json: Mapped[Optional[dict]] = mapped_column(type_=JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class AgentClient(Base):
    """M2M Identity for autonomous agents.

    Multi-Tenancy: Each agent client belongs to a specific tenant.
    """
    __tablename__ = "agent_clients"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    merchant_id: Mapped[str] = mapped_column(String(100), index=True)
    client_id: Mapped[str] = mapped_column(String(100), unique=True)
    client_secret_hash: Mapped[str] = mapped_column(String(255))
    agent_type: Mapped[str] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    allowed_scopes: Mapped[Optional[list]] = mapped_column(type_=JSON, default=[])
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class StoreDNA(Base):
    """Strategic identity of an acquired business.

    Multi-Tenancy: Each store DNA belongs to a specific tenant.
    """
    __tablename__ = "store_dna"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    merchant_id: Mapped[str] = mapped_column(String(100), index=True)
    brand_tone: Mapped[str] = mapped_column(String(50), default="professional")
    industry_type: Mapped[str] = mapped_column(String(50), default="general_retail")
    brand_values: Mapped[Optional[list]] = mapped_column(type_=JSON, default=[])

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class Campaign(Base):
    """Represents a growth campaign run by the Matchmaker.

    Multi-Tenancy: Each campaign belongs to a specific tenant.
    """
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    merchant_id: Mapped[str] = mapped_column(String(100), index=True)
    type: Mapped[str] = mapped_column(String(50), default="email")
    product_ids: Mapped[Optional[list]] = mapped_column(type_=JSON, default=[])
    status: Mapped[str] = mapped_column(String(50), default="active")

    emails_sent: Mapped[int] = mapped_column(default=0)
    emails_opened: Mapped[int] = mapped_column(default=0)
    emails_clicked: Mapped[int] = mapped_column(default=0)
    content_snapshot: Mapped[Optional[dict]] = mapped_column(type_=JSON)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class TouchLog(Base):
    """Logs of interactions with customers.

    Multi-Tenancy: Each touch log belongs to a specific tenant.
    """
    __tablename__ = "touch_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    merchant_id: Mapped[str] = mapped_column(String(100), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")


class AgentThought(Base):
    """Persistent reasoning log for the Matchmaker.

    Multi-Tenancy: Each thought belongs to a specific tenant.

    Partitioning: This table is partitioned by created_at (monthly partitions).
    The primary key includes created_at for partition key support.

    Phase 5: Thought Storage and Retention
    """
    __tablename__ = "agent_thoughts"

    # Composite primary key for partitioning support
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        primary_key=True,  # Part of composite PK for partitioning
        default=datetime.utcnow
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    merchant_id: Mapped[Optional[str]] = mapped_column(String(100), index=True, nullable=True)
    agent_type: Mapped[str] = mapped_column(String(50), nullable=False)
    thought_type: Mapped[str] = mapped_column(String(50), nullable=False)
    summary: Mapped[str] = mapped_column(String(512), nullable=False)
    detailed_reasoning: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    confidence_score: Mapped[float] = mapped_column(default=1.0)

    # Generated column for confidence tier queries
    # Note: This is set by the database via GENERATED ALWAYS AS

    # Relationship to tenant
    tenant: Mapped["Tenant"] = relationship("Tenant")

    def __repr__(self) -> str:
        return f"<AgentThought(id={self.id}, agent_type={self.agent_type}, created_at={self.created_at})>"


# ============================================================================
# End of Models
# ============================================================================