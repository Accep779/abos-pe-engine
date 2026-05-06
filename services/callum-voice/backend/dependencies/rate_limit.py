#!/usr/bin/env python3
"""
Rate limiting dependency using Redis
"""
import time
from functools import wraps
from fastapi import Request, HTTPException, Depends
from fastapi.security import HTTPAuthorizationCredentials

from auth.jwt import security, get_token_id
from database import redis_client


async def rate_limit(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    requests_per_minute: int = 100
):
    """
    Rate limiting middleware using Redis.
    Limits requests per minute per organization.
    """
    # Get organization ID from request state (set by get_tenant)
    org_id = getattr(request.state, "organization_id", None)

    if not org_id:
        # If no org ID, rate limit by IP
        client_ip = request.client.host
        key = f"rate_limit:ip:{client_ip}"
    else:
        # Rate limit by organization
        key = f"rate_limit:org:{org_id}"

    current = await redis_client.get(key)
    current_time = int(time.time())
    window_start = current_time // 60 * 60  # Start of current minute

    if current:
        count, window = current.split(":")
        count = int(count)
        window = int(window)

        if window < window_start:
            # New window
            count = 1
            await redis_client.setex(key, 60, f"1:{window_start}")
        elif count >= requests_per_minute:
            # Rate limit exceeded
            ttl = 60 - (current_time - window_start)
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded. Try again in {ttl} seconds."
            )
        else:
            # Increment count
            count += 1
            ttl = await redis_client.ttl(key)
            await redis_client.setex(key, ttl, f"{count}:{window}")
    else:
        # First request in window
        await redis_client.setex(key, 60, f"1:{window_start}")

    return True


async def rate_limit_by_api_key(
    api_key: str,
    requests_per_minute: int = 1000
):
    """Rate limit by API key (for agent/service calls)."""
    key = f"rate_limit:api:{api_key}"
    current_time = int(time.time())
    window_start = current_time // 60 * 60

    current = await redis_client.get(key)

    if current:
        count, window = current.split(":")
        count = int(count)
        window = int(window)

        if window < window_start:
            await redis_client.setex(key, 60, f"1:{window_start}")
        elif count >= requests_per_minute:
            raise HTTPException(
                status_code=429,
                detail="API rate limit exceeded"
            )
        else:
            count += 1
            ttl = await redis_client.ttl(key)
            await redis_client.setex(key, ttl, f"{count}:{window}")
    else:
        await redis_client.setex(key, 60, f"1:{window_start}")

    return True
