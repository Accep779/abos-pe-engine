
import asyncio
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from agent.skills import get_engine, initialize_engine

async def verify_objection_skill():
    print("🔍 Initializing Skill Engine...")
    
    # Initialize engine
    # We are in backend/tests/verify_objection_skill.py
    # Root is ../../..
    project_root = Path(__file__).parent.parent.parent
    skills_dir = project_root / "agent" / "skills"
    
    engine = await initialize_engine(
        skills_dir=skills_dir
    )
    
    skill_name = "objection_box"
    print(f"\n🔍 Loading skill: {skill_name}...")
    
    # Force load the skill
    engine.load_all()
    skill = engine.registry.get_skill(skill_name)
    
    if not skill:
        print(f"❌ FAILED: Skill '{skill_name}' not found!")
        return

    print(f"✅ SUCCESS: Loaded {skill_name} v{skill.version}")
    
    # Get the system prompt
    prompt = skill.get_prompt()
    
    print("\n📜 VERIFYING PROMPT CONTENT FIDELITY:")
    print("="*60)
    
    # Check for key frameworks
    checks = [
        ("STRIP Method", "THE STRIP METHOD"),
        ("North Star Process", "THE NORTH STAR PROCESS"),
        ("5 Major Objections", "HANDLING THE 5 MAJOR OBJECTIONS"),
        ("Partner Objection Script", "I Need to Talk to My Partner"),
        ("Money Objection Script", "I Don't Have the Money"),
        ("Thinking Objection Script", "I Need to Think About It"),
        ("Time Objection Script", "I Don't Have Time"),
        ("Fear Objection Script", "I'm Scared"),
        ("What NOT to do", "WHAT NOT TO DO"),
        ("Leadership Philosophy", "Leadership"),
    ]
    
    all_passed = True
    for name, substring in checks:
        if substring in prompt:
            print(f"  ✅ FOUND: {name}")
        else:
            print(f"  ❌ MISSING: {name}")
            all_passed = False
            
    print("="*60)
    
    if all_passed:
        print("\n✨ VERDICT: Skill prompt contains ALL required high-fidelity frameworks.")
    else:
        print("\n⚠️ VERDICT: Skill prompt is missing some required sections.")
        
    print("\n--- ACTUAL PROMPT CONTENT ---")
    print(prompt)
    print("-----------------------------")

if __name__ == "__main__":
    asyncio.run(verify_objection_skill())
