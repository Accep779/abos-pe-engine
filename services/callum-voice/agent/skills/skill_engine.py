"""
Skill engine - main orchestrator for the skill system.

The skill engine:
- Loads skills from files
- Manages skill lifecycle
- Provides hot-reload in development
- Integrates with the voice assistant
"""
from pathlib import Path
from typing import Dict, List, Optional, Any, Type, Callable
import logging
import asyncio
import os

from .base_skill import BaseSkill, SkillConfig, SkillState, Tool
from .skill_loader import SkillLoader, get_skill_loader
from .skill_registry import SkillRegistry, get_registry


logger = logging.getLogger(__name__)


class SkillEngine:
    """Main engine for the skill-based architecture.

    The skill engine is the central coordinator that:
    - Loads skills from .skill.md files
    - Registers skills with the registry
    - Manages skill state
    - Provides hot-reload functionality
    - Exposes skills to the voice assistant

    Example:
        ```python
        engine = SkillEngine()

        # Load all skills from directory
        await engine.load_all()

        # Or load specific skill
        await engine.load_skill("greeting")

        # Use in voice assistant
        tools = engine.get_openai_tools()
        ```
    """

    def __init__(
        self,
        skills_dir: Optional[Path] = None,
        extra_skills_dirs: Optional[List[Path]] = None,
        registry: Optional[SkillRegistry] = None,
        loader: Optional[SkillLoader] = None,
        hot_reload: bool = False
    ):
        self.skills_dir = skills_dir or Path(__file__).parent.parent.parent / "skills"
        
        # Build list of search paths
        self.search_paths = [self.skills_dir]
        if extra_skills_dirs:
            self.search_paths.extend(extra_skills_dirs)
            
        self.registry = registry or get_registry()
        self.loader = loader or get_skill_loader(search_paths=self.search_paths)
        self.hot_reload = hot_reload and os.getenv("ENV", "development") == "development"

        self._loaded_configs: Dict[str, SkillConfig] = {}
        self._skill_classes: Dict[str, Type[BaseSkill]] = {}
        self._state: Dict[str, Any] = {}
        self._reload_task: Optional[asyncio.Task] = None

    async def initialize(self) -> None:
        """Initialize the skill engine.

        Validates the skills directory and starts hot-reload if enabled.
        """
        # Create directories if they don't exist
        for path in self.search_paths:
            if not path.exists():
                # Only create the main skills dir, not extra ones (unless we really want to?)
                # For user dirs, maybe better to warn if missing?
                if path == self.skills_dir:
                    logger.warning(f"Skills directory not found: {path}")
                    path.mkdir(parents=True, exist_ok=True)
                    logger.info(f"Created skills directory: {path}")
                else:
                    logger.info(f"Extra skills directory not found (skipping): {path}")

        if self.hot_reload:
            self._reload_task = asyncio.create_task(self._hot_reload_loop())
            logger.info("Hot-reload enabled for skills")

    async def shutdown(self) -> None:
        """Shutdown the skill engine.

        Unloads all skills and stops hot-reload.
        """
        if self._reload_task:
            self._reload_task.cancel()
            try:
                await self._reload_task
            except asyncio.CancelledError:
                pass

        # Unload all skills
        for skill_name in list(self.registry.list_skills()):
            self.unload_skill(skill_name)

        logger.info("Skill engine shutdown complete")

    def register_skill_class(self, name: str, skill_class: Type[BaseSkill]) -> None:
        """Register a Python skill class.

        This allows built-in skills to be registered alongside file-based skills.

        Args:
            name: Skill identifier
            skill_class: The skill class (must inherit from BaseSkill)
        """
        if not issubclass(skill_class, BaseSkill):
            raise ValueError(f"Skill class must inherit from BaseSkill")
        self._skill_classes[name] = skill_class

    def load_skill(self, skill_name: str) -> Optional[BaseSkill]:
        """Load a single skill by name.

        Tries to load from file first, then from registered classes.

        Args:
            skill_name: Name of the skill to load

        Returns:
            Loaded skill instance or None if failed
        """
    def load_skill(self, skill_name: str) -> Optional[BaseSkill]:
        """Load a single skill by name.

        Tries to load from file first, then from registered classes.

        Args:
            skill_name: Name of the skill to load

        Returns:
            Loaded skill instance or None if failed
        """
        # Check if already loaded
        if self.registry.has_skill(skill_name):
            logger.debug(f"Skill '{skill_name}' is already loaded")
            return self.registry.get_skill(skill_name)

        # Try to load from file via loader (searches all paths)
        if self.loader.find_skill_file(skill_name):
            return self._load_from_file(skill_name)

        # Try to load from registered class
        if skill_name in self._skill_classes:
            return self._load_from_class(skill_name)

        logger.error(f"Skill '{skill_name}' not found in files or classes")
        return None

    def _load_from_file(self, skill_name: str) -> Optional[BaseSkill]:
        """Load a skill from a .skill.md file."""
        try:
            # Parse the skill file
            parsed = self.loader.load(skill_name)
            config = parsed.config

            # Validate
            is_valid, errors = self.loader.validate(skill_name)
            if not is_valid:
                logger.error(f"Skill '{skill_name}' validation failed: {errors}")
                return None

            # Store config for dependency resolution
            self._loaded_configs[skill_name] = config

            # Check if we have a registered class for this skill type
            if skill_name in self._skill_classes:
                skill_class = self._skill_classes[skill_name]
                skill = skill_class(config=config)
            else:
                # Create a generic skill from file
                skill = self._create_generic_skill(config, parsed)

            # Register with registry
            self.registry.register(skill)

            logger.info(f"Loaded skill '{skill_name}' from file")
            return skill

        except Exception as e:
            logger.error(f"Failed to load skill '{skill_name}': {e}")
            return None

    def _load_from_class(self, skill_name: str) -> Optional[BaseSkill]:
        """Load a skill from a registered class."""
        try:
            skill_class = self._skill_classes[skill_name]
            skill = skill_class()

            self.registry.register(skill)

            logger.info(f"Loaded skill '{skill_name}' from class")
            return skill

        except Exception as e:
            logger.error(f"Failed to load skill '{skill_name}' from class: {e}")
            return None

    def _create_generic_skill(
        self,
        config: SkillConfig,
        parsed: "ParsedSkill"
    ) -> BaseSkill:
        """Create a generic skill from file configuration."""
        from .base_skill import BaseSkill, Tool
        from .system_tools import get_system_tools

        class GenericSkill(BaseSkill):
            """Auto-generated skill from file."""

            def __init__(self, config: SkillConfig, parsed: "ParsedSkill"):
                super().__init__(config.name, config.version, config)
                self._parsed = parsed
                self._prompt_template = parsed.prompt_template
                self._state = {} # Local state if not persistent

            def get_tools(self) -> List[Tool]:
                # Map tools from frontmatter (e.g., 'Read', 'Write') to system tool handlers
                if not self.config.tools:
                    return []
                
                system_tools = {t.name: t for t in get_system_tools()}
                mapped_tools = []
                for tool_name in self.config.tools:
                    if tool_name in system_tools:
                        mapped_tools.append(system_tools[tool_name])
                    else:
                        logger.warning(f"System tool '{tool_name}' not found for skill '{self.name}'")
                
                return mapped_tools

            def get_prompt(self) -> Optional[str]:
                if self._prompt_template:
                    # In GenericSkill, we might not have complex state rendering yet
                    # but we provide the raw template as a prompt addition.
                    return f"### Skill: {self.name}\n{self._prompt_template}"
                return None

        return GenericSkill(config, parsed)

    def load_all(self) -> Dict[str, BaseSkill]:
        """Load all available skills.

        Resolves dependencies and loads in correct order.

        Returns:
            Dict mapping skill names to loaded instances
        """
        # Get all skill configs
        skill_names = self.loader.list_skills()
        configs = {}

        for name in skill_names:
            try:
                parsed = self.loader.load(name)
                configs[name] = parsed.config
            except Exception as e:
                logger.error(f"Failed to parse skill '{name}': {e}")

        # Add registered class-based skills
        for name in self._skill_classes.keys():
            if name not in configs:
                # Create a dummy config for class-based skills
                configs[name] = SkillConfig(
                    name=name,
                    version="1.0.0",
                    description=f"Built-in skill: {name}"
                )

        # Resolve dependencies
        try:
            load_order = self.registry.resolve_dependencies(configs)
        except ValueError as e:
            logger.error(f"Dependency resolution failed: {e}")
            # Fallback to alphabetical
            load_order = sorted(configs.keys())

        # Load in order
        loaded = {}
        for name in load_order:
            skill = self.load_skill(name)
            if skill:
                loaded[name] = skill

        logger.info(f"Loaded {len(loaded)} skill(s)")
        return loaded

    def unload_skill(self, skill_name: str) -> bool:
        """Unload a skill.

        Args:
            skill_name: Name of the skill to unload

        Returns:
            True if unloaded, False if not found
        """
        # Remove from configs
        if skill_name in self._loaded_configs:
            del self._loaded_configs[skill_name]

        # Unregister from registry
        return self.registry.unregister(skill_name)

    def reload_skill(self, skill_name: str) -> Optional[BaseSkill]:
        """Reload a skill (hot-reload).

        Args:
            skill_name: Name of the skill to reload

        Returns:
            Reloaded skill instance or None
        """
        # Force reload from disk
        self.loader.reload(skill_name)

        # Unload if loaded
        if self.registry.has_skill(skill_name):
            self.unload_skill(skill_name)

        # Reload
        return self.load_skill(skill_name)

    async def _hot_reload_loop(self) -> None:
        """Background task for hot-reloading skills."""
        while True:
            try:
                await asyncio.sleep(5)  # Check every 5 seconds

                # Check each loaded skill for changes
                for skill_name in self.registry.list_skills():
                    try:
                        parsed = self.loader.load(skill_name)
                        if parsed.mtime > self._loaded_configs.get(skill_name, parsed).mtime:
                            logger.info(f"Skill '{skill_name}' changed, reloading...")
                            self.reload_skill(skill_name)
                    except Exception as e:
                        logger.error(f"Hot-reload check failed for '{skill_name}': {e}")

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Hot-reload loop error: {e}")

    def create_state(
        self,
        skill_name: str,
        execution_id: str,
        initial_data: Optional[Dict[str, Any]] = None
    ) -> SkillState:
        """Create a new skill state.

        Args:
            skill_name: Name of the skill
            execution_id: Unique execution identifier
            initial_data: Initial state data

        Returns:
            New SkillState instance
        """
        return SkillState(
            skill_name=skill_name,
            execution_id=execution_id,
            data=initial_data or {}
        )

    def get_openai_tools(self) -> List[Dict[str, Any]]:
        """Get all tools formatted for OpenAI function calling.

        Returns:
            List of OpenAI function schemas
        """
        return [
            tool.to_openai_schema()
            for tool in self.registry.get_all_tools()
        ]

    def get_system_prompts(self) -> List[str]:
        """Get all system prompt additions from loaded skills.

        Returns:
            List of prompt strings
        """
        prompts = []
        for skill_name in self.registry.list_skills():
            skill = self.registry.get_skill(skill_name)
            if skill:
                prompt = skill.get_prompt()
                if prompt:
                    prompts.append(prompt)
        return prompts

    def get_skill_info(self) -> List[Dict[str, Any]]:
        """Get information about all loaded skills.

        Returns:
            List of skill info dicts
        """
        return [
            skill.to_dict()
            for skill in self.registry.get_all_skills().values()
        ]

    def to_dict(self) -> Dict[str, Any]:
        """Serialize engine state to dict."""
        return {
            "skills_dir": str(self.skills_dir),
            "hot_reload": self.hot_reload,
            "loaded_skills": self.get_skill_info(),
            "registry": self.registry.to_dict()
        }


# Global engine instance
_engine: Optional[SkillEngine] = None


def get_engine(
    skills_dir: Optional[Path] = None,
    extra_skills_dirs: Optional[List[Path]] = None,
    hot_reload: bool = False
) -> SkillEngine:
    """Get or create the global skill engine."""
    global _engine
    if _engine is None:
        _engine = SkillEngine(
            skills_dir=skills_dir, 
            extra_skills_dirs=extra_skills_dirs, 
            hot_reload=hot_reload
        )
    return _engine


async def initialize_engine(**kwargs) -> SkillEngine:
    """Initialize and return the global skill engine."""
    engine = get_engine(**kwargs)
    await engine.initialize()
    return engine
