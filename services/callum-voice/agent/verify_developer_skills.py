import asyncio
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from agent.skills import get_engine, initialize_engine

async def verify_developer_skills():
    print("Initializing Skill Engine...")
    
    # Define paths
    user_home = Path.home()
    gemini_skills_dir = user_home / ".gemini" / "skills"
    
    if not gemini_skills_dir.exists():
        print(f"ERROR: Developer skills directory not found at {gemini_skills_dir}")
        return

    # Initialize engine with the extra directory
    engine = await initialize_engine(
        skills_dir=Path(__file__).parent.parent / "skills",
        extra_skills_dirs=[gemini_skills_dir]
    )
    
    # Load developer skills
    print("\nLoading developer skills...")
    skills_to_test = ["frontend-developer", "backend-developer", "fullstack-developer"]
    
    for skill_name in skills_to_test:
        skill = engine.load_skill(skill_name)
        if skill:
            print(f"SUCCESS: Loaded {skill_name} v{skill.version}")
            tools = skill.get_tools()
            tool_names = [t.name for t in tools]
            print(f"  Tools registered: {', '.join(tool_names)}")
            
            # Verify specific tools exist
            expected_tools = ["Read", "Write", "Bash"]
            for et in expected_tools:
                if et not in tool_names:
                    print(f"  WARNING: Expected tool '{et}' missing from {skill_name}")
        else:
            print(f"FAILED: Could not load {skill_name}")

    print("\nVerification Complete.")

if __name__ == "__main__":
    asyncio.run(verify_developer_skills())
