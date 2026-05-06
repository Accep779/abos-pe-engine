from sqlalchemy.ext.asyncio import AsyncSession
from models import AuditLog
from datetime import datetime
from typing import Optional, Dict, Any
import json

class AuditLogger:
    """Service to log security and compliance events"""
    
    def __init__(self, db: AsyncSession):
        self.db = db

    async def log_event(
        self,
        user_id: str,
        action: str,
        resource_id: Optional[str] = None,
        status: str = "SUCCESS",
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None
    ):
        """
        Log an audit event to the database.
        
        Args:
            user_id: ID of the actor
            action: Event type (e.g. LOGIN, VIEW_DEAL)
            resource_id: ID of the target resource
            status: Outcome of the action
            metadata: Additional context
            ip_address: Origin IP
        """
        try:
            log_entry = AuditLog(
                user_id=user_id,
                action=action,
                resource_id=resource_id,
                status=status,
                ip_address=ip_address,
                metadata_json=metadata or {},
                timestamp=datetime.utcnow()
            )
            self.db.add(log_entry)
            # We assume the caller manages transaction commit, OR we flush here if critical.
            # For audit logs, best effort persistence is often preferred to not block main flow,
            # but for compliance, we might want strict commits.
            # Here we rely on session lifecycle.
            
        except Exception as e:
            # Fallback logging if DB fails
            print(f"CRITICAL AUDIT FAILURE: {e} | Event: {action} by {user_id}")

    @staticmethod
    async def log_event_atomic(
        db_maker, # pass sessionmaker
        user_id: str,
        action: str,
        **kwargs
    ):
        """Atomic logging that commits immediately (for critical security events)"""
        async with db_maker() as db:
            logger = AuditLogger(db)
            await logger.log_event(user_id, action, **kwargs)
            await db.commit()
