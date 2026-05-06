import asyncio
import os
import sys
from pathlib import Path
from sqlalchemy import text

# Add backend to path
backend_path = Path(__file__).parent.parent
sys.path.append(str(backend_path))

try:
    from database import async_session_maker
except ImportError as e:
    print(f"Import Error: {e}")
    sys.exit(1)

async def check_schema():
    print("🔍 Checking Database Schema for JSONB support...")
    async with async_session_maker() as db:
        # Check Company.profile_data type
        result = await db.execute(text("SELECT data_type FROM information_schema.columns WHERE table_name = 'companies' AND column_name = 'profile_data'"))
        ctype = result.scalar()
        print(f"Company.profile_data type: {ctype}")
        
        if ctype == 'jsonb':
            print("✅ Company.profile_data is JSONB")
        else:
            print("❌ Company.profile_data is NOT JSONB (Fix required)")

        # Check AuditLog table existence
        result = await db.execute(text("SELECT to_regclass('audit_logs')"))
        exists = result.scalar()
        if exists:
            print("✅ AuditLog table exists")
            # Check metadata_json type
            result = await db.execute(text("SELECT data_type FROM information_schema.columns WHERE table_name = 'audit_logs' AND column_name = 'metadata_json'"))
            ctype = result.scalar()
            print(f"AuditLog.metadata_json type: {ctype}")
        else:
            print("❌ AuditLog table MISSING (Fix required)")

if __name__ == "__main__":
    asyncio.run(check_schema())
