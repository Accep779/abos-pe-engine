#!/usr/bin/env python3
import asyncio
import os
import sys
from pathlib import Path
from uuid import uuid4

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))
# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

# Manual .env loading
# Script is in backend/scripts/verify.py, .env is in backend/.env
env_path = Path(__file__).parent.parent / ".env"
print(f"Checking for .env at: {env_path.absolute()}")
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ[key] = value
                if key == "DATABASE_URL":
                    print(f"Loaded DATABASE_URL from .env")
else:
    print(".env NOT FOUND")

async def test_persistence():
    from database import AsyncSessionLocal
    from services.skill_state_service import SkillStateService
    from models.lead import Lead
    from sqlalchemy import select

    org_id = "test_org"
    lead_id = str(uuid4())
    
    async with AsyncSessionLocal() as db:
        # 1. Create a dummy lead
        lead = Lead(
            id=lead_id,
            organization_id=org_id,
            name="Test Real Estate Lead",
            phone="+1234567890",
            status="new"
        )
        db.add(lead)
        await db.commit()
        print(f"Created test lead {lead_id}")

        # 2. Simulate qualification data
        service = SkillStateService(db, org_id)
        qualification_data = {
            "qualification_score": 85,
            "recommendation": "hot",
            "property_condition": "Needs new roof and HVAC",
            "timeline_score": 9,
            "asking_price": "$250,000",
            "motivation_score": 10,
            "responses": {
                "0": {"answer": "Yes, I want to sell", "insights": {}},
                "3": {"answer": "Need to move this month", "insights": {"timeline_score": 10}},
                "4": {"answer": "Asking $250k", "insights": {"asking_price": "$250,000"}}
            }
        }

        # 3. Update lead qualification
        await service.update_lead_qualification(lead_id, qualification_data)
        await db.commit()
        print("Updated lead qualification via service")

        # 4. Verify data in DB
        result = await db.execute(select(Lead).where(Lead.id == lead_id))
        updated_lead = result.scalar_one()

        print("\nVerification Results:")
        print(f"  Score: {updated_lead.score} (Expected: 85)")
        print(f"  Property Condition: {updated_lead.property_condition} (Expected: Needs new roof and HVAC)")
        print(f"  Timeline Score: {updated_lead.timeline_score} (Expected: 9)")
        print(f"  Asking Price: {updated_lead.asking_price} (Expected: $250,000)")
        print(f"  Motivation Score: {updated_lead.motivation_score} (Expected: 10)")
        print(f"  Temperature: {updated_lead.temperature} (Expected: hot)")

        success = (
            updated_lead.score == 85 and
            updated_lead.property_condition == "Needs new roof and HVAC" and
            updated_lead.timeline_score == 9 and
            updated_lead.asking_price == "$250,000" and
            updated_lead.motivation_score == 10
        )
        
        if success:
            print("\n✅ Verification SUCCESSFUL")
        else:
            print("\n❌ Verification FAILED")
            
        # Cleanup
        await db.delete(updated_lead)
        await db.commit()
        print(f"Cleaned up test lead {lead_id}")

if __name__ == "__main__":
    asyncio.run(test_persistence())
