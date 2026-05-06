import json
import hashlib
import logging
from datetime import timedelta
from typing import Callable, Any, Optional
from redis_config import redis_client

logger = logging.getLogger(__name__)

class IdempotencyError(Exception):
    """Raised for idempotency-related issues."""
    pass

class IdempotencyMiddleware:
    """
    Redis-backed idempotency for critical VATE operations.
    Prevents duplicate ingestion or deal actions.
    """
    
    TTL_HOURS = 24
    
    def __init__(self):
        self.redis = redis_client
    
    async def ensure_idempotent(
        self,
        key: str,
        bank_id: str,
        endpoint: str,
        handler: Callable,
        *args,
        **kwargs
    ) -> Any:
        """Execute handler with idempotency protection."""
        if not key:
            raise IdempotencyError("Idempotency-Key header is required")
        
        cache_key = self._build_cache_key(key, bank_id, endpoint)
        
        # Check cache
        cached_result = await self.redis.get(cache_key)
        if cached_result:
            logger.info(f"Idempotency hit for {key[:8]}...")
            return json.loads(cached_result)
        
        # Execute
        try:
            result = await handler(*args, **kwargs)
            
            # Cache
            await self.redis.setex(
                cache_key,
                int(timedelta(hours=self.TTL_HOURS).total_seconds()),
                json.dumps(result, default=str)
            )
            return result
        except Exception as e:
            logger.error(f"Idempotency failure: {e}")
            raise
    
    def _build_cache_key(self, key: str, bank_id: str, endpoint: str) -> str:
        endpoint_hash = hashlib.sha256(endpoint.encode()).hexdigest()[:8]
        return f"vate:idempotency:{bank_id}:{endpoint_hash}:{key}"
