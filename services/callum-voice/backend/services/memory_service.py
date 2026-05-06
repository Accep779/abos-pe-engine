from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from typing import List, Optional, Dict
from models.voltagent import VoltagentMemory
from models.lead import Lead

class MemoryService:
    def __init__(self, db_session: AsyncSession, org_id: str):
        self.db = db_session
        self.org_id = org_id

    async def add_memory(self, lead_id: str, context_data: Dict, memory_type: str = "general"):
        """Save a new memory/context item for a lead."""
        memory = VoltagentMemory(
            org_id=self.org_id,
            lead_id=lead_id,
            memory_type=memory_type,
            context_data=context_data
        )
        self.db.add(memory)
        await self.db.commit()
        return memory

    async def get_recent_memories(self, lead_id: str, limit: int = 5) -> List[VoltagentMemory]:
        """Retrieve most recent memories for a lead."""
        result = await self.db.execute(
            select(VoltagentMemory)
            .where(VoltagentMemory.lead_id == lead_id)
            .where(VoltagentMemory.org_id == self.org_id)
            .order_by(desc(VoltagentMemory.created_at))
            .limit(limit)
        )
        return result.scalars().all()

    async def get_lead_context_string(self, lead_id: str) -> str:
        """Format memories into a string for LLM system prompt."""
        memories = await self.get_recent_memories(lead_id, limit=10)
        if not memories:
            return ""
        
        context_str = "PREVIOUS CONTEXT:\n"
        for mem in memories:
            # Assumes context_data has 'summary' or 'content' key, or is a simple dict
            content = mem.context_data.get("summary") or mem.context_data.get("content") or str(mem.context_data)
            context_str += f"- [{mem.created_at.strftime('%Y-%m-%d')}] {content}\n"
        
        return context_str
