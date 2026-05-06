import json
import logging
from typing import Optional, Dict, Any
from redis import Redis
from config import settings
from datetime import datetime

logger = logging.getLogger(__name__)

class TaskTracker:
    """
    Tracks background task status and progress using Redis.
    Inspired by OpenClaw's session status tracking.
    """
    
    def __init__(self, redis_url: str = settings.REDIS_URL):
        self.redis = Redis.from_url(redis_url, decode_responses=True)
        self.ttl = 86400  # 24 hours

    def _get_key(self, task_id: str) -> str:
        return f"vate:task:{task_id}"

    def update_status(
        self, 
        task_id: str, 
        status: str, 
        progress: float = 0.0, 
        message: str = "",
        meta: Optional[Dict[str, Any]] = None
    ):
        """Update task status in Redis"""
        data = {
            "task_id": task_id,
            "status": status,
            "progress": round(progress, 2),
            "message": message,
            "updated_at": datetime.now().isoformat(),
            "meta": meta or {}
        }
        
        self.redis.set(self._get_key(task_id), json.dumps(data), ex=self.ttl)
        logger.debug(f"Task {task_id} updated: {status} ({progress}%)")

    def get_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve task status from Redis"""
        raw = self.redis.get(self._get_key(task_id))
        if not raw:
            return None
        return json.loads(raw)

    def mark_complete(self, task_id: str, message: str = "Task completed successfully", result: Optional[Any] = None):
        """Mark task as finished"""
        self.update_status(task_id, "COMPLETED", progress=100.0, message=message, meta={"result": result})

    def mark_failed(self, task_id: str, error: str):
        """Mark task as failed"""
        self.update_status(task_id, "FAILED", progress=0.0, message=error)
