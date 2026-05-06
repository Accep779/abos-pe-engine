import importlib.util
import yaml
import shutil
from typing import List, Dict, Callable, Any, Optional
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

class Skill:
    def __init__(self, name: str, description: str, system_prompt: str, tools: List[Callable], metadata: Dict[str, Any] = None):
        self.name = name
        self.description = description
        self.system_prompt = system_prompt
        self.tools = tools
        self.metadata = metadata or {}
        self.emoji = self.metadata.get("openclaw", {}).get("emoji", "🧩")

class SkillLoader:
    """
    Dynamic Skill Loader for VATE.
    Loads capabilities from skills/<skill_name>/
    Inspired by OpenClaw's modular skills system.
    """
    
    def __init__(self, skills_dir: Optional[str] = None):
        if not skills_dir:
            # Default to backend/skills
            self.skills_dir = Path(__file__).parent.parent / "skills"
        else:
            self.skills_dir = Path(skills_dir)
            
    def load_skills(self, skill_names: List[str]) -> List[Skill]:
        loaded = []
        for name in skill_names:
            try:
                skill = self._load_single_skill(name)
                if skill:
                    loaded.append(skill)
            except Exception as e:
                logger.error(f"❌ [Skills] Failed to load '{name}': {e}")
        return loaded

    def _load_single_skill(self, name: str) -> Optional[Skill]:
        skill_path = self.skills_dir / name
        if not skill_path.exists():
            raise FileNotFoundError(f"Skill directory not found: {skill_path}")
            
        # 1. Read SKILL.md and Parse Metadata
        md_path = skill_path / "SKILL.md"
        if not md_path.exists():
             raise FileNotFoundError(f"SKILL.md missing for {name}")
             
        with open(md_path, "r", encoding="utf-8") as f:
            content = f.read()
            
        metadata = {}
        system_prompt = content
        description = "No description"
        
        if content.startswith("---"):
            try:
                frontmatter_end = content.find("---", 3)
                if frontmatter_end != -1:
                    frontmatter = content[3:frontmatter_end]
                    metadata = yaml.safe_load(frontmatter)
                    description = metadata.get("description", "No description")
                    system_prompt = content[frontmatter_end+3:].strip()
            except Exception as e:
                logger.warning(f"⚠️ [Skills] YAML error in {name}: {e}")
        
        # 2. Dependency Check (requires.anyBins)
        requirements = metadata.get("metadata", {}).get("openclaw", {}).get("requires", {})
        if "anyBins" in requirements:
            missing_bins = [b for b in requirements["anyBins"] if not shutil.which(b)]
            if len(missing_bins) == len(requirements["anyBins"]):
                logger.warning(f"⚠️ [Skills] Skipping '{name}': None of the required binaries found: {missing_bins}")
                return None

        # 3. Load Tools (tools.py)
        tools_path = skill_path / "tools.py"
        tools = []
        if tools_path.exists():
            spec = importlib.util.spec_from_file_location(f"skills.{name}", tools_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if callable(attr) and getattr(attr, "_is_skill_tool", False):
                    tools.append(attr)
                    
        return Skill(name, description, system_prompt, tools, metadata)

def skill_tool(func):
    """Decorator to mark a function as an LLM-accessible tool."""
    func._is_skill_tool = True
    return func
