"""
Tenant Service - Business Logic for Tenant Management.

This service handles all tenant-related operations including:
- Tenant creation and provisioning
- API key generation
- Configuration management
- Usage metrics
"""

import secrets
import hashlib
from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID

from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.tenant import Tenant
from app.models import Deal, Merchant, Customer, LLMUsageLog, AgentClient
from app.schemas.tenant import (
    CreateTenantRequest,
    UpdateTenantRequest,
    TenantConfiguration,
    TenantUsageMetrics,
)


class TenantService:
    """Service class for tenant management operations."""

    @staticmethod
    def generate_api_key() -> str:
        """
        Generate a secure API key for tenant authentication.

        Returns a URL-safe base64 encoded string with 32 bytes of randomness.
        Format: abos_live_<random_string>
        """
        random_bytes = secrets.token_urlsafe(32)
        return f"abos_live_{random_bytes}"

    @staticmethod
    def hash_api_key(api_key: str) -> str:
        """Hash an API key for secure storage."""
        return hashlib.sha256(api_key.encode()).hexdigest()

    @staticmethod
    def get_default_configuration() -> Dict[str, Any]:
        """Return default tenant configuration."""
        return TenantConfiguration().model_dump()

    @staticmethod
    async def create(
        session: AsyncSession,
        request: CreateTenantRequest
    ) -> Tenant:
        """
        Create a new tenant with default configuration.

        Args:
            session: Database session
            request: Tenant creation request

        Returns:
            Created Tenant instance

        Raises:
            ValueError: If tenant name or slug already exists
        """
        # Check for existing tenant with same name or slug
        existing = await session.execute(
            select(Tenant).where(
                (Tenant.name == request.name) | (Tenant.slug == request.slug)
            )
        )
        if existing.scalar_one_or_none():
            raise ValueError(f"Tenant with name '{request.name}' or slug '{request.slug}' already exists")

        # Generate API key
        api_key = TenantService.generate_api_key()

        # Merge configuration with defaults
        configuration = TenantService.get_default_configuration()
        if request.configuration:
            configuration.update(request.configuration.model_dump())

        # Create tenant
        tenant = Tenant(
            name=request.name,
            slug=request.slug,
            api_key=api_key,
            plan=request.plan,
            max_users=request.max_users,
            max_merchants=request.max_merchants,
            configuration=configuration,
            is_active=True,
            is_verified=False,
        )

        session.add(tenant)
        await session.flush()  # Get the ID without committing
        await session.refresh(tenant)

        return tenant

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        tenant_id: UUID
    ) -> Optional[Tenant]:
        """
        Retrieve a tenant by ID.

        Args:
            session: Database session
            tenant_id: Tenant UUID

        Returns:
            Tenant if found, None otherwise
        """
        result = await session.execute(
            select(Tenant).where(Tenant.id == tenant_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_slug(
        session: AsyncSession,
        slug: str
    ) -> Optional[Tenant]:
        """
        Retrieve a tenant by slug.

        Args:
            session: Database session
            slug: URL-friendly identifier

        Returns:
            Tenant if found, None otherwise
        """
        result = await session.execute(
            select(Tenant).where(Tenant.slug == slug)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_api_key(
        session: AsyncSession,
        api_key: str
    ) -> Optional[Tenant]:
        """
        Retrieve a tenant by API key.

        Args:
            session: Database session
            api_key: Tenant API key

        Returns:
            Tenant if found, None otherwise
        """
        result = await session.execute(
            select(Tenant).where(Tenant.api_key == api_key)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_tenants(
        session: AsyncSession,
        offset: int = 0,
        limit: int = 50,
        include_inactive: bool = False
    ) -> tuple[List[Tenant], int]:
        """
        List tenants with pagination.

        Args:
            session: Database session
            offset: Pagination offset
            limit: Maximum number of results
            include_inactive: Whether to include inactive tenants

        Returns:
            Tuple of (tenants list, total count)
        """
        query = select(Tenant)

        if not include_inactive:
            query = query.where(Tenant.is_active == True)

        # Get total count
        count_query = select(func.count()).select_from(Tenant)
        if not include_inactive:
            count_query = count_query.where(Tenant.is_active == True)
        total_result = await session.execute(count_query)
        total = total_result.scalar()

        # Get paginated results
        query = query.order_by(Tenant.created_at.desc()).offset(offset).limit(limit)
        result = await session.execute(query)
        tenants = list(result.scalars().all())

        return tenants, total

    @staticmethod
    async def update(
        session: AsyncSession,
        tenant_id: UUID,
        request: UpdateTenantRequest
    ) -> Optional[Tenant]:
        """
        Update tenant configuration.

        Args:
            session: Database session
            tenant_id: Tenant UUID
            request: Update request

        Returns:
            Updated Tenant if found, None otherwise

        Raises:
            ValueError: If attempting to update to a duplicate name
        """
        tenant = await TenantService.get_by_id(session, tenant_id)
        if not tenant:
            return None

        # Check for duplicate name if name is being changed
        if request.name and request.name != tenant.name:
            existing = await session.execute(
                select(Tenant).where(Tenant.name == request.name)
            )
            if existing.scalar_one_or_none():
                raise ValueError(f"Tenant with name '{request.name}' already exists")

        # Update fields
        update_data = request.model_dump(exclude_unset=True)

        # Handle configuration separately (merge instead of replace)
        if "configuration" in update_data and update_data["configuration"]:
            current_config = tenant.configuration or {}
            new_config = update_data.pop("configuration")
            current_config.update(new_config)
            tenant.configuration = current_config

        # Update other fields
        for field, value in update_data.items():
            if field != "configuration" and value is not None:
                setattr(tenant, field, value)

        tenant.updated_at = datetime.utcnow()

        await session.flush()
        await session.refresh(tenant)

        return tenant

    @staticmethod
    async def deactivate(
        session: AsyncSession,
        tenant_id: UUID
    ) -> Optional[Tenant]:
        """
        Soft delete a tenant (deactivate).

        Args:
            session: Database session
            tenant_id: Tenant UUID

        Returns:
            Deactivated Tenant if found, None otherwise
        """
        tenant = await TenantService.get_by_id(session, tenant_id)
        if not tenant:
            return None

        tenant.is_active = False
        tenant.updated_at = datetime.utcnow()

        await session.flush()
        await session.refresh(tenant)

        return tenant

    @staticmethod
    async def reactivate(
        session: AsyncSession,
        tenant_id: UUID
    ) -> Optional[Tenant]:
        """
        Reactivate a deactivated tenant.

        Args:
            session: Database session
            tenant_id: Tenant UUID

        Returns:
            Reactivated Tenant if found, None otherwise
        """
        tenant = await TenantService.get_by_id(session, tenant_id)
        if not tenant:
            return None

        tenant.is_active = True
        tenant.updated_at = datetime.utcnow()

        await session.flush()
        await session.refresh(tenant)

        return tenant

    @staticmethod
    async def regenerate_api_key(
        session: AsyncSession,
        tenant_id: UUID
    ) -> Optional[str]:
        """
        Regenerate API key for a tenant.

        Args:
            session: Database session
            tenant_id: Tenant UUID

        Returns:
            New API key if tenant found, None otherwise
        """
        tenant = await TenantService.get_by_id(session, tenant_id)
        if not tenant:
            return None

        new_api_key = TenantService.generate_api_key()
        tenant.api_key = new_api_key
        tenant.updated_at = datetime.utcnow()

        await session.flush()
        await session.refresh(tenant)

        return new_api_key

    @staticmethod
    async def get_usage_metrics(
        session: AsyncSession,
        tenant_id: UUID
    ) -> TenantUsageMetrics:
        """
        Get usage metrics for a tenant.

        Args:
            session: Database session
            tenant_id: Tenant UUID

        Returns:
            TenantUsageMetrics with current usage statistics
        """
        # Count users (agent clients)
        users_result = await session.execute(
            select(func.count()).select_from(AgentClient).where(
                AgentClient.tenant_id == tenant_id
            )
        )
        total_users = users_result.scalar() or 0

        # Count merchants
        merchants_result = await session.execute(
            select(func.count()).select_from(Merchant).where(
                Merchant.tenant_id == tenant_id
            )
        )
        total_merchants = merchants_result.scalar() or 0

        # Count deals
        deals_result = await session.execute(
            select(func.count()).select_from(Deal).where(
                Deal.tenant_id == tenant_id
            )
        )
        total_deals = deals_result.scalar() or 0

        # Aggregate LLM usage
        llm_result = await session.execute(
            select(
                func.count().label("calls"),
                func.sum(LLMUsageLog.cost_usd).label("total_cost")
            ).select_from(LLMUsageLog).where(
                LLMUsageLog.tenant_id == tenant_id
            )
        )
        llm_row = llm_result.first()
        total_llm_calls = llm_row.calls if llm_row else 0
        total_llm_spend = float(llm_row.total_cost) if llm_row and llm_row.total_cost else 0.0

        return TenantUsageMetrics(
            total_users=total_users,
            total_merchants=total_merchants,
            total_deals=total_deals,
            total_llm_calls=total_llm_calls,
            total_llm_spend_usd=total_llm_spend,
            storage_used_mb=0.0,  # Placeholder - would need storage calculations
        )

    @staticmethod
    async def verify_tenant(
        session: AsyncSession,
        tenant_id: UUID
    ) -> Optional[Tenant]:
        """
        Mark a tenant as verified.

        Args:
            session: Database session
            tenant_id: Tenant UUID

        Returns:
            Verified Tenant if found, None otherwise
        """
        tenant = await TenantService.get_by_id(session, tenant_id)
        if not tenant:
            return None

        tenant.is_verified = True
        tenant.updated_at = datetime.utcnow()

        await session.flush()
        await session.refresh(tenant)

        return tenant


__all__ = ["TenantService"]