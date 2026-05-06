#!/usr/bin/env python3
"""
Authentication API routes
"""
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from auth.jwt import (
    create_access_token,
    create_refresh_token,
    verify_token,
    get_current_user,
    TokenData,
    TokenBlacklist,
    get_token_id
)
from auth.password import validate_password_strength, hash_password, verify_password
from dependencies.db import get_db
from dependencies.tenant import require_tenant
from models.organization import User, Organization, OrganizationInvite

router = APIRouter()
security = HTTPBearer()


# Request/Response Models
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    first_name: str
    last_name: str
    organization_name: Optional[str] = None
    invite_token: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: dict


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class InviteRequest(BaseModel):
    email: EmailStr
    role: str = "member"


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


@router.post("/login", response_model=TokenResponse)
async def login(
    request: LoginRequest,
    db: AsyncSession = Depends(get_db)
):
    """Authenticate user and return tokens."""
    # Find user
    result = await db.execute(
        select(User).where(
            User.email == request.email.lower(),
            User.deleted_at.is_(None)
        )
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )

    # Check if locked
    if user.is_locked():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is locked. Try again later."
        )

    # Verify password
    if not user.verify_password(request.password):
        # Increment failed attempts
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= 5:
            user.locked_until = datetime.utcnow() + timedelta(minutes=30)
        await db.commit()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )

    # Check if active
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive"
        )

    # Reset failed attempts
    user.failed_login_attempts = 0
    user.last_login_at = datetime.utcnow()
    await db.commit()

    # Generate tokens
    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=user.organization_id,
        roles=[user.role]
    )
    refresh_token = create_refresh_token(user.id)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=30 * 60,  # 30 minutes
        user=user.to_dict()
    )


@router.post("/register", response_model=TokenResponse)
async def register(
    request: RegisterRequest,
    db: AsyncSession = Depends(get_db)
):
    """Register a new user and organization."""
    # Validate password
    is_valid, error = validate_password_strength(request.password)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error
        )

    # Check if email exists
    result = await db.execute(
        select(User).where(User.email == request.email.lower())
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    # Sanitize inputs
    import html
    first_name = html.escape(request.first_name)
    last_name = html.escape(request.last_name)
    organization_name = html.escape(request.organization_name) if request.organization_name else None

    # Handle invitation
    invite = None
    if request.invite_token:
        result = await db.execute(
            select(OrganizationInvite).where(
                OrganizationInvite.token == request.invite_token,
                OrganizationInvite.is_accepted == False,
                OrganizationInvite.expires_at > datetime.utcnow()
            )
        )
        invite = result.scalar_one_or_none()

        if not invite:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired invitation"
            )

        org_id = invite.organization_id
        role = invite.role
    
    else:
        if not organization_name:
             raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization name required for new registrations"
            )

        # Create slug from name
        import re
        slug = re.sub(r'[^\w\s-]', '', organization_name).strip().lower()
        slug = re.sub(r'[-\s]+', '-', slug)
        
        # Check slug uniqueness
        base_slug = slug
        counter = 1
        while True:
            result = await db.execute(
                select(Organization).where(Organization.slug == slug)
            )
            if not result.scalar_one_or_none():
                break
            slug = f"{base_slug}-{counter}"
            counter += 1

        org = Organization(
            name=organization_name,
            slug=slug,
            plan="free"
        )
        db.add(org)
        await db.flush()
        org_id = org.id
        role = "owner"
        # ...

    # Create user
    user = User(
        organization_id=org_id,
        email=request.email.lower(),
        hashed_password=User.hash_password(request.password),
        first_name=first_name,
        last_name=last_name,
        role=role,
        is_verified=True,  # For now, auto-verify
    )
    db.add(user)

    # Mark invite as accepted
    if invite:
        invite.is_accepted = True
        invite.accepted_at = datetime.utcnow()
        invite.accepted_by = user.id

    await db.commit()

    # Generate tokens
    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=user.organization_id,
        roles=[user.role]
    )
    refresh_token = create_refresh_token(user.id)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=30 * 60,
        user=user.to_dict()
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    request: RefreshRequest,
    db: AsyncSession = Depends(get_db)
):
    """Refresh access token using refresh token."""
    token_data = verify_token(request.refresh_token, token_type="refresh")
    if not token_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token"
        )

    # Check if token is blacklisted
    token_id = get_token_id(request.refresh_token)
    if token_id and TokenBlacklist.is_blacklisted(token_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked"
        )

    # Get user
    result = await db.execute(
        select(User).where(
            User.id == token_data.user_id,
            User.is_active == True,
            User.deleted_at.is_(None)
        )
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )

    # Generate new tokens
    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=user.organization_id,
        roles=[user.role]
    )
    new_refresh_token = create_refresh_token(user.id)

    # Blacklist old refresh token
    if token_id:
        TokenBlacklist.add(token_id)

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=30 * 60,
        user=user.to_dict()
    )


@router.post("/logout")
async def logout(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    """Logout user and revoke tokens."""
    token_id = get_token_id(credentials.credentials)
    if token_id:
        TokenBlacklist.add(token_id)

    return {"status": "success", "message": "Logged out successfully"}


@router.get("/me")
async def get_current_user_info(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get current user information."""
    result = await db.execute(
        select(User).where(User.id == current_user.user_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    return {
        "user": user.to_dict(),
        "organization_id": current_user.organization_id,
        "roles": current_user.roles
    }


@router.post("/change-password")
async def change_password(
    request: ChangePasswordRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Change user password."""
    # Validate new password
    is_valid, error = validate_password_strength(request.new_password)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error
        )

    # Get user
    result = await db.execute(
        select(User).where(User.id == current_user.user_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    # Verify current password
    if not user.verify_password(request.current_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect"
        )

    # Update password
    user.hashed_password = User.hash_password(request.new_password)
    user.password_changed_at = datetime.utcnow()
    await db.commit()

    return {"status": "success", "message": "Password changed successfully"}


@router.post("/invites")
async def create_invite(
    request: InviteRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Create invitation for new team member."""
    # Only owners and admins can invite
    if current_user.roles[0] not in ["owner", "admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only owners and admins can invite users"
        )

    # Validate role
    if request.role not in ["admin", "member", "viewer"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid role"
        )

    # Check if email already exists
    from sqlalchemy import func
    result = await db.execute(
        select(User).where(func.lower(User.email) == request.email.lower())
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this email already exists"
        )

    # Generate token
    import secrets
    token = secrets.token_urlsafe(48)

    invite = OrganizationInvite(
        organization_id=current_user.organization_id,
        email=request.email.lower(),
        role=request.role,
        invited_by=current_user.user_id,
        token=token,
        expires_at=datetime.utcnow() + timedelta(days=7)
    )
    db.add(invite)
    await db.commit()

    # TODO: Send email with invite link
    # For now, just return the token
    return {
        "status": "success",
        "invite_token": token,
        "expires_at": invite.expires_at.isoformat()
    }
