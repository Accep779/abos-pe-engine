import asyncio
import sys
import os
import json
import traceback

# Setup Paths
current_dir = os.getcwd()
backend_dir = os.path.join(current_dir, 'backend')
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

print(f"Working Directory: {current_dir}")
print(f"Backend Directory: {backend_dir}")
print(f"Sys Path: {sys.path[:3]}...")

async def run_test():
    try:
        from database import async_session_maker, engine, Base
        from models import Company, TransactionRaw
        from services.exit_detector import ExitSignalDetector
        from sqlalchemy import select
        from decimal import Decimal
        from datetime import datetime, timedelta
        
        print("✅ Imports Successful")
        
        async with async_session_maker() as db:
            detector = ExitSignalDetector(db)
            client_id = "TEST_EXIT_001"
            
            # Use a fresh test company to avoid conflicts
            test_id = f"TEST_EXIT_{int(datetime.now().timestamp())}"
            company = Company(
                client_id=test_id,
                bank_id="DEMO_BANK",
                name="Alpha Exit Corp",
                role="SELLER",
                revenue=Decimal("1000000.00"),
                profile_data="{}"
            )
            db.add(company)
            
            # Setup Mock Transactions (Cash Accumulation Pattern)
            now = datetime.utcnow()
            for i in range(6):
                date = now - timedelta(days=i*30)
                # Last 3 months: 150k each, Previous 3 months: 50k each
                amount = Decimal("150000.00") if i < 3 else Decimal("50000.00")
                txn = TransactionRaw(
                    bank_id="DEMO_BANK",
                    client_id=test_id,
                    date=date,
                    amount=amount,
                    description="Revenue Deposit"
                )
                db.add(txn)
            
            await db.commit()
            
            # Run Detection
            print(f"--- Running Exit Detection for {company.name} ---")
            signals = await detector.scan_company(company)
            print(json.dumps(signals, indent=2))
            
            if signals['exit_probability'] >= 0.35:
                print("\n✅ PHASE 8 VERIFICATION SUCCESS: Cash Accumulation Signal Identified.")
            else:
                print("\n❌ PHASE 8 VERIFICATION FAILED: Heuristics did not trigger as expected.")
                
    except Exception as e:
        print(f"❌ TEST ERROR: {e}")
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(run_test())
