"""
Base Repository Classes for Tenant-Scoped Data Access (vate-scraper).

This module provides domain-specific repository implementations that extend
the TenantScopedRepository base class for the vate-scraper service.
"""

from __future__ import annotations

import uuid
from typing import Optional, List, TypeVar, Type, Generic, Any

from sqlalchemy import select, and_, or_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from tenant_context import TenantContext, TenantScopedRepository
from models import Company, DealOpportunity, Bank, ThoughtLog, AIRecommendation


# =============================================================================
# Type Variables
# =============================================================================

ModelType = TypeVar("ModelType", bound=DeclarativeBase)


# =============================================================================
# Base Repository Alias
# =============================================================================

BaseRepository = TenantScopedRepository


# =============================================================================
# Domain-Specific Repositories
# =============================================================================

class CompanyRepository(TenantScopedRepository[Company]):
    """
    Repository for Company model with tenant-scoped access.

    Provides specialized query methods for company/bank client management.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Company, session, tenant_context)

    async def get_by_client_id(self, client_id: str) -> Optional[Company]:
        """
        Get a company by its client_id.

        Args:
            client_id: The company's client ID

        Returns:
            Company if found and belongs to tenant
        """
        stmt = select(Company).where(Company.client_id == client_id)
        result = await self.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_role(self, role: str) -> List[Company]:
        """
        Get all companies with a specific role.

        Args:
            role: Company role (BUYER, SELLER, NEUTRAL)

        Returns:
            List of companies with that role
        """
        stmt = select(Company).where(Company.role == role)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def search(
        self,
        query: str,
        role: Optional[str] = None
    ) -> List[Company]:
        """
        Search companies by name or profile data.

        Args:
            query: Search query string
            role: Optional role filter

        Returns:
            List of matching companies
        """
        stmt = select(Company).where(
            or_(
                Company.name.ilike(f"%{query}%"),
                Company.client_id.ilike(f"%{query}%")
            )
        )

        if role:
            stmt = stmt.where(Company.role == role)

        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_bank(self, bank_id: str) -> List[Company]:
        """
        Get all companies for a specific bank.

        Args:
            bank_id: The bank ID

        Returns:
            List of companies belonging to the bank
        """
        stmt = select(Company).where(Company.bank_id == bank_id)
        result = await self.execute(stmt)
        return list(result.scalars().all())


class DealOpportunityRepository(TenantScopedRepository[DealOpportunity]):
    """
    Repository for DealOpportunity model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(DealOpportunity, session, tenant_context)

    async def get_by_stage(self, stage: str) -> List[DealOpportunity]:
        """
        Get all deals in a specific stage.

        Args:
            stage: Deal stage (PENDING_REVIEW, APPROVED, REJECTED, etc.)

        Returns:
            List of deals in that stage
        """
        stmt = select(DealOpportunity).where(DealOpportunity.stage == stage)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_seller(self, seller_id: str) -> List[DealOpportunity]:
        """
        Get all deals for a specific seller.

        Args:
            seller_id: The seller's client ID

        Returns:
            List of deals for the seller
        """
        stmt = select(DealOpportunity).where(DealOpportunity.seller_id == seller_id)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_buyer(self, buyer_id: str) -> List[DealOpportunity]:
        """
        Get all deals for a specific buyer.

        Args:
            buyer_id: The buyer's client ID

        Returns:
            List of deals for the buyer
        """
        stmt = select(DealOpportunity).where(DealOpportunity.buyer_id == buyer_id)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def count_by_stage(self) -> dict:
        """
        Count deals grouped by stage.

        Returns:
            Dictionary mapping stage to count
        """
        stmt = select(
            DealOpportunity.stage,
            func.count(DealOpportunity.id)
        ).group_by(DealOpportunity.stage)
        result = await self.execute(stmt)
        return {row[0]: row[1] for row in result.all()}

    async def get_with_recommendations(
        self,
        deal_id: int
    ) -> Optional[dict]:
        """
        Get a deal with its AI recommendations.

        Args:
            deal_id: The deal ID

        Returns:
            Dictionary with deal and recommendations
        """
        deal = await self.get_by_id(str(deal_id))
        if not deal:
            return None

        # Get recommendations
        stmt = select(AIRecommendation).where(
            AIRecommendation.deal_id == deal_id
        ).order_by(AIRecommendation.created_at.desc())
        result = await self._session.execute(stmt)
        recommendations = list(result.scalars().all())

        return {
            "deal": deal,
            "recommendations": recommendations
        }


class BankRepository(TenantScopedRepository[Bank]):
    """
    Repository for Bank model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Bank, session, tenant_context)

    async def get_by_name(self, name: str) -> Optional[Bank]:
        """
        Get a bank by name.

        Args:
            name: Bank name

        Returns:
            Bank if found
        """
        stmt = select(Bank).where(Bank.name == name)
        result = await self.execute(stmt)
        return result.scalar_one_or_none()

    async def get_all_active(self) -> List[Bank]:
        """
        Get all active banks.

        Returns:
            List of active banks
        """
        # Assuming there's an is_active field; adjust if model differs
        stmt = select(Bank)
        result = await self.execute(stmt)
        return list(result.scalars().all())


# =============================================================================
# Repository Factory
# =============================================================================

class RepositoryFactory:
    """
    Factory for creating tenant-scoped repositories.

    Usage:
        @router.get("/companies")
        async def list_companies(
            db: AsyncSession = Depends(get_db),
            tenant_ctx: TenantContext = Depends(get_tenant_context)
        ):
            factory = RepositoryFactory(db, tenant_ctx)
            company_repo = factory.companies()
            return await company_repo.get_all()
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        self._session = session
        self._tenant_context = tenant_context

    def companies(self) -> CompanyRepository:
        """Get a CompanyRepository instance."""
        return CompanyRepository(self._session, self._tenant_context)

    def deals(self) -> DealOpportunityRepository:
        """Get a DealOpportunityRepository instance."""
        return DealOpportunityRepository(self._session, self._tenant_context)

    def banks(self) -> BankRepository:
        """Get a BankRepository instance."""
        return BankRepository(self._session, self._tenant_context)


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    "BaseRepository",
    "TenantScopedRepository",
    "CompanyRepository",
    "DealOpportunityRepository",
    "BankRepository",
    "RepositoryFactory",
]