#!/usr/bin/env python3
"""
CRM Integration models
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, Text, ForeignKey, JSON, Boolean
from sqlalchemy.orm import relationship

from models.base import BaseModel


class CRMSyncLog(BaseModel):
    """Log of CRM sync operations."""
    __tablename__ = "crm_sync_logs"

    # Entity being synced
    entity_type = Column(String(50), nullable=False)  # lead, call, user
    entity_id = Column(String(36), nullable=False)
    crm_type = Column(String(20), nullable=False)  # hubspot, pipedrive, salesforce

    # Sync details
    operation = Column(String(20), nullable=False)  # create, update, delete
    crm_entity_id = Column(String(100))  # ID in the CRM
    status = Column(String(20), default="pending")  # pending, success, failed, retrying
    error_message = Column(Text)
    retry_count = Column(Integer, default=0)
    last_retry_at = Column(DateTime)

    # Request/response data
    request_data = Column(JSON)
    response_data = Column(JSON)
    http_status_code = Column(Integer)

    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "crm_type": self.crm_type,
            "operation": self.operation,
            "crm_entity_id": self.crm_entity_id,
            "status": self.status,
            "error_message": self.error_message,
            "retry_count": self.retry_count,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class CRMWebhookLog(BaseModel):
    """Log of incoming CRM webhooks."""
    __tablename__ = "crm_webhook_logs"

    crm_type = Column(String(20), nullable=False)
    event_type = Column(String(100), nullable=False)
    webhook_id = Column(String(100))  # Unique ID from CRM

    # Payload
    payload = Column(JSON, nullable=False)
    signature = Column(String(500))  # Webhook signature for verification

    # Processing
    processed = Column(Boolean, default=False)
    processed_at = Column(DateTime)
    processing_result = Column(JSON)
    error_message = Column(Text)

    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "crm_type": self.crm_type,
            "event_type": self.event_type,
            "webhook_id": self.webhook_id,
            "processed": self.processed,
            "processed_at": self.processed_at.isoformat() if self.processed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class CRMConnection(BaseModel):
    """CRM connection settings per organization."""
    __tablename__ = "crm_connections"

    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    crm_type = Column(String(20), nullable=False)  # hubspot, pipedrive, salesforce

    # Connection settings
    is_active = Column(Boolean, default=False)
    api_key = Column(String(500))
    api_secret = Column(String(500))
    refresh_token = Column(String(500))
    access_token = Column(String(500))
    token_expires_at = Column(DateTime)
    webhook_secret = Column(String(255))

    # Sync settings
    sync_leads = Column(Boolean, default=True)
    sync_calls = Column(Boolean, default=True)
    sync_meetings = Column(Boolean, default=True)
    auto_sync = Column(Boolean, default=True)
    sync_frequency_minutes = Column(Integer, default=15)

    # Field mappings
    field_mappings = Column(JSON, default=dict)  # Map CRM fields to our fields

    # Last sync
    last_sync_at = Column(DateTime)
    last_sync_status = Column(String(20))

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def is_token_expired(self):
        """Check if access token is expired."""
        if not self.token_expires_at:
            return True
        return datetime.utcnow() >= self.token_expires_at
