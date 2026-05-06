"""
Admin Router - Tenant Provisioning API.

Admin-only endpoints for tenant management. These endpoints require
admin authentication separate from user-facing authentication.

Endpoints:
- POST /admin/tenants - Create a new tenant
- GET /admin/tenants - List tenants
- GET /admin/tenants/{tenant_id} - Get tenant details
- PUT /admin/tenants/{tenant_id} - Update tenant configuration
- DELETE /admin/tenants/{tenant_id} - Deactivate tenant
- POST /admin/tenants/{tenant_id}/regenerate-key - Regenerate API key
"""

import logging
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.tenant import Tenant
from app.services.tenant_service import TenantService
from app.schemas.tenant import (
    CreateTenantRequest,
    UpdateTenantRequest,
    TenantResponse,
    TenantSummaryResponse,
    TenantDetailResponse,
    TenantListResponse,
    APIKeyResponse,
    TenantUsageMetrics,
)

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/admin/tenants", tags=["Admin - Tenant Management"])


# ============================================================================
# Admin Authentication
# ============================================================================

async def verify_admin_key(
    request: Request,
    x_admin_key: str = Header(None, alias="X-Admin-Key")
) -> str:
    """
    Verify admin authentication via API key.

    This is a separate auth mechanism from user-facing auth.
    Admin keys should be stored securely and rotated regularly.

    Args:
        request: FastAPI request object
        x_admin_key: Admin API key from header

    Returns:
        Admin identifier if authenticated

    Raises:
        HTTPException: 401 if authentication fails
    """
    # Check for admin key in settings
    admin_key = getattr(settings, 'ADMIN_API_KEY', None)

    # Support local bypass for testing
    if getattr(request.state, "is_local_bypass", False) and settings.DEBUG:
        logger.warning("Admin auth bypassed in DEBUG mode")
        return "admin_local_bypass"

    if not x_admin_key:
        raise HTTPException(
            status_code=401,
            detail="Admin API key required. Provide X-Admin-Key header."
        )

    if not admin_key:
        # In production, ADMIN_API_KEY must be set
        if not settings.DEBUG:
            logger.error("ADMIN_API_KEY not configured in production")
            raise HTTPException(
                status_code=500,
                detail="Admin authentication not configured"
            )
        # In debug mode, accept any key for development
        logger.warning("ADMIN_API_KEY not configured - accepting key in DEBUG mode")
        return "admin_debug"

    if x_admin_key != admin_key:
        logger.warning(f"Invalid admin key attempt")
        raise HTTPException(
            status_code=401,
            detail="Invalid admin credentials"
        )

    return "admin_authenticated"


async def verify_admin_key_optional(
    request: Request,
    x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")
) -> Optional[str]:
    """
    Optional admin authentication for endpoints that may have different behavior
    for admin vs unauthenticated requests.

    Returns None if no auth provided, otherwise validates and returns admin identifier.
    """
    if not x_admin_key:
        return None
    return await verify_admin_key(request, x_admin_key)


# ============================================================================
# Tenant CRUD Endpoints
# ============================================================================

@router.post(
    "/",
    response_model=TenantResponse,
    status_code=201,
    summary="Create a new tenant",
    description="Create a new tenant with default configuration and generate API key."
)
async def create_tenant(
    request: CreateTenantRequest,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> TenantResponse:
    """
    Create a new tenant.

    - Generates unique API key for authentication
    - Provisions default configuration
    - Returns tenant ID and API key

    **Admin only endpoint.**
    """
    try:
        tenant = await TenantService.create(db, request)
        await db.commit()

        logger.info(f"Created tenant: {tenant.id} ({tenant.name})")

        return TenantResponse(
            id=str(tenant.id),
            name=tenant.name,
            slug=tenant.slug,
            api_key=tenant.api_key,
            plan=tenant.plan,
            max_users=tenant.max_users,
            max_merchants=tenant.max_merchants,
            is_active=tenant.is_active,
            is_verified=tenant.is_verified,
            configuration=tenant.configuration or {},
            created_at=tenant.created_at,
            updated_at=tenant.updated_at,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/",
    response_model=TenantListResponse,
    summary="List all tenants",
    description="List tenants with pagination. Use include_inactive=true to see deactivated tenants."
)
async def list_tenants(
    offset: int = 0,
    limit: int = 50,
    include_inactive: bool = False,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> TenantListResponse:
    """
    List tenants with pagination.

    - Supports offset/limit pagination
    - Optionally include inactive tenants

    **Admin only endpoint.**
    """
    tenants, total = await TenantService.list_tenants(
        db,
        offset=offset,
        limit=limit,
        include_inactive=include_inactive
    )

    return TenantListResponse(
        tenants=[
            TenantSummaryResponse(
                id=str(t.id),
                name=t.name,
                slug=t.slug,
                plan=t.plan,
                is_active=t.is_active,
                is_verified=t.is_verified,
                created_at=t.created_at,
            )
            for t in tenants
        ],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/{tenant_id}",
    response_model=TenantDetailResponse,
    summary="Get tenant details",
    description="Get detailed tenant information including usage metrics."
)
async def get_tenant(
    tenant_id: UUID,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> TenantDetailResponse:
    """
    Get tenant status and configuration.

    - Returns full tenant configuration
    - Includes usage metrics (optional feature)

    **Admin only endpoint.**
    """
    tenant = await TenantService.get_by_id(db, tenant_id)

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    # Get usage metrics
    usage = await TenantService.get_usage_metrics(db, tenant_id)

    return TenantDetailResponse(
        tenant=TenantResponse(
            id=str(tenant.id),
            name=tenant.name,
            slug=tenant.slug,
            api_key=tenant.api_key,
            plan=tenant.plan,
            max_users=tenant.max_users,
            max_merchants=tenant.max_merchants,
            is_active=tenant.is_active,
            is_verified=tenant.is_verified,
            configuration=tenant.configuration or {},
            created_at=tenant.created_at,
            updated_at=tenant.updated_at,
        ),
        usage=usage,
    )


@router.put(
    "/{tenant_id}",
    response_model=TenantResponse,
    summary="Update tenant configuration",
    description="Update tenant settings like autonomy_threshold, LLM provider preference, etc."
)
async def update_tenant(
    tenant_id: UUID,
    request: UpdateTenantRequest,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> TenantResponse:
    """
    Update tenant configuration.

    - Modify settings like autonomy_threshold, LLM provider preference
    - Update plan, user limits, etc.

    **Admin only endpoint.**
    """
    try:
        tenant = await TenantService.update(db, tenant_id, request)

        if not tenant:
            raise HTTPException(status_code=404, detail="Tenant not found")

        await db.commit()

        logger.info(f"Updated tenant: {tenant.id} ({tenant.name})")

        return TenantResponse(
            id=str(tenant.id),
            name=tenant.name,
            slug=tenant.slug,
            api_key=tenant.api_key,
            plan=tenant.plan,
            max_users=tenant.max_users,
            max_merchants=tenant.max_merchants,
            is_active=tenant.is_active,
            is_verified=tenant.is_verified,
            configuration=tenant.configuration or {},
            created_at=tenant.created_at,
            updated_at=tenant.updated_at,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete(
    "/{tenant_id}",
    status_code=200,
    summary="Deactivate tenant",
    description="Soft delete a tenant. Prevents new logins and data creation."
)
async def deactivate_tenant(
    tenant_id: UUID,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> dict:
    """
    Deactivate a tenant (soft delete).

    - Prevents new logins
    - Prevents new data creation
    - Data is retained for compliance

    **Admin only endpoint.**
    """
    tenant = await TenantService.deactivate(db, tenant_id)

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    await db.commit()

    logger.info(f"Deactivated tenant: {tenant.id} ({tenant.name})")

    return {
        "status": "deactivated",
        "tenant_id": str(tenant.id),
        "message": "Tenant has been deactivated. Data retained for compliance."
    }


@router.post(
    "/{tenant_id}/reactivate",
    response_model=TenantResponse,
    summary="Reactivate tenant",
    description="Reactivate a previously deactivated tenant."
)
async def reactivate_tenant(
    tenant_id: UUID,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> TenantResponse:
    """
    Reactivate a deactivated tenant.

    **Admin only endpoint.**
    """
    tenant = await TenantService.reactivate(db, tenant_id)

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    await db.commit()

    logger.info(f"Reactivated tenant: {tenant.id} ({tenant.name})")

    return TenantResponse(
        id=str(tenant.id),
        name=tenant.name,
        slug=tenant.slug,
        api_key=tenant.api_key,
        plan=tenant.plan,
        max_users=tenant.max_users,
        max_merchants=tenant.max_merchants,
        is_active=tenant.is_active,
        is_verified=tenant.is_verified,
        configuration=tenant.configuration or {},
        created_at=tenant.created_at,
        updated_at=tenant.updated_at,
    )


@router.post(
    "/{tenant_id}/regenerate-key",
    response_model=APIKeyResponse,
    summary="Regenerate API key",
    description="Generate a new API key for a tenant. Old key immediately invalidated."
)
async def regenerate_api_key(
    tenant_id: UUID,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> APIKeyResponse:
    """
    Regenerate tenant API key.

    - Generates new API key
    - Old key immediately invalidated
    - Return new key (only shown once)

    **Admin only endpoint.**
    """
    new_key = await TenantService.regenerate_api_key(db, tenant_id)

    if not new_key:
        raise HTTPException(status_code=404, detail="Tenant not found")

    await db.commit()

    logger.info(f"Regenerated API key for tenant: {tenant_id}")

    return APIKeyResponse(
        tenant_id=str(tenant_id),
        api_key=new_key,
        message="API key regenerated successfully. Store securely - it will not be shown again."
    )


@router.post(
    "/{tenant_id}/verify",
    response_model=TenantResponse,
    summary="Verify tenant",
    description="Mark tenant as verified. Required for certain elevated operations."
)
async def verify_tenant(
    tenant_id: UUID,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> TenantResponse:
    """
    Mark tenant as verified.

    **Admin only endpoint.**
    """
    tenant = await TenantService.verify_tenant(db, tenant_id)

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    await db.commit()

    logger.info(f"Verified tenant: {tenant.id} ({tenant.name})")

    return TenantResponse(
        id=str(tenant.id),
        name=tenant.name,
        slug=tenant.slug,
        api_key=tenant.api_key,
        plan=tenant.plan,
        max_users=tenant.max_users,
        max_merchants=tenant.max_merchants,
        is_active=tenant.is_active,
        is_verified=tenant.is_verified,
        configuration=tenant.configuration or {},
        created_at=tenant.created_at,
        updated_at=tenant.updated_at,
    )


@router.get(
    "/{tenant_id}/usage",
    response_model=TenantUsageMetrics,
    summary="Get tenant usage metrics",
    description="Get detailed usage statistics for a tenant."
)
async def get_tenant_usage(
    tenant_id: UUID,
    admin: str = Depends(verify_admin_key),
    db: AsyncSession = Depends(get_db)
) -> TenantUsageMetrics:
    """
    Get usage metrics for a tenant.

    - Total users, merchants, deals
    - LLM usage statistics

    **Admin only endpoint.**
    """
    # Verify tenant exists
    tenant = await TenantService.get_by_id(db, tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    return await TenantService.get_usage_metrics(db, tenant_id)


# ============================================================================
# Health Check
# ============================================================================

@router.get(
    "/health",
    summary="Admin API health check",
    description="Verify admin API is operational."
)
async def admin_health_check() -> dict:
    """
    Health check for admin API.

    No authentication required - just verifies endpoint availability.
    """
    return {
        "status": "healthy",
        "service": "admin-tenant-api",
        "version": "1.0.0"
    }


__all__ = ["router"]