import logging
from datetime import datetime
from typing import Any, Dict, Optional
from sqlalchemy import insert
from database import engine
from models import RMAction
from services.subsystem_logger import get_logger

logger = get_logger("services.audit_logger")

class AuditLogger:
    """
    Service for immutable compliance logging of RM actions and system events.
    Captures context, timestamps, and metadata for audit trails.
    """
    
    @staticmethod
    async def log_action(
        rm_id: str,
        action_type: str,
        deal_id: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        agent_id: Optional[str] = None
    ):
        """
        Record a Relationship Manager action or Agent decision to the audit log.
        """
        try:
            timestamp = datetime.utcnow()
            payload = metadata if metadata else {}
            if agent_id:
                payload["agent_id"] = agent_id
                
            async with engine.begin() as conn:
                await conn.execute(
                    insert(RMAction).values(
                        rm_id=rm_id,
                        action_type=action_type,
                        deal_id=deal_id,
                        timestamp=timestamp,
                        metadata_json=payload
                    )
                )
            logger.info(f"Audit log entry created: RM[{rm_id}] via Agent[{agent_id}] - {action_type}")
        except Exception as e:
            logger.error(f"Failed to create audit log entry: {e}")
            raise

    @staticmethod
    async def log_system_event(
        event_type: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Record a significant system event (e.g., bulk onboarding start/success).
        Uses 'SYSTEM' as the rm_id.
        """
        await AuditLogger.log_action(
            rm_id="SYSTEM",
            action_type=event_type,
            metadata=metadata
        )
