"""
Repository Layer for vate-scraper Service.

Provides tenant-scoped repository base classes and domain-specific repositories.
"""

from repositories.base import (
    TenantScopedRepository,
    BaseRepository,
    CompanyRepository,
    DealOpportunityRepository,
    BankRepository,
)

__all__ = [
    "TenantScopedRepository",
    "BaseRepository",
    "CompanyRepository",
    "DealOpportunityRepository",
    "BankRepository",
]