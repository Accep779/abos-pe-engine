"""
Models Package for aBOS PE Engine.

This package contains all SQLAlchemy models for the application.
"""

# Import Tenant first (it's referenced by other models)
from app.models.tenant import Tenant, get_default_tenant_id

# Import outbox models (Phase 6: Distributed Transactions)
from app.models.outbox import OutboxEvent, OutboxStatus, DeadLetterEvent

# Import all other models from base_models.py
# Note: These models have foreign keys to Tenant
from app.models.base_models import (
    Deal,
    Customer,
    Merchant,
    LLMUsageLog,
    AgentClient,
    StoreDNA,
    Campaign,
    TouchLog,
    AgentThought,
)

__all__ = [
    # Tenant
    "Tenant",
    "get_default_tenant_id",
    # Outbox (Phase 6)
    "OutboxEvent",
    "OutboxStatus",
    "DeadLetterEvent",
    # Base models
    "Deal",
    "Customer",
    "Merchant",
    "LLMUsageLog",
    "AgentClient",
    "StoreDNA",
    "Campaign",
    "TouchLog",
    "AgentThought",
]