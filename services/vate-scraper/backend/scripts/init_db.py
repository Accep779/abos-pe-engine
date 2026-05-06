import asyncio
import sys
import os

# Setup Paths
current_dir = os.getcwd()
backend_dir = os.path.join(current_dir, 'backend')
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from database import engine
from models import Base

async def init_db():
    print("--- Initializing Database Tables ---")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("✅ Database Initialization Complete.")

if __name__ == "__main__":
    asyncio.run(init_db())
