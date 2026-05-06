
import asyncio
import os
import httpx
from redis.asyncio import Redis
from dotenv import load_dotenv

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL")
# The .env file now has OLLAMA_MODEL set, but let's check what's actually there
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "deepseek-r1:8b") 
REDIS_URL = os.getenv("REDIS_URL")

async def check_ollama():
    print(f"Checking Ollama at {OLLAMA_URL} for model '{OLLAMA_MODEL}'...")
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(f"{OLLAMA_URL}/api/show", json={"name": OLLAMA_MODEL})
            if resp.status_code == 200:
                print(f"✅ Ollama Model '{OLLAMA_MODEL}' FOUND.")
            else:
                print(f"❌ Ollama Model '{OLLAMA_MODEL}' NOT FOUND. (Status: {resp.status_code})")
                print(f"Response: {resp.text[:200]}")
    except Exception as e:
        print(f"❌ Ollama Connection Failed: {e}")

async def check_redis():
    print(f"Checking Redis at {REDIS_URL}...")
    try:
        redis = Redis.from_url(REDIS_URL)
        if await redis.ping():
            print(f"✅ Redis Connection SUCCESS.")
        await redis.close()
    except Exception as e:
        print(f"❌ Redis Connection Failed: {e}")

async def main():
    await check_ollama()
    await check_redis()

if __name__ == "__main__":
    asyncio.run(main())
