#!/usr/bin/env python3
import asyncio
import os
import sys
from pathlib import Path
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

# Add current directory to path to import database and models
sys.path.insert(0, str(Path(__file__).parent.parent))

# Manual .env loading
env_path = Path(__file__).parent.parent / ".env"
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                key, value = line.strip().split("=", 1)
                os.environ[key] = value

async def migrate():
    from database import DATABASE_URL
    print(f"Migrating database: {DATABASE_URL.split('@')[-1] if '@' in DATABASE_URL else DATABASE_URL}")
    
    engine = create_async_engine(DATABASE_URL)
    
    columns = [
        ("property_condition", "TEXT"),
        ("timeline_score", "INTEGER"),
        ("asking_price", "VARCHAR(50)"),
        ("motivation_score", "INTEGER")
    ]
    
    async with engine.begin() as conn:
        for col_name, col_type in columns:
            try:
                print(f"Adding column {col_name}...")
                await conn.execute(text(f"ALTER TABLE leads ADD COLUMN {col_name} {col_type}"))
                print(f"Successfully added {col_name}")
            except Exception as e:
                if "already exists" in str(e).lower() or "duplicate column" in str(e).lower():
                    print(f"Column {col_name} already exists, skipping.")
                else:
                    print(f"Error adding {col_name}: {e}")
    
    await engine.dispose()
    print("Migration complete!")

if __name__ == "__main__":
    asyncio.run(migrate())
