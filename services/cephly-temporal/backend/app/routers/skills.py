"""
Skills Router — API for managing agent skills.
"""

from fastapi import APIRouter, HTTPException, Depends
from typing import List, Dict, Any
from pydantic import BaseModel

from app.services.skill_loader import SkillLoader

router = APIRouter(
    prefix="/skills",
    tags=["Skills System"]
)


class SkillSchema(BaseModel):
    name: str
    description: str
    active: bool = True
    tool_count: int


@router.get("/", response_model=Dict[str, Any])
async def list_skills():
    """
    List all available skills (Observer capabilities).
    This allows the Frontend 'Skill Store' to display what the agent can do.
    """
    loader = SkillLoader()
    found_skills = []

    # Iterate the directory to find valid skill folders
    if loader.skills_dir.exists():
        for item in loader.skills_dir.iterdir():
            if item.is_dir() and not item.name.startswith("_"):
                try:
                    # Try loading it to get metadata
                    loaded = loader.load_skills([item.name])
                    if loaded:
                        skill = loaded[0]
                        found_skills.append({
                            "name": skill.name,
                            "description": skill.description,
                            "active": True,  # Default to true for now
                            "tool_count": len(skill.tools)
                        })
                except Exception as e:
                    print(f"Skipping broken skill {item.name}: {e}")

    return {
        "skills": found_skills,
        "count": len(found_skills)
    }


@router.post("/{skill_name}/toggle")
async def toggle_skill(skill_name: str, active: bool):
    """
    Enable/Disable a specific skill.
    (Stub for future DB persistence of enabled/disabled state)
    """
    return {"status": "success", "skill": skill_name, "active": active}


@router.get("/{skill_name}")
async def get_skill_details(skill_name: str):
    """
    Get detailed information about a specific skill.
    """
    loader = SkillLoader()
    skill = loader.load_skill(skill_name)

    if not skill:
        raise HTTPException(status_code=404, detail=f"Skill not found: {skill_name}")

    return {
        "name": skill.name,
        "description": skill.description,
        "version": skill.version,
        "tools": [
            {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters
            }
            for t in skill.tools
        ],
        "metadata": skill.metadata
    }
