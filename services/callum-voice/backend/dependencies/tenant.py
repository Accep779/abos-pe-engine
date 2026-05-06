#!/usr/bin/env python3
"""
Tenant extraction dependencies
"""
from fastapi import Request, HTTPException, status, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from auth.jwt import get_current_user, TokenData
from database import get_db
from models.organization import Organization, User


async def get_tenant(
    request: Request,
    current_user: TokenData = Depends(get_current_user)
) -> str:
    """
    Extract tenant (organization) from JWT token.
    Sets the tenant context for the request.
    """
    if not current_user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User not associated with any organization"
        )

    # Store in request state for use in other dependencies
    request.state.organization_id = current_user.organization_id
    request.state.user_id = current_user.user_id
    request.state.user_roles = current_user.roles

    return current_user.organization_id


async def require_tenant(
    tenant_id: str = Depends(get_tenant),
    db: AsyncSession = Depends(get_db)
) -> Organization:
    """
    Verify tenant exists and is active.
    Returns the organization object.
    """
    result = await db.execute(
        select(Organization).where(
            Organization.id == tenant_id,
            Organization.is_active == True,
            Organization.deleted_at.is_(None)
        )
    )
    org = result.scalar_one_or_none()

    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found or inactive"
        )

    return org


async def get_tenant_id(request: Request) -> str:
    """Get tenant ID from request state (after get_tenant has run)."""
    tenant_id = getattr(request.state, "organization_id", None)
    if not tenant_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tenant context not available"
        )
    return tenant_id


async def get_current_user_id(request: Request) -> str:
    """Get current user ID from request state."""
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User context not available"
        )
    return user_id


async def require_admin(
    request: Request,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> TokenData:
    """
    Require superuser or org admin/owner role for access.

    Superusers (is_superuser=True) can access admin panel.
    Org admins can only access their own organization.

    Returns the current user if they have admin privileges.
    Raises 403 Forbidden if not.
    """
    # Check if superuser first (global admin)
    result = await db.execute(
        select(User).where(User.id == current_user.user_id)
    )
    user = result.scalar_one_or_none()

    if user and user.is_superuser:
        # Store in request state
        request.state.organization_id = current_user.organization_id
        request.state.user_id = current_user.user_id
        request.state.user_roles = current_user.roles
        request.state.is_superuser = True
        return current_user

    # Check org-level admin roles
    admin_roles = {"admin", "owner"}
    user_roles = set(current_user.roles or [])

    if not user_roles.intersection(admin_roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )

    # Store in request state
    request.state.organization_id = current_user.organization_id
    request.state.user_id = current_user.user_id
    request.state.user_roles = current_user.roles
    request.state.is_superuser = False

    return current_user

