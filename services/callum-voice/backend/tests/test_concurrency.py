import pytest
import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from services.skill_state_service import SkillStateService
from models.lead import Lead
from database import AsyncSessionLocal, engine, Base
import uuid

@pytest.mark.asyncio
async def test_concurrent_lead_qualification():
    """
    Test that concurrent updates to the same lead are serialized correctly.
    """
    # Initialize DB (create tables)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    org_id = str(uuid.uuid4())
    lead_id = str(uuid.uuid4())
    
    # Setup: Create a lead
    async with AsyncSessionLocal() as db:
        lead = Lead(
            id=lead_id,
            organization_id=org_id,
            first_name="Test",
            last_name="Lead",
            status="new"
        )
        db.add(lead)
        await db.commit()

    # Define two simultaneous workers
    async def worker(worker_id: int):
        async with AsyncSessionLocal() as db:
            service = SkillStateService(db, org_id)
            # simulate a slow qualification process
            # if locking works, the second worker should wait for the first to finish
            await service.update_lead_qualification(lead_id, {
                "qualification_score": 80 + worker_id,
                "recommendation": "hot" if worker_id == 1 else "warm"
            })
            await db.commit()

    # Run concurrently
    await asyncio.gather(worker(1), worker(2))

    # Verify: Check final state (the last one should win, but no crash or corruption)
    async with AsyncSessionLocal() as db:
        service = SkillStateService(db, org_id)
        service_lead = await db.get(Lead, lead_id)
        assert service_lead is not None
        assert service_lead.score in [81, 82]
        assert service_lead.call_count == 2
