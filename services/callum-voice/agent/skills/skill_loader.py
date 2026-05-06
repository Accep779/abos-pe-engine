"""
Skill loader - parses .skill.md files with YAML frontmatter.

Skills are defined as markdown files with YAML frontmatter:

```yaml
---
name: greeting
version: 1.0.0
description: Greets callers and sets the tone
author: Sales Team
dependencies: []
triggers:
  - call.started
requires_state:
  - caller_name
produces_state:
  - greeting_completed
permissions:
  - read:leads
config:
  greeting_style: friendly
  timeout_seconds: 30
---

# Greeting Skill

This skill handles the initial greeting for incoming calls.

## Prompt Template

{{#if caller_name}}
Greet {{caller_name}} warmly and ask how you can help.
{{else}}
Greet the caller warmly, ask for their name, and how you can help.
{{/if}}

## Tools

### get_caller_name

Gets the caller's name from the database or asks for it.

**Parameters:**
- force_ask (boolean): Force asking for name even if in database
```
"""
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
import yaml
import re
import time
from dataclasses import dataclass

from .base_skill import SkillConfig


@dataclass
class ParsedSkill:
    """A parsed skill file with metadata and content."""
    config: SkillConfig
    content: str  # Markdown content after frontmatter
    markdown_sections: Dict[str, str]  # Parsed sections
    prompt_template: Optional[str] = None
    file_path: Optional[Path] = None
    mtime: float = 0.0


class SkillLoader:
    """Loads and parses .skill.md files with YAML frontmatter.

    The skill file format supports:
    - YAML frontmatter with metadata
    - Markdown content for documentation
    - Special sections for prompts and tools

    Example file structure:
        ```markdown
        ---
        name: my_skill
        version: 1.0.0
        ---

        # My Skill

        ## Prompt Template
        Your prompt here with {{variables}}.

        ## Tools
        Tool definitions...
        ```
    """


    def __init__(self, search_paths: Optional[List[Path]] = None, skills_dir: Optional[Path] = None):
        if search_paths:
            self.search_paths = search_paths
        else:
            # Fallback to single directory if provided, or default
            default_dir = skills_dir or Path(__file__).parent.parent.parent / "skills"
            self.search_paths = [default_dir]
            
        self._cache: Dict[str, ParsedSkill] = {}
        self._cache_ttl = 5.0  # seconds for hot-reload

    def _extract_frontmatter(self, content: str) -> Tuple[Dict[str, Any], str]:
        """Extract YAML frontmatter from markdown content.

        Returns:
            Tuple of (yaml_data, markdown_content)
        """
        # Match --- at start of file
        pattern = r'^---\s*\n(.*?)\n---\s*\n(.*)$'
        match = re.match(pattern, content, re.DOTALL)

        if not match:
            return {}, content

        yaml_content = match.group(1)
        markdown_content = match.group(2)

        try:
            yaml_data = yaml.safe_load(yaml_content) or {}
        except yaml.YAMLError as e:
            raise ValueError(f"Invalid YAML frontmatter: {e}")

        return yaml_data, markdown_content

    def _parse_markdown_sections(self, content: str) -> Dict[str, str]:
        """Parse markdown into sections by headers.

        Returns:
            Dict mapping section titles to content
        """
        sections = {}
        current_section = "_intro"
        current_content = []

        for line in content.split('\n'):
            # Check for header
            header_match = re.match(r'^(#{1,6})\s+(.+)$', line)
            if header_match:
                # Save previous section
                if current_content:
                    sections[current_section] = '\n'.join(current_content).strip()

                # Start new section
                level = len(header_match.group(1))
                # Normalize title: "Prompt Template" -> "prompt_template"
                title = header_match.group(2).strip().lower().replace(' ', '_')
                current_section = title
                current_content = []
            else:
                current_content.append(line)

        # Save final section
        if current_content:
            sections[current_section] = '\n'.join(current_content).strip()

        return sections

    def _extract_prompt_template(self, sections: Dict[str, str]) -> Optional[str]:
        """Extract prompt template from sections.

        Looks for sections named 'prompt_template', 'prompt', or 'system_prompt'.
        Falls back to '_intro' if nothing else is found (for documentation-style skills).
        """
        for key in ['prompt_template', 'system_prompt', 'prompt']:
            if key in sections:
                return sections[key]

        # Look for prompt in code block
        for section_content in sections.values():
            code_block_match = re.search(r'```\w*\n(.*?)```', section_content, re.DOTALL)
            if code_block_match and 'prompt' in section_content.lower():
                return code_block_match.group(1).strip()
                
        # Fallback to intro for documentation skills
        if '_intro' in sections:
            return sections['_intro']

        return None

    def load_file(self, file_path: Path) -> ParsedSkill:
        """Load and parse a single .skill.md file.

        Args:
            file_path: Path to the skill file

        Returns:
            ParsedSkill with config and content

        Raises:
            FileNotFoundError: If file doesn't exist
            ValueError: If file format is invalid
        """
        if not file_path.exists():
            raise FileNotFoundError(f"Skill file not found: {file_path}")

        # Check if cached version is valid
        mtime = file_path.stat().st_mtime
        cache_key = str(file_path)

        if cache_key in self._cache:
            cached = self._cache[cache_key]
            if time.time() - cached.mtime < self._cache_ttl and cached.mtime >= mtime:
                return cached

        # Read and parse file
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()

        yaml_data, markdown_content = self._extract_frontmatter(content)
        sections = self._parse_markdown_sections(markdown_content)
        prompt_template = self._extract_prompt_template(sections)

        # Create config from YAML
        config = SkillConfig.from_yaml(yaml_data)

        parsed = ParsedSkill(
            config=config,
            content=markdown_content,
            markdown_sections=sections,
            prompt_template=prompt_template,
            file_path=file_path,
            mtime=mtime
        )

        self._cache[cache_key] = parsed
        return parsed

    def find_skill_file(self, skill_name: str) -> Optional[Path]:
        """Find a skill file in the search paths (recursive)."""
        for path in self.search_paths:
            if not path.exists():
                continue
            
            # Try exact location standard
            exact_path = path / f"{skill_name}.skill.md"
            if exact_path.exists():
                return exact_path
                
            # Search recursively
            for file_path in path.glob(f"**/{skill_name}.skill.md"):
                return file_path
                
        return None

    def load(self, skill_name: str) -> ParsedSkill:
        """Load a skill by name from the search paths (recursive)."""
        file_path = self.find_skill_file(skill_name)
        if not file_path:
            raise FileNotFoundError(f"Skill file not found: {skill_name}.skill.md")
        return self.load_file(file_path)

    def list_skills(self) -> List[str]:
        """List all available skills across all search paths (recursive)."""
        skills = set()
        for path in self.search_paths:
            if not path.exists():
                continue
            for file_path in path.glob("**/*.skill.md"):
                # Handle nested skills (use stem without suffix)
                skill_name = file_path.name.replace('.skill.md', '')
                skills.add(skill_name)

        return sorted(list(skills))

    def reload(self, skill_name: str) -> None:
        """Force reload a skill from disk.

        Args:
            skill_name: Name of the skill to reload
        """
        # We need to find the file path again to be sure, or just clear all potential cache entries
        # Since cache key is full file path, we need to know which file it was.
        
        file_path = self.find_skill_file(skill_name)
        if file_path:
            cache_key = str(file_path)
            if cache_key in self._cache:
                del self._cache[cache_key]

    def validate(self, skill_name: str) -> Tuple[bool, List[str]]:
        """Validate a skill file.

        Args:
            skill_name: Name of the skill to validate

        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []

        try:
            parsed = self.load(skill_name)
            config = parsed.config

            # Check required fields
            if not config.name:
                errors.append("Missing 'name' in frontmatter")
            if not config.description:
                errors.append("Missing 'description' in frontmatter")
            
            # Version is optional, defaults to 1.0.0 if missing
            # if not config.version:
            #     errors.append("Missing 'version' in frontmatter")

            # Validate version format if present
            if config.version:
                version_pattern = r'^\d+\.\d+\.\d+$'
                if not re.match(version_pattern, config.version):
                    errors.append(f"Invalid version format: {config.version} (expected x.y.z)")

            # Check for circular dependencies
            if config.name in config.dependencies:
                errors.append(f"Skill '{config.name}' depends on itself")

        except FileNotFoundError:
            errors.append(f"Skill file not found: {skill_name}.skill.md")
        except ValueError as e:
            errors.append(str(e))
        except Exception as e:
            errors.append(f"Validation error: {e}")

        return len(errors) == 0, errors

    def get_skill_info(self, skill_name: str) -> Dict[str, Any]:
        """Get info about a skill for display/serialization.

        Args:
            skill_name: Name of the skill

        Returns:
            Dict with skill info
        """
        try:
            parsed = self.load(skill_name)
            return {
                "name": parsed.config.name,
                "version": parsed.config.version,
                "description": parsed.config.description,
                "author": parsed.config.author,
                "dependencies": parsed.config.dependencies,
                "triggers": parsed.config.triggers,
                "excels_in": parsed.config.excels_in,
                "ideal_customer": parsed.config.ideal_customer,
                "category": parsed.config.category,
                "has_prompt_template": parsed.prompt_template is not None,
                "sections": list(parsed.markdown_sections.keys()),
                "file_path": str(parsed.file_path) if parsed.file_path else None
            }
        except Exception as e:
            return {
                "name": skill_name,
                "error": str(e)
            }


# Global skill loader instance
_skill_loader: Optional[SkillLoader] = None


def get_skill_loader(skills_dir: Optional[Path] = None, search_paths: Optional[List[Path]] = None) -> SkillLoader:
    """Get or create the global skill loader."""
    global _skill_loader
    if _skill_loader is None or skills_dir is not None or search_paths is not None:
        _skill_loader = SkillLoader(search_paths=search_paths, skills_dir=skills_dir)
    return _skill_loader
