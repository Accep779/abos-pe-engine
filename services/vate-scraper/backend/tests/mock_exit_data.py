import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from sqlalchemy import select
import sys
import os

# Ensure backend is in path
sys.path.append(os.path.join(os.getcwd(), 'backend'))

from database import async_session_maker, engine, Base
from models import Company, TransactionRaw
from services.exit_detector import ExitSignalDetector

async def verify_exit_detection():
    async with async_session_maker() as db:
        detector = ExitSignalDetector(db)
        
        # 1. Setup Mock Company
        client_id = "TEST_EXIT_001"
        
        # Using select for async compat
        result = await db.execute(select(Company).filter(Company.client_id == client_id))
        company = result.scalar_one_or_none()
        
        if not company:
            company = Company(
                client_id=client_id,
                bank_id="DEMO_BANK",
                name="Alpha Exit Corp",
                role="SELLER",
                revenue=Decimal("1000000.00"),
                profile_data="{}"
            )
            db.add(company)
            await db.commit()
            # Refresh for persistent object
            result = await db.execute(select(Company).filter(Company.client_id == client_id))
            company = result.scalar_one_or_none()

        # 2. Setup Mock Transactions (Cash Accumulation Pattern)
        # Month 1-2: low inflows (~50k)
        # Month 5-6: high inflows (~150k)
        now = datetime.utcnow()
        for i in range(6):
            date = now - timedelta(days=i*30)
            amount = Decimal("50000.00") if i > 3 else Decimal("150000.00")
            txn = TransactionRaw(
                bank_id="DEMO_BANK",
                client_id=client_id,
                date=date,
                amount=amount,
                description="Mock Revenue Deposit"
            )
            db.add(txn)
        
        await db.commit()
        
        # 3. Run Detection
        print(f"--- Running Exit Detection for {company.name} ---")
        signals = await detector.scan_company(company)
        
        import json
        print(json.dumps(signals, indent=2))
        
        if signals['exit_probability'] > 0:
            print("\n✅ Verification SUCCESS: Exit signals detected.")
        else:
            print("\n❌ Verification FAILED: No signals detected.")

if __name__ == "__main__":
    asyncio.run(verify_exit_detection())
