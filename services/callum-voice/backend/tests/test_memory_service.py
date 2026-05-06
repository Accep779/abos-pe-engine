import pytest
from services.memory_service import MemoryService
from models.voltagent import VoltagentMemory
from sqlalchemy import select

class TestMemoryService:
    """Test Voltagent Memory Service."""

    @pytest.mark.asyncio
    async def test_add_memory(self, db_session, test_organization, test_lead):
        """Test adding a memory."""
        service = MemoryService(db_session, test_organization.id)
        
        context_data = {"summary": "Client interested in AI features"}
        memory = await service.add_memory(
            lead_id=test_lead.id,
            context_data=context_data,
            memory_type="call_summary"
        )
        
        assert memory.id is not None
        assert memory.lead_id == test_lead.id
        assert memory.org_id == test_organization.id
        assert memory.memory_type == "call_summary"
        assert memory.context_data == context_data

        # Verify DB persistence
        result = await db_session.execute(select(VoltagentMemory).where(VoltagentMemory.id == memory.id))
        stored_memory = result.scalar_one()
        assert stored_memory.context_data == context_data

    @pytest.mark.asyncio
    async def test_get_recent_memories(self, db_session, test_organization, test_lead):
        """Test retrieving recent memories."""
        service = MemoryService(db_session, test_organization.id)
        
        # Add 3 memories
        await service.add_memory(test_lead.id, {"content": "Memory 1"})
        import asyncio
        await asyncio.sleep(0.01) # Ensure timestamp difference
        await service.add_memory(test_lead.id, {"content": "Memory 2"})
        await asyncio.sleep(0.01)
        await service.add_memory(test_lead.id, {"content": "Memory 3"})
        
        # Get recent 2
        memories = await service.get_recent_memories(test_lead.id, limit=2)
        assert len(memories) == 2
        assert memories[0].context_data["content"] == "Memory 3" # Recent first
        assert memories[1].context_data["content"] == "Memory 2"

    @pytest.mark.asyncio
    async def test_lead_context_string(self, db_session, test_organization, test_lead):
        """Test formatting context string."""
        service = MemoryService(db_session, test_organization.id)
        
        await service.add_memory(test_lead.id, {"summary": "Discussed pricing"})
        await service.add_memory(test_lead.id, {"content": "Client likes standard plan"})
        
        context_str = await service.get_lead_context_string(test_lead.id)
        
        assert "PREVIOUS CONTEXT:" in context_str
        assert "Discussed pricing" in context_str
        assert "Client likes standard plan" in context_str

    @pytest.mark.asyncio
    async def test_memory_isolation(self, db_session, test_organization, test_lead, test_lead_other_org):
        """Test memory isolation between organizations."""
        service = MemoryService(db_session, test_organization.id)
        
        # Add memory for lead in OTHER org (should not normally happen via service, but possible in DB)
        # But if we use service with org_id 1, prompt lead from org 2, it should ideally fail or tag it with org 1.
        # The service enforces self.org_id.
        
        # Let's verify we can't see memories from other org if we initialized service with org 1.
        # First, insert memory manually for other org
        other_memory = VoltagentMemory(
            org_id="other-org-id", # Different org
            lead_id=test_lead.id, # Same lead (theoretical collision or same ID but diff org)
            context_data={"secret": "Hidden"}
        )
        db_session.add(other_memory)
        await db_session.commit()
        
        memories = await service.get_recent_memories(test_lead.id)
        # Should NOT see other_memory
        for mem in memories:
            assert mem.context_data != {"secret": "Hidden"}
