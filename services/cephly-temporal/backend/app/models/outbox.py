"""
Outbox Model for Transactional Outbox Pattern.
Phase 6: Distributed Transaction Guarantees

The outbox pattern ensures reliable delivery of events to downstream services.
Events are written to the outbox table in the same transaction as the state
change, guaranteeing at-least-once delivery.

Usage:
    async with session.begin():
        # Update deal status
        deal.status = "Approved"
        session.add(deal)

        # Write event to outbox (same transaction)
        outbox_event = OutboxEvent(
            aggregate_type="deal",
            aggregate_id=deal.id,
            event_type="deal.approved",
            payload={"status": "Approved", "approved_by": user_id}
        )
        session.add(outbox_event)

    # Background worker delivers event to downstream services
"""

import uuid
from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum

from sqlalchemy import String, DateTime, JSON, Text, Index
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class OutboxStatus(str, Enum):
    """Status of an outbox event."""
    PENDING = "pending"          # Waiting to be delivered
    PROCESSING = "processing"    # Currently being delivered
    DELIVERED = "delivered"      # Successfully delivered
    FAILED = "failed"           # Delivery failed (will retry)
    DEAD_LETTER = "dead_letter"  # Failed beyond retry limit


class OutboxEvent(Base):
    """
    Outbox event for reliable event delivery.

    This table stores events that need to be delivered to downstream services.
    Events are written in the same transaction as state changes, ensuring
    at-least-once delivery guarantees.

    The outbox worker reads pending events and delivers them to subscribers.
    Events are deleted after confirmed delivery (or moved to dead letter queue).
    """
    __tablename__ = "outbox_events"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    # Aggregate information (what entity changed)
    aggregate_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Type of aggregate (e.g., 'deal', 'payment', 'tenant')"
    )
    aggregate_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="ID of the aggregate that changed"
    )

    # Event information (what happened)
    event_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Event type (e.g., 'deal.approved', 'payment.processed')"
    )

    # Event payload (the data)
    payload: Mapped[Dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        comment="JSON payload containing event data"
    )

    # Metadata
    tenant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="Tenant ID for multi-tenant events"
    )
    correlation_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Correlation ID for tracing (e.g., workflow_id)"
    )
    causation_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="ID of the event that caused this event"
    )

    # Delivery tracking
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=OutboxStatus.PENDING,
        index=True,
        comment="Current delivery status"
    )
    retry_count: Mapped[int] = mapped_column(
        default=0,
        comment="Number of delivery attempts"
    )
    max_retries: Mapped[int] = mapped_column(
        default=5,
        comment="Maximum delivery attempts before dead letter"
    )
    last_error: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Last error message from delivery attempt"
    )
    last_attempt_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        nullable=True,
        comment="Timestamp of last delivery attempt"
    )
    delivered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        nullable=True,
        comment="Timestamp of successful delivery"
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True,
        comment="When the event was created"
    )

    # Destination information
    destination: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Target service or endpoint (e.g., 'webhooks', 'notifications')"
    )

    __table_args__ = (
        Index(
            'ix_outbox_events_pending',
            status,
            created_at,
            postgresql_where=(status == OutboxStatus.PENDING)
        ),
        Index(
            'ix_outbox_events_aggregate',
            aggregate_type,
            aggregate_id
        ),
    )

    def __repr__(self) -> str:
        return f"<OutboxEvent(id={self.id}, type={self.event_type}, status={self.status})>"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "id": str(self.id),
            "aggregate_type": self.aggregate_type,
            "aggregate_id": self.aggregate_id,
            "event_type": self.event_type,
            "payload": self.payload,
            "tenant_id": str(self.tenant_id) if self.tenant_id else None,
            "correlation_id": self.correlation_id,
            "causation_id": self.causation_id,
            "status": self.status,
            "retry_count": self.retry_count,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "delivered_at": self.delivered_at.isoformat() if self.delivered_at else None,
        }


class DeadLetterEvent(Base):
    """
    Dead letter queue for events that failed delivery.

    Events that exceed max_retries are moved here for manual investigation.
    """
    __tablename__ = "outbox_dead_letters"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    # Original event data
    original_event_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
        index=True
    )
    aggregate_type: Mapped[str] = mapped_column(String(50), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(100), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)

    # Failure information
    tenant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=True
    )
    correlation_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    retry_count: Mapped[int] = mapped_column(default=0)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow
    )
    moved_to_dead_letter_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    # Resolution tracking
    resolved: Mapped[bool] = mapped_column(default=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<DeadLetterEvent(id={self.id}, type={self.event_type})>"