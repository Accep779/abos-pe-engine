"""
SQLAlchemy-backed TelemetryStore for aBOS.
Implements the shared TelemetryStore protocol using AgentThought model.
"""

from typing import List
import uuid
from sqlalchemy import select, insert, desc
from app.database import async_session_maker
from app.models.base_models import AgentThought
from shared.py.autonomy_threshold.types import TelemetryStore

class AgentThoughtTelemetryStore(TelemetryStore):
    """
    Connects the shared Autonomy Threshold service to aBOS PostgreSQL.
    Uses the AgentThought table to track human approval/rejection patterns.
    """
    
    async def get_approved_scores(self, tenant_id: str, limit: int) -> List[float]:
        """
        Retrieves the most recent human-approved risk scores for a tenant.
        Used to calculate the dynamic 'p90' risk tolerance.
        """
        try:
            tenant_uuid = uuid.UUID(tenant_id) if isinstance(tenant_id, str) else tenant_id
        except ValueError:
            return []

        async with async_session_maker() as session:
            query = (
                select(AgentThought.confidence_score)
                .where(AgentThought.tenant_id == tenant_uuid)
                .where(AgentThought.thought_type == "human_approval")
                .order_by(desc(AgentThought.created_at))
                .limit(limit)
            )
            result = await session.execute(query)
            # confidence_score in AgentThought corresponds to the risk score of the approved deal
            return [float(row[0]) for row in result.scalars().all()]

    async def record_decision(self, tenant_id: str, score: float, approved: bool) -> None:
        """
        Records a manual decision from the IC (Investment Committee).
        This feed-forward loop adapts the engine's autonomy over time.
        """
        try:
            tenant_uuid = uuid.UUID(tenant_id) if isinstance(tenant_id, str) else tenant_id
        except ValueError:
            return

        async with async_session_maker() as session:
            stmt = insert(AgentThought).values(
                tenant_id=tenant_uuid,
                agent_type="human",
                thought_type="human_approval" if approved else "human_rejection",
                summary=f"Human {'approved' if approved else 'rejected'} deal with risk score {score}",
                confidence_score=score,
                detailed_reasoning={"manual_override": True, "approved": approved}
            )
            await session.execute(stmt)
            await session.commit()
