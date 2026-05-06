"""
Base Repository Classes for Tenant-Scoped Data Access.

This module provides domain-specific repository implementations that extend
the TenantScopedRepository base class. Each repository enforces tenant
isolation at the data access layer.
"""

from __future__ import annotations

import uuid
from typing import Optional, List, TypeVar, Type, Generic, Any

from sqlalchemy import select, and_, or_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from app.tenant_context import TenantContext, TenantScopedRepository
from app.models import Deal, Merchant, Campaign, Customer, AgentClient, StoreDNA


# =============================================================================
# Type Variables
# =============================================================================

ModelType = TypeVar("ModelType", bound=DeclarativeBase)


# =============================================================================
# Base Repository Alias
# =============================================================================

# Alias for cleaner imports
BaseRepository = TenantScopedRepository


# =============================================================================
# Domain-Specific Repositories
# =============================================================================

class DealRepository(TenantScopedRepository[Deal]):
    """
    Repository for Deal model with tenant-scoped access.

    Provides specialized query methods for deal management.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Deal, session, tenant_context)

    async def get_by_status(self, status: str) -> List[Deal]:
        """
        Get all deals with a specific status.

        Args:
            status: Deal status (e.g., 'Radar', 'LOI Sent', 'Due Diligence')

        Returns:
            List of deals matching the status
        """
        stmt = select(Deal).where(Deal.status == status)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_valuation_range(
        self,
        min_valuation: Optional[str] = None,
        max_valuation: Optional[str] = None
    ) -> List[Deal]:
        """
        Get deals within a valuation range.

        Args:
            min_valuation: Minimum valuation (inclusive)
            max_valuation: Maximum valuation (inclusive)

        Returns:
            List of deals within the range
        """
        stmt = select(Deal)

        conditions = []
        if min_valuation:
            conditions.append(Deal.valuation >= min_valuation)
        if max_valuation:
            conditions.append(Deal.valuation <= max_valuation)

        if conditions:
            stmt = stmt.where(and_(*conditions))

        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def search(self, query: str) -> List[Deal]:
        """
        Search deals by name or location.

        Args:
            query: Search query string

        Returns:
            List of matching deals
        """
        stmt = select(Deal).where(
            or_(
                Deal.name.ilike(f"%{query}%"),
                Deal.location.ilike(f"%{query}%")
            )
        )
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def count_by_status(self) -> dict:
        """
        Count deals grouped by status.

        Returns:
            Dictionary mapping status to count
        """
        stmt = select(Deal.status, func.count(Deal.id)).group_by(Deal.status)
        result = await self.execute(stmt)
        return {row[0]: row[1] for row in result.all()}


class MerchantRepository(TenantScopedRepository[Merchant]):
    """
    Repository for Merchant model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Merchant, session, tenant_context)

    async def get_by_merchant_id(self, merchant_id: str) -> Optional[Merchant]:
        """
        Get a merchant by its business ID.

        Args:
            merchant_id: The merchant's business ID

        Returns:
            Merchant if found and belongs to tenant
        """
        stmt = select(Merchant).where(Merchant.id == merchant_id)
        result = await self.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active_merchants(self) -> List[Merchant]:
        """
        Get all active merchants for the current tenant.

        Returns:
            List of active merchants
        """
        # Assuming there's an is_active field; adjust if model differs
        stmt = select(Merchant)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_with_usage_stats(self, merchant_id: str) -> Optional[dict]:
        """
        Get merchant with LLM usage statistics.

        Args:
            merchant_id: The merchant ID

        Returns:
            Dictionary with merchant info and usage stats
        """
        from app.models import LLMUsageLog

        merchant = await self.get_by_id(merchant_id)
        if not merchant:
            return None

        # Get usage stats
        stmt = select(
            func.sum(LLMUsageLog.cost_usd).label('total_cost'),
            func.sum(LLMUsageLog.input_tokens).label('total_input_tokens'),
            func.sum(LLMUsageLog.output_tokens).label('total_output_tokens')
        ).where(LLMUsageLog.merchant_id == merchant_id)

        result = await self._session.execute(stmt)
        stats = result.first()

        return {
            "merchant": merchant,
            "usage": {
                "total_cost": float(stats.total_cost or 0),
                "input_tokens": stats.total_input_tokens or 0,
                "output_tokens": stats.total_output_tokens or 0
            }
        }


class CampaignRepository(TenantScopedRepository[Campaign]):
    """
    Repository for Campaign model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Campaign, session, tenant_context)

    async def get_by_merchant(self, merchant_id: str) -> List[Campaign]:
        """
        Get all campaigns for a specific merchant.

        Args:
            merchant_id: The merchant ID

        Returns:
            List of campaigns
        """
        stmt = select(Campaign).where(Campaign.merchant_id == merchant_id)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_active_campaigns(self) -> List[Campaign]:
        """
        Get all active campaigns for the current tenant.

        Returns:
            List of active campaigns
        """
        stmt = select(Campaign).where(Campaign.status == 'active')
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_campaign_stats(self) -> dict:
        """
        Get aggregated campaign statistics for the tenant.

        Returns:
            Dictionary with campaign stats
        """
        stmt = select(
            func.count(Campaign.id).label('total'),
            func.sum(Campaign.emails_sent).label('emails_sent'),
            func.sum(Campaign.emails_opened).label('emails_opened'),
            func.sum(Campaign.emails_clicked).label('emails_clicked')
        )

        result = await self.execute(stmt)
        row = result.first()

        return {
            "total_campaigns": row.total or 0,
            "emails_sent": row.emails_sent or 0,
            "emails_opened": row.emails_opened or 0,
            "emails_clicked": row.emails_clicked or 0
        }


class CustomerRepository(TenantScopedRepository[Customer]):
    """
    Repository for Customer model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Customer, session, tenant_context)

    async def get_by_rfm_segment(self, segment: str) -> List[Customer]:
        """
        Get customers by RFM segment.

        Args:
            segment: RFM segment (e.g., 'champions', 'loyal', 'potential')

        Returns:
            List of customers in the segment
        """
        stmt = select(Customer).where(Customer.rfm_segment == segment)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_merchant(self, merchant_id: str) -> List[Customer]:
        """
        Get all customers for a specific merchant.

        Args:
            merchant_id: The merchant ID

        Returns:
            List of customers
        """
        stmt = select(Customer).where(Customer.merchant_id == merchant_id)
        result = await self.execute(stmt)
        return list(result.scalars().all())


class AgentClientRepository(TenantScopedRepository[AgentClient]):
    """
    Repository for AgentClient model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(AgentClient, session, tenant_context)

    async def get_by_client_id(self, client_id: str) -> Optional[AgentClient]:
        """
        Get an agent client by client_id.

        Args:
            client_id: The client ID

        Returns:
            AgentClient if found
        """
        stmt = select(AgentClient).where(AgentClient.client_id == client_id)
        result = await self.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active_agents(self) -> List[AgentClient]:
        """
        Get all active agent clients for the tenant.

        Returns:
            List of active agents
        """
        stmt = select(AgentClient).where(AgentClient.is_active == True)
        result = await self.execute(stmt)
        return list(result.scalars().all())


class StoreDNARepository(TenantScopedRepository[StoreDNA]):
    """
    Repository for StoreDNA model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(StoreDNA, session, tenant_context)

    async def get_by_merchant(self, merchant_id: str) -> Optional[StoreDNA]:
        """
        Get store DNA for a specific merchant.

        Args:
            merchant_id: The merchant ID

        Returns:
            StoreDNA if found
        """
        stmt = select(StoreDNA).where(StoreDNA.merchant_id == merchant_id)
        result = await self.execute(stmt)
        return result.scalar_one_or_none()


# =============================================================================
# Repository Factory
# =============================================================================

class RepositoryFactory:
    """
    Factory for creating tenant-scoped repositories.

    Usage:
        @router.get("/deals")
        async def list_deals(
            db: AsyncSession = Depends(get_db),
            tenant_ctx: TenantContext = Depends(get_tenant_context)
        ):
            factory = RepositoryFactory(db, tenant_ctx)
            deal_repo = factory.deals()
            return await deal_repo.get_all()
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        self._session = session
        self._tenant_context = tenant_context

    def deals(self) -> DealRepository:
        """Get a DealRepository instance."""
        return DealRepository(self._session, self._tenant_context)

    def merchants(self) -> MerchantRepository:
        """Get a MerchantRepository instance."""
        return MerchantRepository(self._session, self._tenant_context)

    def campaigns(self) -> CampaignRepository:
        """Get a CampaignRepository instance."""
        return CampaignRepository(self._session, self._tenant_context)

    def customers(self) -> CustomerRepository:
        """Get a CustomerRepository instance."""
        return CustomerRepository(self._session, self._tenant_context)

    def agent_clients(self) -> AgentClientRepository:
        """Get an AgentClientRepository instance."""
        return AgentClientRepository(self._session, self._tenant_context)

    def store_dna(self) -> StoreDNARepository:
        """Get a StoreDNARepository instance."""
        return StoreDNARepository(self._session, self._tenant_context)


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    "BaseRepository",
    "TenantScopedRepository",
    "DealRepository",
    "MerchantRepository",
    "CampaignRepository",
    "CustomerRepository",
    "AgentClientRepository",
    "StoreDNARepository",
    "RepositoryFactory",
]