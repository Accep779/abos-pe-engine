"""
Skill registry - manages loaded skills and their tools.

The registry handles:
- Skill registration and lookup
- Tool name collision resolution
- Dependency resolution
- Skill lifecycle management
"""
from typing import Dict, List, Optional, Any, Callable, Set
from collections import defaultdict
import logging
import re

from .base_skill import BaseSkill, Tool, SkillState, SkillConfig


logger = logging.getLogger(__name__)


class SkillRegistry:
    """Registry for managing loaded skills.

    Handles skill registration, tool lookup, and dependency resolution.
    Ensures unique tool names across skills with namespacing.

    Example:
        ```python
        registry = SkillRegistry()

        # Register skills
        registry.register(GreetingSkill())
        registry.register(QualificationSkill())

        # Lookup tools
        tools = registry.get_all_tools()
        tool = registry.get_tool("greeting.greet")

        # Execute
        result = registry.execute_tool("greeting.greet", {"name": "John"}, state)
        ```
    """

    def __init__(self):
        self._skills: Dict[str, BaseSkill] = {}
        self._tools: Dict[str, Tool] = {}
        self._skill_tools: Dict[str, Set[str]] = defaultdict(set)
        self._namespace_separator = "."

    def _get_namespaced_name(self, skill_name: str, tool_name: str) -> str:
        """Get the full namespaced tool name."""
        return f"{skill_name}{self._namespace_separator}{tool_name}"

    def _parse_namespaced_name(self, full_name: str) -> tuple[str, str]:
        """Parse a namespaced tool name into (skill_name, tool_name).

        If no namespace separator found, assumes tool_name only.
        """
        parts = full_name.split(self._namespace_separator, 1)
        if len(parts) == 2:
            return parts[0], parts[1]
        return "", parts[0]

    def register(self, skill: BaseSkill) -> None:
        """Register a skill with the registry.

        Args:
            skill: The skill instance to register

        Raises:
            ValueError: If skill is already registered
        """
        if skill.name in self._skills:
            raise ValueError(f"Skill '{skill.name}' is already registered")

        # Get tools from skill
        tools = skill.get_tools()

        # Register each tool with namespacing
        for tool in tools:
            namespaced_name = self._get_namespaced_name(skill.name, tool.name)

            if namespaced_name in self._tools:
                logger.warning(
                    f"Tool '{namespaced_name}' is already registered. "
                    f"Overwriting with version from '{skill.name}'"
                )

            self._tools[namespaced_name] = tool
            self._skill_tools[skill.name].add(namespaced_name)

        # Store skill
        self._skills[skill.name] = skill

        # Call lifecycle hook
        skill.on_load()
        skill._register_tools()

        logger.info(f"Registered skill '{skill.name}' v{skill.version} with {len(tools)} tool(s)")

    def unregister(self, skill_name: str) -> bool:
        """Unregister a skill.

        Args:
            skill_name: Name of the skill to unregister

        Returns:
            True if skill was unregistered, False if not found
        """
        if skill_name not in self._skills:
            return False

        skill = self._skills[skill_name]

        # Remove all tools for this skill
        for namespaced_name in self._skill_tools[skill_name]:
            if namespaced_name in self._tools:
                del self._tools[namespaced_name]

        # Clean up
        del self._skill_tools[skill_name]
        del self._skills[skill_name]

        # Call lifecycle hook
        skill.on_unload()

        logger.info(f"Unregistered skill '{skill_name}'")
        return True

    def get_skill(self, skill_name: str) -> Optional[BaseSkill]:
        """Get a registered skill by name.

        Args:
            skill_name: Name of the skill

        Returns:
            Skill instance or None if not found
        """
        return self._skills.get(skill_name)

    def list_skills(self) -> List[str]:
        """List all registered skill names."""
        return list(self._skills.keys())

    def get_all_skills(self) -> Dict[str, BaseSkill]:
        """Get all registered skills."""
        return dict(self._skills)

    def has_skill(self, skill_name: str) -> bool:
        """Check if a skill is registered."""
        return skill_name in self._skills

    def get_tool(self, tool_name: str) -> Optional[Tool]:
        """Get a tool by its namespaced name.

        Args:
            tool_name: Full namespaced tool name (skill.tool) or just tool name

        Returns:
            Tool or None if not found
        """
        # Try direct lookup first
        if tool_name in self._tools:
            return self._tools[tool_name]

        # Try to find by short name (non-namespaced)
        for full_name, tool in self._tools.items():
            _, short_name = self._parse_namespaced_name(full_name)
            if short_name == tool_name:
                return tool

        return None

    def get_skill_for_tool(self, tool_name: str) -> Optional[BaseSkill]:
        """Get the skill that provides a given tool.

        Args:
            tool_name: Full or short tool name

        Returns:
            Skill instance or None
        """
        # If full namespaced name
        if tool_name in self._tools:
            skill_name, _ = self._parse_namespaced_name(tool_name)
            return self._skills.get(skill_name)

        # Search by short name
        for full_name in self._tools.keys():
            skill_name, short_name = self._parse_namespaced_name(full_name)
            if short_name == tool_name:
                return self._skills.get(skill_name)

        return None

    def get_all_tools(self) -> List[Tool]:
        """Get all registered tools."""
        return list(self._tools.values())

    def get_skill_tools(self, skill_name: str) -> List[Tool]:
        """Get all tools for a specific skill."""
        if skill_name not in self._skill_tools:
            return []

        return [
            self._tools[name]
            for name in self._skill_tools[skill_name]
            if name in self._tools
        ]

    def _scrub_params(self, params: Any) -> Any:
        """Scrub potential PII from parameters before execution.
        
        Handles strings, dicts, and lists recursively.
        """
        email_pattern = re.compile(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+')
        phone_pattern = re.compile(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b')
        
        if isinstance(params, str):
            params = email_pattern.sub("[EMAIL]", params)
            params = phone_pattern.sub("[PHONE]", params)
            return params
        elif isinstance(params, list):
            return [self._scrub_params(item) for item in params]
        elif isinstance(params, dict):
            return {k: self._scrub_params(v) for k, v in params.items()}
        
        return params

    async def execute_tool(self, tool_name: str, params: Dict[str, Any], state: SkillState) -> Any:
        """Execute a tool by name with safety guardrails."""
        # Find the tool
        tool = self.get_tool(tool_name)
        if not tool:
            raise ValueError(f"Tool '{tool_name}' not found")

        # Find the owning skill
        skill = self.get_skill_for_tool(tool_name)
        if not skill:
            raise ValueError(f"No skill found for tool '{tool_name}'")

        # [GUARDRAIL 1]: Parameter Scrubbing (PII Leakage Prevention)
        safe_params = self._scrub_params(params)
        logger.debug(f"Safely executing tool '{tool_name}' with scrubbed params.")

        # [GUARDRAIL 2]: State Validation
        is_valid, missing = skill.validate_state(state)
        if not is_valid:
            raise ValueError(
                f"Skill '{skill.name}' missing required state: {', '.join(missing)}"
            )

        # Execute
        try:
            # Get short name for execution
            _, short_name = self._parse_namespaced_name(
                next(k for k in self._tools.keys() if self._tools[k] == tool)
            )
            return await skill.execute_tool(short_name, safe_params, state)
        except Exception as e:
            logger.error(f"Tool execution failed for '{tool_name}': {e}")
            raise

    def resolve_dependencies(self, skill_configs: Dict[str, SkillConfig]) -> List[str]:
        """Resolve skill loading order based on dependencies.

        Uses topological sort to ensure dependencies are loaded first.

        Args:
            skill_configs: Dict mapping skill names to their configs

        Returns:
            Ordered list of skill names to load

        Raises:
            ValueError: If circular dependencies detected
        """
        # Build dependency graph
        graph = defaultdict(set)
        all_skills = set(skill_configs.keys())

        for name, config in skill_configs.items():
            for dep in config.dependencies:
                if dep in all_skills:
                    graph[name].add(dep)

        # Topological sort (Kahn's algorithm)
        # Calculate in-degree: number of dependencies each skill has
        in_degree = {name: 0 for name in all_skills}
        for name, config in skill_configs.items():
            # Count dependencies that exist in our skill set
            in_degree[name] = len([d for d in config.dependencies if d in all_skills])

        # Find all with no dependencies (in_degree == 0)
        queue = [name for name, degree in in_degree.items() if degree == 0]
        result = []

        while queue:
            # Sort for deterministic ordering
            queue.sort()
            node = queue.pop(0)
            result.append(node)

            # Remove from graph
            for neighbor in list(graph.keys()):
                if node in graph[neighbor]:
                    graph[neighbor].remove(node)
                    in_degree[neighbor] -= 1
                    if in_degree[neighbor] == 0:
                        queue.append(neighbor)

        if len(result) != len(all_skills):
            # Find circular dependencies
            remaining = all_skills - set(result)
            raise ValueError(f"Circular dependencies detected in: {remaining}")

        return result

    def to_dict(self) -> Dict[str, Any]:
        """Serialize registry state to dict."""
        return {
            "skills": {
                name: skill.to_dict()
                for name, skill in self._skills.items()
            },
            "tools": {
                name: {
                    "name": tool.name,
                    "description": tool.description,
                    "type": tool.tool_type.value,
                    "skill": self._parse_namespaced_name(name)[0]
                }
                for name, tool in self._tools.items()
            }
        }


# Global registry instance
_registry: Optional[SkillRegistry] = None


def get_registry() -> SkillRegistry:
    """Get or create the global skill registry."""
    global _registry
    if _registry is None:
        _registry = SkillRegistry()
    return _registry


def reset_registry() -> None:
    """Reset the global registry (useful for testing)."""
    global _registry
    _registry = None


# Convenience functions for working with the global registry

def register_skill(skill: BaseSkill) -> None:
    """Register a skill with the global registry."""
    get_registry().register(skill)


def unregister_skill(skill_name: str) -> bool:
    """Unregister a skill from the global registry."""
    return get_registry().unregister(skill_name)


def get_skill(skill_name: str) -> Optional[BaseSkill]:
    """Get a skill from the global registry."""
    return get_registry().get_skill(skill_name)


def list_skills() -> List[str]:
    """List all skills in the global registry."""
    return get_registry().list_skills()


async def execute_tool(tool_name: str, params: Dict[str, Any], state: SkillState) -> Any:
    """Execute a tool from the global registry."""
    return await get_registry().execute_tool(tool_name, params, state)


def get_all_tools() -> List[Tool]:
    """Get all tools from the global registry."""
    return get_registry().get_all_tools()


def get_tool(tool_name: str) -> Optional[Tool]:
    """Get a tool from the global registry."""
    return get_registry().get_tool(tool_name)
