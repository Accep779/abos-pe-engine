"""
Repository Layer for aBOS PE Engine.

Provides tenant-scoped repository base classes and domain-specific repositories.

Usage:
    from app.repositories import TenantScopedRepository, DealRepository

    async def get_deals(
        tenant_ctx: TenantContext = Depends(get_tenant_context),
        db: AsyncSession = Depends(get_db)
    ):
        repo = DealRepository(db, tenant_ctx)
        return await repo.get_all()
"""

from app.repositories.base import (
    TenantScopedRepository,
    BaseRepository,
    DealRepository,
    MerchantRepository,
    CampaignRepository,
    CustomerRepository,
)

__all__ = [
    "TenantScopedRepository",
    "BaseRepository",
    "DealRepository",
    "MerchantRepository",
    "CampaignRepository",
    "CustomerRepository",
]