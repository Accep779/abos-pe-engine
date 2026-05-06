import asyncio
import os
from dotenv import load_dotenv, find_dotenv
load_dotenv(find_dotenv(), override=True)
print(f"DEBUG: DATABASE_URL={os.getenv('DATABASE_URL')}")

from sqlalchemy import text
from database import engine

async def verify_neon_connection():
    """Verify connectivity to Neon PostgreSQL database."""
    print("Testing Neon connection...")
    print(f"Engine Dialect: {engine.dialect.name}")
    
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT version();"))
            # Check alembic version
            print("\nAlembic Version:")
            try:
                result = await conn.execute(text("SELECT version_num FROM alembic_version;"))
                print(f" - {result.scalar()}")
            except Exception as e:
                print(f" - No version found or table missing ({e})")

            # List tables
            print("\nListing Tables:")
            result = await conn.execute(text("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public'
                ORDER BY table_name;
            """))
            tables = result.fetchall()
            for t in tables:
                print(f" - {t[0]}")
            
    except Exception as e:
        print(f"Connection failed: {e}")

if __name__ == "__main__":
    asyncio.run(verify_neon_connection())
