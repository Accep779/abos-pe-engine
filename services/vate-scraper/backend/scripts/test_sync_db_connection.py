
import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
# Simulate the logic in database.py
# Simulate the logic in database.py
SYNC_DATABASE_URL = DATABASE_URL.replace("+asyncpg", "").replace("?ssl=", "?sslmode=").replace("&ssl=", "&sslmode=")

def test_connection():
    print(f"Testing SYNC connection to: {SYNC_DATABASE_URL.split('@')[-1]}")
    try:
        engine = create_engine(SYNC_DATABASE_URL, echo=False)
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            print(f"Sync Connection Successful! Result: {result.scalar()}")
        engine.dispose()
    except Exception as e:
        print(f"Sync Connection Failed: {e}")

if __name__ == "__main__":
    test_connection()
