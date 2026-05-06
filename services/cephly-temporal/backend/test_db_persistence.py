import asyncio
import os
import sys
from pathlib import Path
import uuid
from datetime import datetime

# Add project root to path
sys.path.append(str(Path(__file__).parent))

# Use SQLite for this isolated test
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///test_persistence.db"

async def test_persistence():
    print("Testing Deal Model Persistence with Audit Fields...")
    
    from app.database import async_session_maker, engine, Base
    from app.models import Deal
    from sqlalchemy import select, update
    
    # 1. Setup Database
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("✅ Tables initialized.")
    
    deal_id = f"test_{uuid.uuid4().hex[:8]}"
    
    # 2. Insert Deal
    async with async_session_maker() as session:
        new_deal = Deal(
            id=deal_id,
            name="Persistence Test Corp",
            valuation="$1M",
            seller_motivation="High",
            status="Test"
        )
        session.add(new_deal)
        await session.commit()
    print(f"✅ Deal {deal_id} created.")
    
    # 3. Update with Audit Data
    mock_audit = {
        "risk_score": 15,
        "recommendation": "BUY",
        "summary": "Looks good in the persistent test."
    }
    
    try:
        async with async_session_maker() as session:
            await session.execute(
                update(Deal).where(Deal.id == deal_id).values(financial_audit=mock_audit)
            )
            await session.commit()
        print("✅ Audit field updated successfully.")
    except Exception as e:
        print(f"❌ Failed to update audit field: {e}")
        return

    # 4. Verify Data
    async with async_session_maker() as session:
        result = await session.execute(select(Deal).where(Deal.id == deal_id))
        deal = result.scalar_one_or_none()
        
        if deal and deal.financial_audit == mock_audit:
            print("✅ Verification Success: Audit data persisted and retrieved correctly!")
        else:
            print(f"❌ Verification Failed: Data mismatch. Got: {deal.financial_audit if deal else 'None'}")

if __name__ == "__main__":
    asyncio.run(test_persistence())
