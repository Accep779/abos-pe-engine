"""
JWT Authentication Middleware.

Provides secure tenant isolation by validating signed JWTs
that encode the merchant_id.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Header, HTTPException, Depends, Request
from jose import JWTError, jwt


# JWT Configuration
ALGORITHM = "HS256"
GATEWAY_ALGORITHM = "RS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days


def _get_secret_key() -> str:
    """Lazy-load the secret key to support testing."""
    from app.config import get_settings
    return get_settings().SECRET_KEY


def _get_gateway_public_key() -> Optional[str]:
    """Lazy-load the gateway public key."""
    from app.config import get_settings
    key = get_settings().OPENCLAW_PUBLIC_KEY
    if key:
        return key.replace("\\n", "\n")
    return None


def _get_gateway_private_key() -> Optional[str]:
    """Lazy-load the gateway private key for signing agent tokens."""
    from app.config import get_settings
    key = get_settings().OPENCLAW_PRIVATE_KEY
    if key:
        return key.replace("\\n", "\n")
    return None


def create_access_token(merchant_id: str, expires_delta: Optional[timedelta] = None) -> str:
    """
    Create a signed JWT for a merchant (HS256).
    """
    to_encode = {"sub": merchant_id}
    
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode["exp"] = expire
    
    encoded_jwt = jwt.encode(to_encode, _get_secret_key(), algorithm=ALGORITHM)
    return encoded_jwt


def create_agent_token(agent_ctx: dict, expires_delta: Optional[timedelta] = None) -> str:
    """
    Create a signed JWT specifically for an Agent (RS256 Standard).
    Includes scopes and client_id in the payload.
    """
    to_encode = {
        "sub": agent_ctx["client_id"],
        "type": "agent",
        "agent_type": agent_ctx["agent_type"],
        "merchant_id": agent_ctx["merchant_id"],
        "scopes": agent_ctx.get("scopes", [])
    }
    
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode["exp"] = expire
    
    private_key = _get_gateway_private_key()
    if not private_key:
        import logging
        logging.getLogger("app.auth").warning("⚠️ OPENCLAW_PRIVATE_KEY missing. Falling back to HS256 for agent token.")
        return jwt.encode(to_encode, _get_secret_key(), algorithm=ALGORITHM)
    
    return jwt.encode(to_encode, private_key, algorithm=GATEWAY_ALGORITHM)


async def get_current_tenant(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization")
) -> str:
    """
    FastAPI dependency that extracts and validates the merchant_id from a JWT.
    Supports both 'Authorization: Bearer' header and 'auth_token' cookie.
    """
    credentials_exception = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    if not token:
        token = request.cookies.get("auth_token")
        
    if not token:
        raise credentials_exception
    
    try:
        payload = jwt.decode(token, _get_secret_key(), algorithms=[ALGORITHM])
        merchant_id: str = payload.get("sub")
        if merchant_id is None:
            raise credentials_exception
        return merchant_id
    except JWTError:
        raise credentials_exception


async def get_current_agent(
    authorization: Optional[str] = Header(None, alias="Authorization")
) -> dict:
    """
    Dependency to authenticate an Agent via JWT.
    Standardizes on RS256 with fallback to HS256 for legacy compatibility.
    """
    credentials_exception = HTTPException(
        status_code=401,
        detail="Invalid agent credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not authorization or not authorization.startswith("Bearer "):
        raise credentials_exception

    token = authorization[7:]

    try:
        # 1. Primary: Try RS256 (Gateway/Agent Standard)
        public_key = _get_gateway_public_key()
        if public_key:
            try:
                payload = jwt.decode(token, public_key, algorithms=[GATEWAY_ALGORITHM])
                if payload.get("type") == "agent":
                    return {
                        "client_id": payload.get("sub"),
                        "agent_type": payload.get("agent_type"),
                        "merchant_id": payload.get("merchant_id"),
                        "scopes": payload.get("scopes", [])
                    }
            except JWTError:
                pass 
        
        # 2. Fallback: HS256 (Legacy)
        payload = jwt.decode(token, _get_secret_key(), algorithms=[ALGORITHM])
        if payload.get("type") != "agent":
             raise credentials_exception
             
        return {
            "client_id": payload.get("sub"),
            "agent_type": payload.get("agent_type"),
            "merchant_id": payload.get("merchant_id"),
            "scopes": payload.get("scopes", [])
        }
        
    except JWTError:
        raise credentials_exception


async def get_master_gateway(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization")
) -> dict:
    """
    Authenticate the Master Gateway (OpenClaw) using RS256.
    """
    credentials_exception = HTTPException(
        status_code=401,
        detail="Invalid Gateway credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not authorization or not authorization.startswith("Bearer "):
        # Check for local auth bypass (Stub Mode / E2E Testing)
        if getattr(request.state, "is_local_bypass", False):
            return {"sub": "local_test_bypass", "scopes": ["*"], "task_id": "e2e_verification"}
        raise credentials_exception

    token = authorization[7:]
    public_key = _get_gateway_public_key()

    if not public_key:
        import logging
        logging.getLogger("app.auth").error("❌ OPENCLAW_PUBLIC_KEY not configured. Gateway auth will fail.")
        raise credentials_exception

    try:
        payload = jwt.decode(
            token, 
            public_key, 
            algorithms=[GATEWAY_ALGORITHM],
            issuer="master_orchestrator"
        )
        
        return {
            "sub": payload.get("sub"),
            "scopes": payload.get("allowed_scopes", []),
            "task_id": payload.get("task_id")
        }
    except JWTError as e:
        import logging
        logging.getLogger("app.auth").warning(f"❌ Gateway JWT Validation Failed: {e}")
        raise credentials_exception
