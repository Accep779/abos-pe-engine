"""
Base Repository Classes for Tenant-Scoped Data Access (callum-voice).

This module provides domain-specific repository implementations that extend
the TenantScopedRepository base class for the callum-voice service.
"""

from __future__ import annotations

import uuid
from typing import Optional, List, TypeVar, Type, Generic, Any

from sqlalchemy import select, and_, or_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from tenant_context import TenantContext, TenantScopedRepository
from models import Lead, Call, Campaign, QualificationScript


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

class LeadRepository(TenantScopedRepository[Lead]):
    """
    Repository for Lead model with tenant-scoped access.

    Provides specialized query methods for lead management in voice campaigns.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Lead, session, tenant_context)

    async def get_by_status(self, status: str) -> List[Lead]:
        """
        Get all leads with a specific status.

        Args:
            status: Lead status (new, contacted, qualified, hot, warm, cold, converted, lost)

        Returns:
            List of leads matching the status
        """
        stmt = select(Lead).where(Lead.status == status)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_hot_leads(self) -> List[Lead]:
        """
        Get all hot leads for the current tenant.

        Returns:
            List of hot leads
        """
        return await self.get_by_status("hot")

    async def search(self, query: str) -> List[Lead]:
        """
        Search leads by name, email, or company.

        Args:
            query: Search query string

        Returns:
            List of matching leads
        """
        stmt = select(Lead).where(
            or_(
                Lead.name.ilike(f"%{query}%"),
                Lead.email.ilike(f"%{query}%"),
                Lead.company.ilike(f"%{query}%")
            )
        )
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_source(self, source: str) -> List[Lead]:
        """
        Get leads by source.

        Args:
            source: Lead source (outbound, inbound, referral, etc.)

        Returns:
            List of leads from that source
        """
        stmt = select(Lead).where(Lead.source == source)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def count_by_status(self) -> dict:
        """
        Count leads grouped by status.

        Returns:
            Dictionary mapping status to count
        """
        stmt = select(
            Lead.status,
            func.count(Lead.id)
        ).group_by(Lead.status)
        result = await self.execute(stmt)
        return {row[0]: row[1] for row in result.all()}

    async def update_status(self, lead_id: str, new_status: str) -> Optional[Lead]:
        """
        Update a lead's status.

        Args:
            lead_id: The lead ID
            new_status: The new status

        Returns:
            Updated lead if found
        """
        return await self.update(lead_id, status=new_status)


class CallRepository(TenantScopedRepository[Call]):
    """
    Repository for Call model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Call, session, tenant_context)

    async def get_by_lead(self, lead_id: str) -> List[Call]:
        """
        Get all calls for a specific lead.

        Args:
            lead_id: The lead ID

        Returns:
            List of calls for the lead
        """
        stmt = select(Call).where(Call.lead_id == lead_id)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_status(self, status: str) -> List[Call]:
        """
        Get all calls with a specific status.

        Args:
            status: Call status (scheduled, ringing, in_progress, completed, failed, no_answer)

        Returns:
            List of calls matching the status
        """
        stmt = select(Call).where(Call.status == status)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_completed_calls(self) -> List[Call]:
        """
        Get all completed calls for the current tenant.

        Returns:
            List of completed calls
        """
        return await self.get_by_status("completed")

    async def get_by_outcome(self, outcome: str) -> List[Call]:
        """
        Get all calls with a specific outcome.

        Args:
            outcome: Call outcome (qualified, not_interested, callback, meeting_booked, no_answer)

        Returns:
            List of calls with that outcome
        """
        stmt = select(Call).where(Call.outcome == outcome)
        result = await self.execute(stmt)
        return list(result.scalars().all())


class CampaignRepository(TenantScopedRepository[Campaign]):
    """
    Repository for Campaign model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(Campaign, session, tenant_context)

    async def get_active_campaigns(self) -> List[Campaign]:
        """
        Get all active campaigns for the current tenant.

        Returns:
            List of active campaigns
        """
        stmt = select(Campaign).where(Campaign.status == "active")
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_by_status(self, status: str) -> List[Campaign]:
        """
        Get all campaigns with a specific status.

        Args:
            status: Campaign status (draft, active, paused, completed)

        Returns:
            List of campaigns matching the status
        """
        stmt = select(Campaign).where(Campaign.status == status)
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
            func.sum(Campaign.total_leads).label('total_leads'),
            func.sum(Campaign.calls_made).label('calls_made'),
            func.sum(Campaign.calls_completed).label('calls_completed'),
            func.sum(Campaign.hot_leads_generated).label('hot_leads')
        )

        result = await self.execute(stmt)
        row = result.first()

        return {
            "total_campaigns": row.total or 0,
            "total_leads": row.total_leads or 0,
            "calls_made": row.calls_made or 0,
            "calls_completed": row.calls_completed or 0,
            "hot_leads_generated": row.hot_leads or 0
        }


class QualificationScriptRepository(TenantScopedRepository[QualificationScript]):
    """
    Repository for QualificationScript model with tenant-scoped access.
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        super().__init__(QualificationScript, session, tenant_context)

    async def get_by_industry(self, industry: str) -> List[QualificationScript]:
        """
        Get all scripts for a specific industry.

        Args:
            industry: Industry type (real_estate, saas, financial_services, etc.)

        Returns:
            List of scripts for that industry
        """
        stmt = select(QualificationScript).where(QualificationScript.industry == industry)
        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def get_default_script(self) -> Optional[QualificationScript]:
        """
        Get the default qualification script for the tenant.

        Returns:
            Default script if found
        """
        stmt = select(QualificationScript).where(
            QualificationScript.is_default == True
        )
        result = await self.execute(stmt)
        return result.scalar_one_or_none()


# =============================================================================
# Repository Factory
# =============================================================================

class RepositoryFactory:
    """
    Factory for creating tenant-scoped repositories.

    Usage:
        @router.get("/leads")
        async def list_leads(
            db: AsyncSession = Depends(get_db),
            tenant_ctx: TenantContext = Depends(get_tenant_context)
        ):
            factory = RepositoryFactory(db, tenant_ctx)
            lead_repo = factory.leads()
            return await lead_repo.get_all()
    """

    def __init__(self, session: AsyncSession, tenant_context: TenantContext):
        self._session = session
        self._tenant_context = tenant_context

    def leads(self) -> LeadRepository:
        """Get a LeadRepository instance."""
        return LeadRepository(self._session, self._tenant_context)

    def calls(self) -> CallRepository:
        """Get a CallRepository instance."""
        return CallRepository(self._session, self._tenant_context)

    def campaigns(self) -> CampaignRepository:
        """Get a CampaignRepository instance."""
        return CampaignRepository(self._session, self._tenant_context)

    def scripts(self) -> QualificationScriptRepository:
        """Get a QualificationScriptRepository instance."""
        return QualificationScriptRepository(self._session, self._tenant_context)


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    "BaseRepository",
    "TenantScopedRepository",
    "LeadRepository",
    "CallRepository",
    "CampaignRepository",
    "QualificationScriptRepository",
    "RepositoryFactory",
]