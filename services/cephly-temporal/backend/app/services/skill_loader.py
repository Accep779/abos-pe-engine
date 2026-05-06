"""
SkillLoader — Dynamically loads agent skills from the skills directory.

Skills are organized in folders under app/skills/
Each skill has a manifest.yaml and optional Python modules.
"""

import yaml
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class SkillTool:
    """A tool provided by a skill."""
    name: str
    description: str
    parameters: Dict[str, Any]


@dataclass
class Skill:
    """A loaded skill with its metadata and tools."""
    name: str
    description: str
    version: str
    tools: List[SkillTool]
    metadata: Dict[str, Any]


class SkillLoader:
    """
    Loads and manages agent skills.
    """

    def __init__(self, skills_dir: Optional[Path] = None):
        if skills_dir is None:
            skills_dir = Path(__file__).parent.parent / "skills"
        self.skills_dir = skills_dir
        self._loaded_skills: Dict[str, Skill] = {}

    def _load_manifest(self, skill_path: Path) -> Optional[Dict]:
        """Load the manifest.yaml from a skill directory."""
        manifest_file = skill_path / "manifest.yaml"
        if not manifest_file.exists():
            manifest_file = skill_path / "manifest.yml"

        if manifest_file.exists():
            try:
                with open(manifest_file, "r") as f:
                    return yaml.safe_load(f)
            except Exception as e:
                logger.error(f"Failed to load manifest for {skill_path.name}: {e}")
        return None

    def _parse_tools(self, manifest: Dict) -> List[SkillTool]:
        """Parse tool definitions from manifest."""
        tools = []
        for tool_def in manifest.get("tools", []):
            tools.append(SkillTool(
                name=tool_def.get("name", "unknown"),
                description=tool_def.get("description", ""),
                parameters=tool_def.get("parameters", {})
            ))
        return tools

    def load_skill(self, skill_name: str) -> Optional[Skill]:
        """Load a single skill by name."""
        if skill_name in self._loaded_skills:
            return self._loaded_skills[skill_name]

        skill_path = self.skills_dir / skill_name
        if not skill_path.exists():
            logger.warning(f"Skill not found: {skill_name}")
            return None

        manifest = self._load_manifest(skill_path)
        if not manifest:
            return None

        skill = Skill(
            name=skill_name,
            description=manifest.get("description", ""),
            version=manifest.get("version", "0.1.0"),
            tools=self._parse_tools(manifest),
            metadata=manifest.get("metadata", {})
        )

        self._loaded_skills[skill_name] = skill
        return skill

    def load_skills(self, skill_names: List[str]) -> List[Skill]:
        """Load multiple skills by name."""
        return [s for s in (self.load_skill(name) for name in skill_names) if s]

    def list_available_skills(self) -> List[str]:
        """List all available skill directories."""
        if not self.skills_dir.exists():
            return []
        return [d.name for d in self.skills_dir.iterdir() if d.is_dir() and not d.name.startswith("_")]

    def load_all_skills(self) -> List[Skill]:
        """Load all available skills."""
        return self.load_skills(self.list_available_skills())

    def get_skill(self, name: str) -> Optional[Skill]:
        """Get a loaded skill by name."""
        return self._loaded_skills.get(name)
