"""
Skills system for LiveKit AI Sales Agent

A skill-based architecture where capabilities are loaded dynamically from .skill.md files.
"""
from .base_skill import BaseSkill, Tool, ToolParameter, SkillState, SkillConfig, ToolType
from .skill_loader import SkillLoader, get_skill_loader
from .skill_registry import (
    SkillRegistry, get_registry, reset_registry, register_skill,
    unregister_skill, list_skills, execute_tool, get_skill, get_tool, get_all_tools
)
from .skill_engine import SkillEngine, get_engine, initialize_engine
from .builtin import GreetingSkill, QualificationSkill, ClosingSkill

__all__ = [
    # Base classes
    "BaseSkill",
    "Tool",
    "ToolParameter",
    "SkillState",
    "SkillConfig",
    "ToolType",
    # Loader
    "SkillLoader",
    "get_skill_loader",
    # Registry
    "SkillRegistry",
    "get_registry",
    "reset_registry",
    "register_skill",
    "unregister_skill",
    "list_skills",
    "execute_tool",
    "get_skill",
    "get_tool",
    "get_all_tools",
    # Engine
    "SkillEngine",
    "get_engine",
    "initialize_engine",
    # Built-in skills
    "GreetingSkill",
    "QualificationSkill",
    "ClosingSkill",
]