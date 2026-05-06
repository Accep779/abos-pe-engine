"""
Repository Layer for callum-voice Service.

Provides tenant-scoped repository base classes and domain-specific repositories.
"""

from repositories.base import (
    TenantScopedRepository,
    BaseRepository,
    LeadRepository,
    CallRepository,
    CampaignRepository,
)

__all__ = [
    "TenantScopedRepository",
    "BaseRepository",
    "LeadRepository",
    "CallRepository",
    "CampaignRepository",
]