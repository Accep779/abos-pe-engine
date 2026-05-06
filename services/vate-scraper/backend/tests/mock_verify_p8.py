import asyncio
import sys
import os
import json
from unittest.mock import AsyncMock, MagicMock
from decimal import Decimal
from datetime import datetime, timedelta

# Setup Paths
current_dir = os.getcwd()
backend_dir = os.path.join(current_dir, 'backend')
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

async def run_mock_test():
    try:
        from models import Company, TransactionRaw
        from services.exit_detector import ExitSignalDetector
        
        print("✅ Imports Successful")
        
        # 1. Mock Database Session
        mock_db = AsyncMock()
        
        # 2. Mock Company
        test_company = Company(
            client_id="MOCK_EXIT_001",
            name="Mock Exit Corp",
            revenue=Decimal("1000000.00"),
            profile_data="{}"
        )
        
        # 3. Setup ExitSignalDetector with mock db
        detector = ExitSignalDetector(mock_db)
        
        # 4. Mock _check_cash_accumulation results
        # We need to mock the result of self.db.execute(stmt)
        # The detector expects a result with .all() method
        
        now = datetime.utcnow()
        mock_results = []
        for i in range(6):
            # Create a mock object that has 'month' and 'total_inflow'
            # Note: The logic in detector uses func.date_trunc and func.sum
            row = MagicMock()
            row.month = now - timedelta(days=i*30)
            # High inflow (150k) for last 3 months, low (50k) for first 3
            row.total_inflow = Decimal("150000.00") if i < 3 else Decimal("50000.00")
            mock_results.append(row)
            
        # Mock result.all() for cash accumulation
        mock_result_obj = MagicMock()
        mock_result_obj.all.return_value = sorted(mock_results, key=lambda x: x.month)
        
        # We need to handle multiple calls to execute()
        # Call 1: Cash accumulation stmt.all()
        # Call 2: Recent payroll scalar()
        # Call 3: Previous payroll scalar()
        
        mock_scalar_recent = MagicMock()
        mock_scalar_recent.scalar.return_value = Decimal("8000.00") # No reduction
        
        mock_scalar_prev = MagicMock()
        mock_scalar_prev.scalar.return_value = Decimal("10000.00")
        
        mock_db.execute.side_effect = [mock_result_obj, mock_scalar_recent, mock_scalar_prev]
        
        # 5. Run Detection
        print(f"--- Running Mocked Exit Detection for {test_company.name} ---")
        signals = await detector.scan_company(test_company)
        print(json.dumps(signals, indent=2))
        
        if signals['exit_probability'] >= 0.35:
            print("\n✅ PHASE 8 MOCK VERIFICATION SUCCESS: Heuristics correctly triggered.")
        else:
            print("\n❌ PHASE 8 MOCK VERIFICATION FAILED: Logic error in Heuristics.")
                
    except Exception as e:
        print(f"❌ TEST ERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(run_mock_test())
