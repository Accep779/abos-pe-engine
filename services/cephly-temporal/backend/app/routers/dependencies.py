"""
Router Dependencies
====================

Shared FastAPI dependencies for router authentication and authorization.
Provides tenant-scoped database access and authentication utilities.
"""

from typing import AsyncIterator

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth_middleware import get_current_tenant
from app.database import get_db, async_session_maker
from app.models import Merchant
from app.tenant_context import (
    TenantContext,
    get_tenant_context,
    get_tenant_scoped_session,
    TenantScopedSession,
)


async def require_merchant(
    merchant_id: str = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db)
) -> Merchant:
    """
    Dependency that validates JWT and returns the full Merchant object.

    Use when you need access to the full merchant record, not just the ID.

    Returns:
        Merchant: The authenticated merchant's database record.

    Raises:
        HTTPException(401): If JWT is invalid.
        HTTPException(404): If merchant not found in database.
    """
    result = await db.execute(
        select(Merchant).where(Merchant.id == merchant_id)
    )
    merchant = result.scalar_one_or_none()

    if not merchant:
        raise HTTPException(status_code=404, detail="Merchant not found")

    if not merchant.is_active:
        raise HTTPException(status_code=403, detail="Merchant account is inactive")

    return merchant


async def get_session() -> AsyncIterator[AsyncSession]:
    """
    Async database session dependency.

    Alias for get_db for compatibility.
    """
    async with async_session_maker() as session:
        yield session


async def get_tenant_db(
    tenant_ctx: TenantContext = Depends(get_tenant_context),
    db: AsyncSession = Depends(get_db)
) -> TenantScopedSession:
    """
    Get a tenant-scoped database session.

    This dependency provides a session that automatically filters
    all queries by the current tenant. Use this for automatic
    tenant isolation at the repository layer.

    Returns:
        TenantScopedSession: A session that automatically applies tenant filters.

    Example:
        @router.get("/deals")
        async def list_deals(
            session: TenantScopedSession = Depends(get_tenant_db)
        ):
            # Queries automatically filter by tenant_id
            result = await session.execute(select(Deal))
            return result.scalars().all()
    """
    return TenantScopedSession(db, tenant_ctx.tenant_id)


async def require_tenant(
    tenant_ctx: TenantContext = Depends(get_tenant_context)
) -> TenantContext:
    """
    Dependency that requires valid tenant authentication.

    This is an alias for get_tenant_context for explicit requirement
    documentation in route handlers.

    Returns:
        TenantContext: The authenticated tenant context.

    Raises:
        HTTPException(401): If authentication fails.
    """
    return tenant_ctx


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    "require_merchant",
    "get_session",
    "get_tenant_db",
    "require_tenant",
    "TenantContext",
    "TenantScopedSession",
]
