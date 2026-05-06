import asyncio
import sys
from pathlib import Path
from sqlalchemy import text

# Add backend to path
backend_path = Path(__file__).parent.parent
sys.path.append(str(backend_path))

from database import async_session_maker
from config import settings

async def apply_patch():
    print(f"DEBUG: Using DB URL: {settings.DATABASE_URL.replace('vate_password_change_me', '***')}")
    print("🛠️ Applying DB Patch: 002_jsonb_audit.sql...")
    
    # Read SQL file
    migration_file = backend_path / "migrations" / "002_jsonb_audit.sql"
    if not migration_file.exists():
        print(f"File not found: {migration_file}")
        return

    sql_content = migration_file.read_text()
    
    # Execute
    async with async_session_maker() as db:
        try:
            # Split by statement if needed, but sqlalchemy execute usually handles one statement.
            # Postgres blocks usually separated by semicolons.
            # We'll simple-split by double newline or execute raw.
            # Actually, execute(text()) might fail on multiple statements if driver doesn't support it.
            # asyncpg usually supports multiple statements in one execute or use `connection.execute`.
            
            # Let's try splitting carefully
            statements = [s.strip() for s in sql_content.split(';') if s.strip()]
            
            for stmt in statements:
                print(f"Executing: {stmt[:50]}...")
                await db.execute(text(stmt))
            
            await db.commit()
            print("✅ Patch Applied Successfully")
        except Exception as e:
            print(f"❌ Patch Failed: {e}")
            await db.rollback()

if __name__ == "__main__":
    asyncio.run(apply_patch())
