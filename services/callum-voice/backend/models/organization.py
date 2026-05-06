#!/usr/bin/env python3
"""
Organization and User models for multi-tenancy
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Boolean, ForeignKey, Text, Integer
from sqlalchemy.orm import relationship
from passlib.context import CryptContext

from models.base import Base

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")


class Organization(Base):
    """Organization/tenant model."""
    __tablename__ = "organizations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    description = Column(Text)

    # Settings
    timezone = Column(String(50), default="UTC")
    locale = Column(String(10), default="en")
    currency = Column(String(3), default="USD")

    # Status
    is_active = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    plan = Column(String(20), default="free")  # free, starter, pro, enterprise

    # Quotas
    max_users = Column(Integer, default=5)
    max_calls_per_month = Column(Integer, default=1000)
    max_leads = Column(Integer, default=5000)

    # Branding
    logo_url = Column(String(500))
    primary_color = Column(String(7), default="#3B82F6")

    # CRM Integration settings - HubSpot
    hubspot_api_key = Column(String(500))  # Legacy API key (deprecated by HubSpot)
    hubspot_access_token = Column(String(1000))  # OAuth access token
    hubspot_refresh_token = Column(String(500))  # OAuth refresh token
    hubspot_token_expires_at = Column(DateTime, nullable=True)  # Token expiration
    hubspot_portal_id = Column(String(50))  # HubSpot account ID
    hubspot_sync_enabled = Column(Boolean, default=False)
    hubspot_sync_mode = Column(String(20), default="realtime")  # realtime, batch, manual
    hubspot_create_deals = Column(Boolean, default=True)
    hubspot_deal_pipeline = Column(String(100), default="default")
    hubspot_deal_stage = Column(String(100), default="appointmentscheduled")
    hubspot_field_mappings = Column(Text)  # JSON field mappings
    hubspot_last_sync_at = Column(DateTime, nullable=True)
    hubspot_sync_errors = Column(Text)  # JSON array of recent errors
    hubspot_webhook_secret = Column(String(500))  # For verifying HubSpot webhooks

    # Pipedrive settings
    pipedrive_api_key = Column(String(500))
    pipedrive_sync_enabled = Column(Boolean, default=False)

    # Salesforce settings
    salesforce_refresh_token = Column(String(500))
    salesforce_instance_url = Column(String(500))
    salesforce_sync_enabled = Column(Boolean, default=False)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    deleted_at = Column(DateTime, nullable=True)

    # Relationships
    users = relationship("User", back_populates="organization", lazy="dynamic")
    leads = relationship("Lead", back_populates="organization", lazy="dynamic")
    calls = relationship("Call", back_populates="organization", lazy="dynamic")
    skills = relationship("Skill", back_populates="organization", lazy="dynamic")

    def to_dict(self, include_secrets=False):
        data = {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "timezone": self.timezone,
            "locale": self.locale,
            "currency": self.currency,
            "is_active": self.is_active,
            "is_verified": self.is_verified,
            "plan": self.plan,
            "max_users": self.max_users,
            "max_calls_per_month": self.max_calls_per_month,
            "max_leads": self.max_leads,
            "logo_url": self.logo_url,
            "primary_color": self.primary_color,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        # CRM integration status (without exposing secrets)
        data["integrations"] = {
            "hubspot": {
                "connected": bool(self.hubspot_access_token or self.hubspot_api_key),
                "enabled": self.hubspot_sync_enabled,
                "sync_mode": self.hubspot_sync_mode,
                "portal_id": self.hubspot_portal_id,
                "last_sync": self.hubspot_last_sync_at.isoformat() if self.hubspot_last_sync_at else None,
            },
            "pipedrive": {
                "connected": bool(self.pipedrive_api_key),
                "enabled": self.pipedrive_sync_enabled,
            },
            "salesforce": {
                "connected": bool(self.salesforce_refresh_token),
                "enabled": self.salesforce_sync_enabled,
            }
        }

        if include_secrets:
            data["hubspot_api_key"] = bool(self.hubspot_api_key)
            data["hubspot_access_token"] = bool(self.hubspot_access_token)
            data["hubspot_refresh_token"] = bool(self.hubspot_refresh_token)
            data["pipedrive_api_key"] = bool(self.pipedrive_api_key)
            data["salesforce_refresh_token"] = bool(self.salesforce_refresh_token)
        return data


class User(Base):
    """User model with organization membership."""
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)

    # Profile
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    phone = Column(String(20))
    avatar_url = Column(String(500))

    # Roles and permissions
    role = Column(String(20), default="member")  # owner, admin, member, viewer
    permissions = Column(String(500), default="")  # Comma-separated permissions

    # Status
    is_active = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    is_2fa_enabled = Column(Boolean, default=False)
    is_superuser = Column(Boolean, default=False)  # Admin access
    totp_secret = Column(String(32))

    # Security
    failed_login_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime, nullable=True)
    last_login_at = Column(DateTime)
    last_login_ip = Column(String(45))  # IPv6 compatible
    password_changed_at = Column(DateTime, default=datetime.utcnow)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    deleted_at = Column(DateTime, nullable=True)

    # Relationships
    organization = relationship("Organization", back_populates="users")

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @staticmethod
    def hash_password(password: str) -> str:
        return pwd_context.hash(password)

    def verify_password(self, password: str) -> bool:
        return pwd_context.verify(password, self.hashed_password)

    def has_permission(self, permission: str) -> bool:
        if self.role == "owner":
            return True
        return permission in (self.permissions or "").split(",")

    def is_locked(self) -> bool:
        if self.locked_until and self.locked_until > datetime.utcnow():
            return True
        return False

    def to_dict(self, include_email=True):
        data = {
            "id": self.id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.full_name,
            "phone": self.phone,
            "avatar_url": self.avatar_url,
            "role": self.role,
            "is_active": self.is_active,
            "is_verified": self.is_verified,
            "is_2fa_enabled": self.is_2fa_enabled,
            "is_superuser": self.is_superuser,
            "organization_id": self.organization_id,
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if include_email:
            data["email"] = self.email
        return data


class OrganizationInvite(Base):
    """Organization invitation model."""
    __tablename__ = "organization_invites"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    email = Column(String(255), nullable=False)
    role = Column(String(20), default="member")
    invited_by = Column(String(36), ForeignKey("users.id"), nullable=False)

    # Token for accepting invite
    token = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)

    # Status
    is_accepted = Column(Boolean, default=False)
    accepted_at = Column(DateTime)
    accepted_by = Column(String(36), ForeignKey("users.id"))

    created_at = Column(DateTime, default=datetime.utcnow)

    def is_expired(self) -> bool:
        return datetime.utcnow() > self.expires_at
