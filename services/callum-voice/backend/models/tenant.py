"""
Tenant Model for Multi-Tenancy Support.

This module defines the Tenant model and tenant-related utilities.
All tenant-scoped models should have a foreign key to the tenants table.
"""

import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, Boolean, Integer, DateTime
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Tenant(Base):
    """
    Represents a tenant in the multi-tenant system.

    Each tenant is an isolated customer/organization with their own data.
    All tenant-scoped data should have a foreign key to this table.

    Attributes:
        id: UUID primary key
        name: Human-readable tenant name (unique)
        slug: URL-friendly identifier (unique)
        api_key: API key for tenant authentication (unique)
        configuration: JSONB for tenant-specific settings
        plan: Subscription plan (free, pro, enterprise)
        max_users: Maximum number of users allowed
        max_leads: Maximum number of leads allowed
        max_calls_per_month: Maximum calls per month allowed
        is_active: Whether the tenant is active
        is_verified: Whether the tenant has been verified
        created_at: Creation timestamp
        updated_at: Last update timestamp
    """
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    api_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    configuration: Mapped[Optional[dict]] = mapped_column(type_=JSONB, nullable=True)
    plan: Mapped[str] = mapped_column(String(50), server_default="free", nullable=False)
    max_users: Mapped[int] = mapped_column(Integer, server_default="5", nullable=False)
    max_leads: Mapped[int] = mapped_column(Integer, server_default="1000", nullable=False)
    max_calls_per_month: Mapped[int] = mapped_column(Integer, server_default="1000", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default="CURRENT_TIMESTAMP",
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default="CURRENT_TIMESTAMP",
        onupdate=datetime.utcnow,
        nullable=False
    )

    # Default tenant ID for migration purposes
    DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

    def __repr__(self) -> str:
        return f"<Tenant(id={self.id}, name={self.name}, slug={self.slug})>"

    def to_dict(self) -> dict:
        """Convert tenant to dictionary representation."""
        return {
            "id": str(self.id),
            "name": self.name,
            "slug": self.slug,
            "plan": self.plan,
            "max_users": self.max_users,
            "max_leads": self.max_leads,
            "max_calls_per_month": self.max_calls_per_month,
            "is_active": self.is_active,
            "is_verified": self.is_verified,
            "configuration": self.configuration or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


def get_default_tenant_id() -> str:
    """Get the default tenant ID as a string for use in migrations."""
    return str(Tenant.DEFAULT_TENANT_ID)


# Export constants and functions
__all__ = ["Tenant", "get_default_tenant_id"]