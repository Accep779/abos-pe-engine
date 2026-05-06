import asyncio
import os
import sys
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text

# List of potential URLs to test
URLS_TO_TEST = [
    "postgresql+asyncpg://vate:vate_password_change_me@localhost/vate",
    "postgresql+asyncpg://vate:vate@localhost/vate",
    "postgresql+asyncpg://vate:password@localhost/vate",
    "postgresql+asyncpg://postgres:postgres@localhost/vate",
    "postgresql+asyncpg://postgres:password@localhost/vate",
    "postgresql+asyncpg://postgres:postgres@localhost/postgres"
]

async def test_connect(url):
    print(f"Testing: {url.split('@')[0]}@...")
    try:
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        print("✅ SUCCESS!")
        return True
    except Exception as e:
        print(f"❌ FAILED: {str(e).split(']')[0]}")
        return False
    finally:
        await engine.dispose()

async def main():
    print("Diagnostics: Testing DB Connectivity...")
    for url in URLS_TO_TEST:
        if await test_connect(url):
            print(f"\nFOUND WORKING URL: {url}")
            # Write to a temp file so I can read it
            with open("db_url_found.txt", "w") as f:
                f.write(url)
            sys.exit(0)
    print("\nALL FAILED.")
    sys.exit(1)

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
