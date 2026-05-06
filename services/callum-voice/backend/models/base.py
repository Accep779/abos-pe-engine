#!/usr/bin/env python3
"""
Base model with tenant ID for multi-tenancy
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, event, ForeignKey
from sqlalchemy.orm import declared_attr
from database import Base, get_tenant_context


class TenantMixin:
    """Mixin to add tenant_id to all models."""

    @declared_attr
    def organization_id(cls):
        return Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)

    @declared_attr
    def created_at(cls):
        return Column(DateTime, default=datetime.utcnow)

    @declared_attr
    def updated_at(cls):
        return Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @declared_attr
    def deleted_at(cls):
        return Column(DateTime, nullable=True)


class BaseModel(Base, TenantMixin):
    """Base model for all tenant-scoped entities."""
    __abstract__ = True

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))

    def to_dict(self):
        """Convert model to dictionary."""
        return {
            column.name: getattr(self, column.name)
            for column in self.__table__.columns
        }

    def soft_delete(self):
        """Soft delete the record."""
        self.deleted_at = datetime.utcnow()
