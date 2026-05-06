import asyncio
import sys
from pathlib import Path

# Add backend to path
backend_path = Path(__file__).parent.parent
sys.path.append(str(backend_path))

try:
    from services.inference_provider import MultiProviderService
except ImportError as e:
    print(f"Import Error: {e}")
    sys.exit(1)

async def verify_inference():
    print("🤖 Verifying Multi-Provider LLM Service...")
    service = MultiProviderService()
    
    print(f"Configured Providers: {len(service.providers)}")
    for p in service.providers:
        print(f" - {p.__class__.__name__}")
        
    try:
        print("\nSending Test Prompt...")
        response = await service.generate("Hello, are you online?", system_prompt="Answer briefly.")
        print(f"✅ Response received:\n{response}")
    except Exception as e:
        print(f"❌ Inference Failed: {e}")

if __name__ == "__main__":
    asyncio.run(verify_inference())
