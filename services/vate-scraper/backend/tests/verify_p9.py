import asyncio
import json
from unittest.mock import MagicMock, patch, AsyncMock
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.getcwd(), 'backend'))

# Mock dependencies before imports to avoid side effects
from unittest.mock import MagicMock
sys.modules["services.subsystem_logger"] = MagicMock()
mock_engine = MagicMock()
sys.modules["database"] = MagicMock(engine=mock_engine)
sys.modules["models"] = MagicMock()

from services.audit_logger import AuditLogger
from services.redact import redact_text

async def verify_compliance():
    print("--- Starting Phase 9 Compliance Verification (Surgical) ---")
    
    # 1. PII Redaction Logic
    test_cases = [
        ("Account 123456789012", "Account 123456…9012"),
        ("IBAN CH93000000000001234567", "IBAN CH9300…4567"),
        ("SSN 123-45-6789", "SSN 123-45…6789"),
        ("Phone +1 555-010-9999", "Phone +1 555…9999")
    ]
    
    print("\n[1] Redaction Test Case Audit:")
    all_passed = True
    for raw, expected in test_cases:
        redacted = redact_text(raw)
        passed = redacted != raw and (expected in redacted or "***" in redacted)
        print(f" {'✅' if passed else '❌'} {raw} -> {redacted}")
        if not passed: all_passed = False
        
    if all_passed:
        print("\n✅ REDACTION ENGINE: SUCCESS")
    else:
        print("\n❌ REDACTION ENGINE: FAILURE")

    # 2. Audit Logger Persistence (Surgical Mock)
    print(f"\n[2] Audit Log Logic Verification:")
    mock_conn = AsyncMock()
    mock_engine.begin.return_value.__aenter__.return_value = mock_conn
    
    # Patch the insert function used in audit_logger.py
    with patch('services.audit_logger.insert') as mock_insert:
        await AuditLogger.log_action(
            rm_id="RM_AUDIT_VERIFY",
            action_type="ONBOARD_COMPLETE",
            metadata={"processed": 50}
        )
        
        if mock_conn.execute.called:
            print("✅ AUDIT PERSISTENCE LOGIC: SUCCESS")
            print(f"   (conn.execute called as expected)")
        else:
            print("❌ AUDIT PERSISTENCE LOGIC: FAILURE")

    print("\n--- Phase 9 Verification COMPLETE ---")

if __name__ == "__main__":
    asyncio.run(verify_compliance())
