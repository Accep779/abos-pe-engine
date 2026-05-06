"""
Idempotency Utilities for Temporal Activities.
Phase 6: Distributed Transaction Guarantees

Provides idempotency key generation and tracking for cross-service calls.
Ensures that duplicate activity executions (due to retries) don't cause
duplicate side effects.

Key format: {workflow_id}::{activity_name}::{attempt_number}
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, Callable, Awaitable

from temporalio import activity

logger = logging.getLogger(__name__)


@dataclass
class IdempotencyKey:
    """
    Idempotency key for cross-service calls.

    Format: {workflow_id}::{activity_name}::{attempt_number}

    The receiving service must:
    1. Store the idempotency key with the response
    2. Return the same response for duplicate requests
    3. Expire keys after a reasonable TTL (24 hours recommended)
    """
    workflow_id: str
    activity_name: str
    attempt_number: int
    tenant_id: Optional[str] = None

    def __str__(self) -> str:
        """Generate the full idempotency key string."""
        base_key = f"{self.workflow_id}::{self.activity_name}::{self.attempt_number}"
        if self.tenant_id:
            return f"{self.tenant_id}::{base_key}"
        return base_key

    def to_header(self) -> Dict[str, str]:
        """Convert to HTTP header format."""
        return {
            "X-Idempotency-Key": str(self),
            "X-Workflow-Id": self.workflow_id,
            "X-Activity-Name": self.activity_name,
            "X-Attempt-Number": str(self.attempt_number),
        }

    @classmethod
    def from_activity(cls, workflow_id: str, tenant_id: Optional[str] = None) -> "IdempotencyKey":
        """
        Create an idempotency key from the current activity context.

        Usage:
            key = IdempotencyKey.from_activity(workflow_id, tenant_id)
            headers = key.to_header()
            response = await client.post(url, headers=headers, json=payload)
        """
        info = activity.info()
        return cls(
            workflow_id=workflow_id,
            activity_name=info.activity_type,
            attempt_number=info.attempt,
            tenant_id=tenant_id,
        )


class IdempotencyTracker:
    """
    Tracks idempotency keys and their results for activities.

    Uses Redis for distributed tracking across workers.
    Provides at-least-once delivery guarantees for HTTP calls.
    """

    # TTL for cached results (24 hours)
    TTL_SECONDS = 24 * 60 * 60

    def __init__(self, redis_client=None):
        """
        Initialize the idempotency tracker.

        Args:
            redis_client: Optional Redis client for distributed tracking.
                         If None, uses the default from app.redis.
        """
        self._redis = redis_client
        self._local_cache: Dict[str, Dict[str, Any]] = {}

    def _get_redis(self):
        """Get Redis client (lazy initialization)."""
        if self._redis is None:
            from app.redis import get_redis_client
            self._redis = get_redis_client()
        return self._redis

    def _build_cache_key(self, key: IdempotencyKey) -> str:
        """Build Redis cache key."""
        return f"idempotency:activity:{key}"

    async def get_cached_result(self, key: IdempotencyKey) -> Optional[Dict[str, Any]]:
        """
        Get cached result for an idempotency key.

        Args:
            key: The idempotency key

        Returns:
            Cached result if exists, None otherwise
        """
        cache_key = self._build_cache_key(key)

        # Try Redis first (for distributed workers)
        try:
            redis = self._get_redis()
            cached = redis.get(cache_key)
            if cached:
                import json
                return json.loads(cached)
        except Exception as e:
            logger.warning(f"Redis lookup failed for idempotency key: {e}")

        # Fall back to local cache
        return self._local_cache.get(cache_key)

    async def cache_result(
        self,
        key: IdempotencyKey,
        result: Dict[str, Any],
        ttl_seconds: Optional[int] = None
    ) -> None:
        """
        Cache a result for an idempotency key.

        Args:
            key: The idempotency key
            result: The result to cache
            ttl_seconds: TTL in seconds (default: 24 hours)
        """
        cache_key = self._build_cache_key(key)
        ttl = ttl_seconds or self.TTL_SECONDS

        # Store in Redis for distributed workers
        try:
            redis = self._get_redis()
            import json
            redis.setex(cache_key, ttl, json.dumps(result, default=str))
        except Exception as e:
            logger.warning(f"Failed to cache result in Redis: {e}")

        # Also store in local cache as backup
        self._local_cache[cache_key] = result

    async def execute_idempotent(
        self,
        key: IdempotencyKey,
        handler: Callable[[], Awaitable[Dict[str, Any]]],
        skip_cache: bool = False
    ) -> Dict[str, Any]:
        """
        Execute a handler with idempotency protection.

        If a cached result exists for the key, returns the cached result.
        Otherwise, executes the handler and caches the result.

        Args:
            key: The idempotency key
            handler: Async function to execute
            skip_cache: If True, always execute (don't use cache)

        Returns:
            Result from handler (or cached result)
        """
        # Check cache first
        if not skip_cache:
            cached = await self.get_cached_result(key)
            if cached:
                logger.info(
                    f"Idempotency cache hit for {key.activity_name} "
                    f"(attempt {key.attempt_number})"
                )
                return cached

        # Execute handler
        try:
            result = await handler()

            # Cache successful result
            await self.cache_result(key, result)

            return result

        except Exception as e:
            # Don't cache errors - allow retry
            logger.error(f"Idempotent handler failed for {key.activity_name}: {e}")
            raise

    def invalidate(self, key: IdempotencyKey) -> bool:
        """
        Invalidate a cached idempotency key.

        Use this for rollbacks when compensation activities need to
        allow re-execution of the original activity.

        Args:
            key: The idempotency key to invalidate

        Returns:
            True if key was deleted, False otherwise
        """
        cache_key = self._build_cache_key(key)

        # Remove from local cache
        if cache_key in self._local_cache:
            del self._local_cache[cache_key]

        # Remove from Redis
        try:
            redis = self._get_redis()
            deleted = redis.delete(cache_key)
            if deleted:
                logger.info(f"Invalidated idempotency key for {key.activity_name}")
            return deleted > 0
        except Exception as e:
            logger.warning(f"Failed to invalidate key in Redis: {e}")
            return False


# Singleton instance
_tracker: Optional[IdempotencyTracker] = None


def get_idempotency_tracker() -> IdempotencyTracker:
    """Get or create the idempotency tracker singleton."""
    global _tracker
    if _tracker is None:
        _tracker = IdempotencyTracker()
    return _tracker


# ============================================================================
# Helper Functions for Activities
# ============================================================================

async def make_idempotent_http_call(
    client,
    method: str,
    url: str,
    workflow_id: str,
    tenant_id: Optional[str] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Make an HTTP call with idempotency protection.

    This wraps httpx calls with automatic idempotency key generation
    and result caching for retries.

    Usage:
        async with httpx.AsyncClient() as client:
            result = await make_idempotent_http_call(
                client,
                "POST",
                f"{callum_url}/api/deals/{deal_id}/trigger-call",
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                json={"deal_id": deal_id}
            )

    Args:
        client: httpx.AsyncClient instance
        method: HTTP method (GET, POST, PUT, DELETE)
        url: Target URL
        workflow_id: Temporal workflow ID
        tenant_id: Optional tenant ID for key scoping
        **kwargs: Additional arguments passed to client.request()

    Returns:
        Response JSON data
    """
    import json

    # Generate idempotency key
    key = IdempotencyKey.from_activity(workflow_id, tenant_id)
    tracker = get_idempotency_tracker()

    async def _execute():
        # Add idempotency headers
        headers = kwargs.pop("headers", {})
        headers.update(key.to_header())

        response = await client.request(method, url, headers=headers, **kwargs)
        response.raise_for_status()

        # Handle empty responses
        if response.content:
            return response.json()
        return {"status": "success"}

    return await tracker.execute_idempotent(key, _execute)


def generate_compensation_key(workflow_id: str, activity_name: str) -> str:
    """
    Generate a key for tracking compensation activities.

    Used to ensure compensation activities are idempotent and track
    which original activities have been compensated.

    Format: compensation:{workflow_id}:{activity_name}
    """
    return f"compensation:{workflow_id}:{activity_name}"


def generate_outbox_event_id(workflow_id: str, event_type: str, aggregate_id: str) -> str:
    """
    Generate a unique event ID for the outbox pattern.

    Format: {workflow_id}:{event_type}:{aggregate_id}:{timestamp}

    This ensures events are unique and can be deduplicated.
    """
    timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
    return f"{workflow_id}:{event_type}:{aggregate_id}:{timestamp}"