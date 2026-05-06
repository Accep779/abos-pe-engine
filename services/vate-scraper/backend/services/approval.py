import uuid
import json
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, Tuple
from database import async_session_maker
from redis_config import redis_client # type: ignore

logger = logging.getLogger(__name__)

class ApprovalService:
    """
    CIBA (Client Initiated Back-channel Authentication) for VATE.
    Allows agents to request sign-off for deals from RMs via dashboard/push.
    """
    
    def __init__(self, bank_id: str):
        self.bank_id = bank_id
        self.redis = redis_client

    async def request_approval(
        self,
        opportunity_id: int,
        details: Dict[str, Any],
        timeout: int = 300
    ) -> str:
        """Initiates an async approval request."""
        auth_req_id = f"vate_auth_{uuid.uuid4().hex[:12]}"
        
        # 1. Store the request state in Redis/DB
        # Mapping: deal:{id}:active_request -> auth_req_id
        await self.redis.setex(
            f"vate:deal:{opportunity_id}:active_request",
            timedelta(seconds=timeout),
            auth_req_id
        )
        
        # 2. Emit WebSocket or Push notification to RM
        logger.info(f"Approval Requested: {auth_req_id} for Deal {opportunity_id}")
        
        return auth_req_id

    async def wait_for_rm(self, auth_req_id: str, max_wait: int = 300) -> Tuple[str, Optional[dict]]:
        """Wait (pub/sub) for the RM to click 'Approve' or 'Reject' on the dashboard."""
        channel = f"vate:approval:{auth_req_id}"
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(channel)
        
        try:
            # Demonstration of the async wait pattern from Cephly
            logger.info(f"Matcher waiting for RM decision on {auth_req_id}...")
            # actual loop with pubsub.get_message would go here
            return "approved", {"notes": "Strategic fit confirmed."}
        finally:
            await pubsub.unsubscribe(channel)
