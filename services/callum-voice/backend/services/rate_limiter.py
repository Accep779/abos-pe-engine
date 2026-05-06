#!/usr/bin/env python3
"""
Rate Limiting Service

Prevents spam and carrier blocking by limiting calls per phone number.
Uses Redis for distributed rate limiting across multiple workers.
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

import redis.asyncio as redis
from fastapi import HTTPException

logger = logging.getLogger(__name__)


class RateLimiter:
    """Rate limiter for phone number calling to prevent spam."""

    # Default rate limits (can be configured per organization)
    DEFAULT_LIMITS = {
        "per_minute": 2,      # Max 2 calls per minute per number
        "per_hour": 5,        # Max 5 calls per hour per number
        "per_day": 10,        # Max 10 calls per day per number
        "min_interval": 30,   # Minimum 30 seconds between calls to same number
    }

    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.limits = self.DEFAULT_LIMITS

    def _get_key(self, phone_number: str, window: str, organization_id: str = None) -> str:
        """Generate Redis key for rate limiting."""
        prefix = "ratelimit"
        org = organization_id or "global"
        # Normalize phone number (remove non-digits)
        normalized = ''.join(c for c in phone_number if c.isdigit())
        return f"{prefix}:{org}:{normalized}:{window}"

    def _get_last_call_key(self, phone_number: str, organization_id: str = None) -> str:
        """Get key for tracking last call time."""
        org = organization_id or "global"
        normalized = ''.join(c for c in phone_number if c.isdigit())
        return f"ratelimit:{org}:{normalized}:last_call"

    async def check_rate_limit(
        self,
        phone_number: str,
        organization_id: str = None,
        limits: Optional[Dict[str, int]] = None
    ) -> Dict[str, Any]:
        """
        Check if a call is allowed based on rate limits.

        Returns:
            {
                "allowed": bool,
                "reason": str (if not allowed),
                "limits": {
                    "per_minute": {"current": int, "limit": int, "remaining": int},
                    "per_hour": {"current": int, "limit": int, "remaining": int},
                    "per_day": {"current": int, "limit": int, "remaining": int},
                },
                "time_until_next_call": int (seconds, if rate limited)
            }
        """
        limits = limits or self.limits
        normalized = ''.join(c for c in phone_number if c.isdigit())

        now = datetime.utcnow()

        # Check minimum interval between calls
        last_call_key = self._get_last_call_key(normalized, organization_id)
        last_call_str = await self.redis.get(last_call_key)

        if last_call_str:
            last_call = datetime.fromisoformat(last_call_str.decode())
            seconds_since_last_call = (now - last_call).total_seconds()
            min_interval = limits.get("min_interval", 30)

            if seconds_since_last_call < min_interval:
                wait_time = int(min_interval - seconds_since_last_call)
                return {
                    "allowed": False,
                    "reason": f"Rate limited: Must wait {wait_time} seconds between calls",
                    "limits": {},
                    "time_until_next_call": wait_time,
                }

        # Get current counts for each window
        minute_key = self._get_key(normalized, "minute", organization_id)
        hour_key = self._get_key(normalized, "hour", organization_id)
        day_key = self._get_key(normalized, "day", organization_id)

        pipe = self.redis.pipeline()
        pipe.get(minute_key)
        pipe.get(hour_key)
        pipe.get(day_key)
        results = await pipe.execute()

        minute_count = int(results[0]) if results[0] else 0
        hour_count = int(results[1]) if results[1] else 0
        day_count = int(results[2]) if results[2] else 0

        minute_limit = limits.get("per_minute", self.DEFAULT_LIMITS["per_minute"])
        hour_limit = limits.get("per_hour", self.DEFAULT_LIMITS["per_hour"])
        day_limit = limits.get("per_day", self.DEFAULT_LIMITS["per_day"])

        # Check limits
        if minute_count >= minute_limit:
            ttl = await self.redis.ttl(minute_key)
            return {
                "allowed": False,
                "reason": f"Rate limited: Exceeded {minute_limit} calls per minute",
                "limits": {
                    "per_minute": {"current": minute_count, "limit": minute_limit, "remaining": 0},
                    "per_hour": {"current": hour_count, "limit": hour_limit, "remaining": max(0, hour_limit - hour_count)},
                    "per_day": {"current": day_count, "limit": day_limit, "remaining": max(0, day_limit - day_count)},
                },
                "time_until_next_call": max(0, ttl),
            }

        if hour_count >= hour_limit:
            ttl = await self.redis.ttl(hour_key)
            return {
                "allowed": False,
                "reason": f"Rate limited: Exceeded {hour_limit} calls per hour",
                "limits": {
                    "per_minute": {"current": minute_count, "limit": minute_limit, "remaining": 0},
                    "per_hour": {"current": hour_count, "limit": hour_limit, "remaining": 0},
                    "per_day": {"current": day_count, "limit": day_limit, "remaining": max(0, day_limit - day_count)},
                },
                "time_until_next_call": max(0, ttl),
            }

        if day_count >= day_limit:
            ttl = await self.redis.ttl(day_key)
            return {
                "allowed": False,
                "reason": f"Rate limited: Exceeded {day_limit} calls per day",
                "limits": {
                    "per_minute": {"current": minute_count, "limit": minute_limit, "remaining": 0},
                    "per_hour": {"current": hour_count, "limit": hour_limit, "remaining": 0},
                    "per_day": {"current": day_count, "limit": day_limit, "remaining": 0},
                },
                "time_until_next_call": max(0, ttl),
            }

        # All checks passed
        return {
            "allowed": True,
            "reason": None,
            "limits": {
                "per_minute": {"current": minute_count, "limit": minute_limit, "remaining": minute_limit - minute_count},
                "per_hour": {"current": hour_count, "limit": hour_limit, "remaining": hour_limit - hour_count},
                "per_day": {"current": day_count, "limit": day_limit, "remaining": day_limit - day_count},
            },
            "time_until_next_call": 0,
        }

    async def record_call(
        self,
        phone_number: str,
        organization_id: str = None,
        limits: Optional[Dict[str, int]] = None
    ) -> None:
        """
        Record a call attempt for rate limiting purposes.

        Should be called when a call is successfully initiated.
        """
        limits = limits or self.limits
        normalized = ''.join(c for c in phone_number if c.isdigit())
        now = datetime.utcnow()

        minute_key = self._get_key(normalized, "minute", organization_id)
        hour_key = self._get_key(normalized, "hour", organization_id)
        day_key = self._get_key(normalized, "day", organization_id)
        last_call_key = self._get_last_call_key(normalized, organization_id)

        pipe = self.redis.pipeline()

        # Increment counters
        pipe.incr(minute_key)
        pipe.incr(hour_key)
        pipe.incr(day_key)

        # Set expiry on counters
        pipe.expire(minute_key, 60)  # 1 minute window
        pipe.expire(hour_key, 3600)  # 1 hour window
        pipe.expire(day_key, 86400)  # 24 hour window

        # Record last call time
        pipe.setex(last_call_key, 3600, now.isoformat())

        await pipe.execute()

        logger.debug(
            f"Recorded call for rate limiting",
            extra={
                "phone_number": normalized,
                "organization_id": organization_id,
                "timestamp": now.isoformat(),
            }
        )

    async def get_rate_limit_status(
        self,
        phone_number: str,
        organization_id: str = None
    ) -> Dict[str, Any]:
        """Get current rate limit status for a phone number."""
        normalized = ''.join(c for c in phone_number if c.isdigit())

        minute_key = self._get_key(normalized, "minute", organization_id)
        hour_key = self._get_key(normalized, "hour", organization_id)
        day_key = self._get_key(normalized, "day", organization_id)

        pipe = self.redis.pipeline()
        pipe.get(minute_key)
        pipe.ttl(minute_key)
        pipe.get(hour_key)
        pipe.ttl(hour_key)
        pipe.get(day_key)
        pipe.ttl(day_key)
        results = await pipe.execute()

        return {
            "phone_number": normalized,
            "per_minute": {
                "current": int(results[0]) if results[0] else 0,
                "limit": self.limits["per_minute"],
                "ttl_seconds": results[1] if results[1] > 0 else 0,
            },
            "per_hour": {
                "current": int(results[2]) if results[2] else 0,
                "limit": self.limits["per_hour"],
                "ttl_seconds": results[3] if results[3] > 0 else 0,
            },
            "per_day": {
                "current": int(results[4]) if results[4] else 0,
                "limit": self.limits["per_day"],
                "ttl_seconds": results[5] if results[5] > 0 else 0,
            },
        }

    async def reset_limits(
        self,
        phone_number: str,
        organization_id: str = None
    ) -> None:
        """Reset rate limits for a phone number (admin use)."""
        normalized = ''.join(c for c in phone_number if c.isdigit())

        minute_key = self._get_key(normalized, "minute", organization_id)
        hour_key = self._get_key(normalized, "hour", organization_id)
        day_key = self._get_key(normalized, "day", organization_id)
        last_call_key = self._get_last_call_key(normalized, organization_id)

        pipe = self.redis.pipeline()
        pipe.delete(minute_key)
        pipe.delete(hour_key)
        pipe.delete(day_key)
        pipe.delete(last_call_key)
        await pipe.execute()

        logger.info(
            f"Rate limits reset",
            extra={
                "phone_number": normalized,
                "organization_id": organization_id,
            }
        )


class RateLimitExceeded(HTTPException):
    """Exception raised when rate limit is exceeded."""

    def __init__(self, detail: str, retry_after: int = 60):
        super().__init__(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(retry_after)}
        )
