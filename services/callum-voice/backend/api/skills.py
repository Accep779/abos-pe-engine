#!/usr/bin/env python3
"""
Skills API routes for skill management

Provides endpoints for:
- Listing loaded skills
- Loading/unloading skills dynamically
- Hot-reloading skills in development
- Viewing skill details and tools
"""
import sys
from pathlib import Path
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, status, Depends, BackgroundTasks

# Add agent module to path for skill engine access
agent_path = Path(__file__).parent.parent.parent / "agent"
if str(agent_path) not in sys.path:
    sys.path.insert(0, str(agent_path))

from skills.skill_engine import get_engine, SkillEngine
from skills.skill_registry import get_registry, SkillRegistry
from skills.skill_loader import get_skill_loader, SkillLoader
from dependencies.tenant import require_admin  # Only admins can manage skills

router = APIRouter()


# ============= Request/Response Models =============

class SkillInfoResponse(BaseModel):
    """Basic skill information."""
    name: str
    version: str
    description: str
    author: Optional[str] = None
    dependencies: List[str] = []
    triggers: List[str] = []
    excels_in: Optional[str] = None
    ideal_customer: Optional[str] = None
    category: Optional[str] = None
    has_prompt_template: bool = False
    tool_count: int = 0
    loaded: bool = True


class SkillDetailResponse(BaseModel):
    """Detailed skill information including tools and state."""
    name: str
    version: str
    description: str
    author: Optional[str] = None
    dependencies: List[str] = []
    triggers: List[str] = []
    requires_state: List[str] = []
    produces_state: List[str] = []
    permissions: List[str] = []
    excels_in: Optional[str] = None
    ideal_customer: Optional[str] = None
    category: Optional[str] = None
    config: Dict[str, Any] = {}
    tools: List[Dict[str, Any]] = []
    prompt_template: Optional[str] = None
    file_path: Optional[str] = None


class SkillLoadRequest(BaseModel):
    """Request to load a skill."""
    skill_name: str
    hot_reload: bool = False


class SkillUnloadRequest(BaseModel):
    """Request to unload a skill."""
    skill_name: str


class SkillReloadRequest(BaseModel):
    """Request to reload a skill."""
    skill_name: str


class SkillOperationResponse(BaseModel):
    """Response from a skill operation."""
    success: bool
    message: str
    skill_name: str
    error: Optional[str] = None


class SkillsListResponse(BaseModel):
    """Response with list of skills."""
    skills: List[SkillInfoResponse]
    total_loaded: int
    total_available: int


class AvailableSkillResponse(BaseModel):
    """Available skill that can be loaded."""
    name: str
    file_exists: bool
    valid: bool
    errors: List[str] = []
    description: Optional[str] = None
    version: Optional[str] = None
    category: Optional[str] = None
    excels_in: Optional[str] = None
    ideal_customer: Optional[str] = None


# ============= Dependencies =============

def get_skill_engine() -> SkillEngine:
    """Get the skill engine instance.

    Note: In production, this would be initialized at startup and stored in app state.
    For now, we get the global instance.
    """
    return get_engine()


def get_skill_registry() -> SkillRegistry:
    """Get the skill registry instance."""
    return get_registry()


def get_loader() -> SkillLoader:
    """Get the skill loader instance."""
    return get_skill_loader()


# ============= API Endpoints =============

@router.get("", response_model=SkillsListResponse)
async def list_skills(
    registry: SkillRegistry = Depends(get_skill_registry),
    loader: SkillLoader = Depends(get_loader)
):
    """List all loaded skills and available skills.

    Returns both currently loaded skills and all available skill files.
    """
    # Get loaded skills
    loaded_skill_names = registry.list_skills()
    skills = []

    for skill_name in loaded_skill_names:
        skill = registry.get_skill(skill_name)
        if skill:
            tools = registry.get_skill_tools(skill_name)
            skills.append(SkillInfoResponse(
                name=skill.name,
                version=skill.version,
                description=skill.description,
                author=getattr(skill.config, 'author', None),
                dependencies=list(getattr(skill.config, 'dependencies', [])),
                triggers=list(getattr(skill.config, 'triggers', [])),
                excels_in=getattr(skill.config, 'excels_in', None),
                ideal_customer=getattr(skill.config, 'ideal_customer', None),
                category=getattr(skill.config, 'category', None),
                has_prompt_template=skill.get_prompt() is not None,
                tool_count=len(tools),
                loaded=True
            ))

    # Get available skills (files that exist but may not be loaded)
    available_skills = loader.list_skills()

    return SkillsListResponse(
        skills=skills,
        total_loaded=len(skills),
        total_available=len(available_skills)
    )


@router.get("/available", response_model=List[AvailableSkillResponse])
async def list_available_skills(
    loader: SkillLoader = Depends(get_loader)
):
    """List all available skill files that can be loaded.

    Includes validation status for each skill file.
    """
    available = loader.list_skills()
    result = []

    for skill_name in available:
        # Check if file exists
        file_path = loader.skills_dir / f"{skill_name}.skill.md"
        file_exists = file_path.exists()

        # Validate the skill
        is_valid, errors = loader.validate(skill_name)

        # Get basic info for available skills
        try:
            parsed = loader.load(skill_name)
            config = parsed.config
            description = config.description
            version = config.version
            category = config.category
            excels_in = config.excels_in
            ideal_customer = config.ideal_customer
        except:
            description = "Error loading skill info"
            version = None
            category = None
            excels_in = None
            ideal_customer = None

        result.append(AvailableSkillResponse(
            name=skill_name,
            file_exists=file_exists,
            valid=is_valid,
            errors=errors,
            description=description,
            version=version,
            category=category,
            excels_in=excels_in,
            ideal_customer=ideal_customer
        ))

    return result


@router.get("/{skill_name}", response_model=SkillDetailResponse)
async def get_skill(
    skill_name: str,
    registry: SkillRegistry = Depends(get_skill_registry),
    loader: SkillLoader = Depends(get_loader)
):
    """Get detailed information about a specific skill.

    Includes tools, state requirements, and configuration.
    """
    # First try to get from loaded skills
    skill = registry.get_skill(skill_name)

    if skill:
        # Get tools in detail
        tools = registry.get_skill_tools(skill_name)
        tool_list = []
        for tool in tools:
            tool_dict = {
                "name": tool.name,
                "description": tool.description,
                "type": tool.tool_type.value if hasattr(tool.tool_type, 'value') else str(tool.tool_type),
            }
            # Add schema if available
            if hasattr(tool, 'to_openai_schema'):
                try:
                    tool_dict['schema'] = tool.to_openai_schema()
                except:
                    pass
            tool_list.append(tool_dict)

        return SkillDetailResponse(
            name=skill.name,
            version=skill.version,
            description=skill.description,
            author=getattr(skill.config, 'author', None),
            dependencies=list(getattr(skill.config, 'dependencies', [])),
            triggers=list(getattr(skill.config, 'triggers', [])),
            requires_state=list(getattr(skill.config, 'requires_state', [])),
            produces_state=list(getattr(skill.config, 'produces_state', [])),
            permissions=list(getattr(skill.config, 'permissions', [])),
            excels_in=getattr(skill.config, 'excels_in', None),
            ideal_customer=getattr(skill.config, 'ideal_customer', None),
            category=getattr(skill.config, 'category', None),
            config=dict(getattr(skill.config, 'config', {})),
            tools=tool_list,
            prompt_template=skill.get_prompt(),
            file_path=str(skill.config.file_path) if hasattr(skill.config, 'file_path') else None
        )

    # Try to get from file (not loaded)
    try:
        parsed = loader.load(skill_name)
        config = parsed.config

        return SkillDetailResponse(
            name=config.name,
            version=config.version,
            description=config.description,
            author=config.author,
            dependencies=list(config.dependencies),
            triggers=list(config.triggers),
            requires_state=list(config.requires_state),
            produces_state=list(config.produces_state),
            permissions=list(config.permissions),
            excels_in=config.excels_in,
            ideal_customer=config.ideal_customer,
            category=config.category,
            config=dict(config.config),
            tools=[],  # Not loaded, so no tools available
            prompt_template=parsed.prompt_template,
            file_path=str(parsed.file_path) if parsed.file_path else None
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Skill '{skill_name}' not found"
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error loading skill: {str(e)}"
        )


@router.post("/load", response_model=SkillOperationResponse)
async def load_skill(
    request: SkillLoadRequest,
    engine: SkillEngine = Depends(get_skill_engine),
    registry: SkillRegistry = Depends(get_skill_registry),
    user: Any = Depends(require_admin)  # Admin only
):
    """Load a skill by name.

    Loads a skill from file or registered class into the skill registry.
    Requires admin privileges.
    """
    # Check if already loaded
    if registry.has_skill(request.skill_name):
        return SkillOperationResponse(
            success=True,
            message=f"Skill '{request.skill_name}' is already loaded",
            skill_name=request.skill_name
        )

    try:
        # Load the skill
        skill = engine.load_skill(request.skill_name)

        if skill:
            return SkillOperationResponse(
                success=True,
                message=f"Successfully loaded skill '{request.skill_name}' v{skill.version}",
                skill_name=request.skill_name
            )
        else:
            return SkillOperationResponse(
                success=False,
                message=f"Failed to load skill '{request.skill_name}'",
                skill_name=request.skill_name,
                error="Skill not found or invalid"
            )

    except Exception as e:
        return SkillOperationResponse(
            success=False,
            message=f"Error loading skill '{request.skill_name}'",
            skill_name=request.skill_name,
            error=str(e)
        )


@router.post("/unload", response_model=SkillOperationResponse)
async def unload_skill(
    request: SkillUnloadRequest,
    engine: SkillEngine = Depends(get_skill_engine),
    registry: SkillRegistry = Depends(get_skill_registry),
    user: Any = Depends(require_admin)  # Admin only
):
    """Unload a skill by name.

    Removes a skill from the skill registry.
    Requires admin privileges.
    """
    # Check if loaded
    if not registry.has_skill(request.skill_name):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Skill '{request.skill_name}' is not loaded"
        )

    try:
        # Unload the skill
        success = engine.unload_skill(request.skill_name)

        if success:
            return SkillOperationResponse(
                success=True,
                message=f"Successfully unloaded skill '{request.skill_name}'",
                skill_name=request.skill_name
            )
        else:
            return SkillOperationResponse(
                success=False,
                message=f"Failed to unload skill '{request.skill_name}'",
                skill_name=request.skill_name,
                error="Unknown error"
            )

    except Exception as e:
        return SkillOperationResponse(
            success=False,
            message=f"Error unloading skill '{request.skill_name}'",
            skill_name=request.skill_name,
            error=str(e)
        )


@router.post("/reload", response_model=SkillOperationResponse)
async def reload_skill(
    request: SkillReloadRequest,
    engine: SkillEngine = Depends(get_skill_engine),
    registry: SkillRegistry = Depends(get_skill_registry),
    user: Any = Depends(require_admin)  # Admin only
):
    """Reload a skill by name (hot-reload).

    Unloads and re-loads a skill from disk, picking up any changes.
    Useful for development. Requires admin privileges.
    """
    try:
        # Check if currently loaded
        was_loaded = registry.has_skill(request.skill_name)

        # Reload the skill
        skill = engine.reload_skill(request.skill_name)

        if skill:
            action = "reloaded" if was_loaded else "loaded"
            return SkillOperationResponse(
                success=True,
                message=f"Successfully {action} skill '{request.skill_name}' v{skill.version}",
                skill_name=request.skill_name
            )
        else:
            return SkillOperationResponse(
                success=False,
                message=f"Failed to reload skill '{request.skill_name}'",
                skill_name=request.skill_name,
                error="Skill not found or invalid"
            )

    except Exception as e:
        return SkillOperationResponse(
            success=False,
            message=f"Error reloading skill '{request.skill_name}'",
            skill_name=request.skill_name,
            error=str(e)
        )


@router.post("/reload-all", response_model=Dict[str, Any])
async def reload_all_skills(
    engine: SkillEngine = Depends(get_skill_engine),
    user: Any = Depends(require_admin)  # Admin only
):
    """Reload all available skills.

    Useful for development or when adding new skill files.
    Requires admin privileges.
    """
    try:
        # Unload all current skills
        current_skills = list(engine.registry.list_skills())
        for skill_name in current_skills:
            engine.unload_skill(skill_name)

        # Load all available skills
        loaded = engine.load_all()

        return {
            "success": True,
            "message": f"Reloaded {len(loaded)} skill(s)",
            "previously_loaded": len(current_skills),
            "now_loaded": len(loaded),
            "loaded_skills": list(loaded.keys())
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error reloading all skills: {str(e)}"
        )


@router.get("/{skill_name}/tools", response_model=List[Dict[str, Any]])
async def get_skill_tools(
    skill_name: str,
    registry: SkillRegistry = Depends(get_skill_registry)
):
    """Get all tools for a specific skill.

    Returns detailed information about each tool including schemas.
    """
    if not registry.has_skill(skill_name):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Skill '{skill_name}' is not loaded"
        )

    tools = registry.get_skill_tools(skill_name)
    result = []

    for tool in tools:
        tool_info = {
            "name": tool.name,
            "description": tool.description,
            "type": tool.tool_type.value if hasattr(tool.tool_type, 'value') else str(tool.tool_type),
        }

        # Add schema if available
        if hasattr(tool, 'to_openai_schema'):
            try:
                tool_info['schema'] = tool.to_openai_schema()
            except:
                pass

        # Add parameters if available
        if hasattr(tool, 'parameters'):
            tool_info['parameters'] = tool.parameters

        result.append(tool_info)

    return result


@router.get("/{skill_name}/state-schema", response_model=Dict[str, Any])
async def get_skill_state_schema(
    skill_name: str,
    registry: SkillRegistry = Depends(get_skill_registry)
):
    """Get the state schema for a skill.

    Shows what state fields the skill requires and produces.
    """
    if not registry.has_skill(skill_name):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Skill '{skill_name}' is not loaded"
        )

    skill = registry.get_skill(skill_name)
    config = skill.config

    return {
        "skill_name": skill_name,
        "requires_state": list(getattr(config, 'requires_state', [])),
        "produces_state": list(getattr(config, 'produces_state', [])),
        "state_class": skill.state_class.__name__ if hasattr(skill, 'state_class') else None
    }
