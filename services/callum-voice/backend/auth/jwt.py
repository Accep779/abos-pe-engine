#!/usr/bin/env python3
"""
JWT Authentication with organization/tenant claims
"""
import os
import uuid
from datetime import datetime, timedelta
from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

# JWT Configuration
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "your-super-secret-key-change-in-production")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))

security = HTTPBearer(auto_error=False)


class TokenData(BaseModel):
    """Token payload structure."""
    user_id: str
    email: Optional[str] = None
    organization_id: Optional[str] = None
    roles: list[str] = []
    exp: datetime
    token_type: str = "access"


def create_access_token(
    user_id: str,
    email: str,
    organization_id: str,
    roles: list[str],
    expires_delta: Optional[timedelta] = None
) -> str:
    """Create JWT access token with tenant claims."""
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode = {
        "sub": user_id,
        "email": email,
        "org_id": organization_id,
        "roles": roles,
        "exp": expire,
        "iat": datetime.utcnow(),
        "type": "access",
        "jti": str(uuid.uuid4()),  # JWT ID for token revocation
    }

    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def create_refresh_token(user_id: str) -> str:
    """Create JWT refresh token."""
    expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    to_encode = {
        "sub": user_id,
        "exp": expire,
        "iat": datetime.utcnow(),
        "type": "refresh",
        "jti": str(uuid.uuid4()),
    }

    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def verify_token(token: str, token_type: str = "access") -> Optional[TokenData]:
    """Verify and decode JWT token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])

        # Check token type
        if payload.get("type") != token_type:
            return None

        user_id: str = payload.get("sub")
        email: str = payload.get("email")
        organization_id: str = payload.get("org_id")
        roles: list = payload.get("roles", [])
        exp: int = payload.get("exp")

        if user_id is None:
            return None

        return TokenData(
            user_id=user_id,
            email=email,
            organization_id=organization_id,
            roles=roles,
            exp=datetime.fromtimestamp(exp)
        )
    except JWTError:
        return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> TokenData:
    """Dependency to get current authenticated user from JWT."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_data = verify_token(credentials.credentials)
    if token_data is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return token_data


def require_role(required_role: str):
    """Decorator to require specific role."""
    async def role_checker(current_user: TokenData = Depends(get_current_user)):
        if required_role not in current_user.roles and "owner" not in current_user.roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{required_role}' required",
            )
        return current_user
    return role_checker


class TokenBlacklist:
    """Simple in-memory token blacklist (use Redis in production)."""
    _blacklist: set = set()

    @classmethod
    def add(cls, token_id: str):
        cls._blacklist.add(token_id)

    @classmethod
    def is_blacklisted(cls, token_id: str) -> bool:
        return token_id in cls._blacklist

    @classmethod
    def remove(cls, token_id: str):
        cls._blacklist.discard(token_id)


def get_token_id(token: str) -> Optional[str]:
    """Extract JTI from token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload.get("jti")
    except JWTError:
        return None
