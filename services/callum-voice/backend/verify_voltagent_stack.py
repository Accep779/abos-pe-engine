import asyncio
import sys
import os
from pathlib import Path

# Add project root AND backend to path
sys.path.append(str(Path(__file__).parent.parent))
sys.path.append(str(Path(__file__).parent))

from dotenv import load_dotenv, find_dotenv
load_dotenv(find_dotenv(), override=True)

async def verify_stack():
    print("[INFO] Verifying VoltAgent Native Stack...")
    
    # 1. Imports
    try:
        print("  - Importing MemoryService...", end=" ")
        from services.memory_service import MemoryService
        print("[OK]")
        
        print("  - Importing EvaluationService...", end=" ")
        from services.evaluation_service import EvaluationService
        print("[OK]")
        
        print("  - Importing Supervisor...", end=" ")
        from agent.supervisor import Supervisor
        print("[OK]")
        
        print("  - Importing SetterSkill...", end=" ")
        from agent.skills.builtin.setter import SetterSkill
        print("[OK]")
        
        print("  - Importing Webhooks...", end=" ")
        from api import webhooks
        print("[OK]")
        
    except ImportError as e:
        import traceback
        traceback.print_exc()
        print(f"[ERROR] Import Error: {e}")
        return

    # 2. Database
    print("  - Checking Database Connection...", end=" ")
    try:
        from database import engine
        from sqlalchemy import text
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        print("[OK]")
    except Exception as e:
        print(f"[ERROR] DB Error: {e}")
        
    # 3. Supervisor Instantiation
    print("  - Instantiating Supervisor...", end=" ")
    try:
        sup = Supervisor()
        print("[OK]")
    except Exception as e:
        print(f"[ERROR] Supervisor Error: {e}")

    # 4. Skill Instantiation
    print("  - Instantiating SetterSkill...", end=" ")
    try:
        skill = SetterSkill()
        tools = skill.get_tools()
        print(f"[OK] ({len(tools)} tools)")
    except Exception as e:
        print(f"[ERROR] SetterSkill Error: {e}")

    print("\n[SUCCESS] VoltAgent Native Stack Verification Complete!")

if __name__ == "__main__":
    asyncio.run(verify_stack())
