"""
Prompt Management System

Handles loading, versioning, and caching of prompts from YAML files.
"""
from pathlib import Path
from typing import Optional, Dict, Any
import yaml
import os
import time
from functools import lru_cache

# Template engine
import re

class PromptTemplate:
    """Simple template engine for variable substitution."""

    def __init__(self, template: str):
        self.template = template

    def render(self, **kwargs) -> str:
        """Render template with variables."""
        result = self.template

        # Handle {{variable}} syntax
        for key, value in kwargs.items():
            if isinstance(value, dict):
                # Handle nested dicts
                for subkey, subvalue in value.items():
                    result = result.replace(f"{{{{{key}.{subkey}}}}}", str(subvalue))
            elif isinstance(value, list):
                # Handle lists (convert to bullets)
                list_str = "\n".join(f"- {item}" for item in value)
                result = result.replace(f"{{{{{key}}}}}", list_str)
            else:
                result = result.replace(f"{{{{{key}}}}}", str(value))

        # Handle conditionals {{#if var}}...{{/if}}
        result = self._handle_conditionals(result, kwargs)

        # Handle partials {{> partial_name}}
        result = self._handle_partials(result, kwargs.get('_partials', {}))

        # Handle loops {{#each items}}...{{/each}}
        result = self._handle_loops(result, kwargs)

        return result.strip()

    def _handle_conditionals(self, text: str, context: Dict) -> str:
        """Handle {{#if var}}...{{/if}} blocks."""
        pattern = r'\{\{#if\s+(\w+)\}\}(.*?)\{\{/if\}\}'

        def replace_conditional(match):
            var_name = match.group(1)
            content = match.group(2)
            if context.get(var_name):
                return content
            return ""

        return re.sub(pattern, replace_conditional, text, flags=re.DOTALL)

    def _handle_partials(self, text: str, partials: Dict[str, str]) -> str:
        """Handle {{> partial_name}} includes."""
        pattern = r'\{\{>\s+(\w+)\s*\}\}'

        def replace_partial(match):
            partial_name = match.group(1)
            if partial_name in partials:
                return partials[partial_name]
            return f"[Missing partial: {partial_name}]"

        return re.sub(pattern, replace_partial, text)

    def _handle_loops(self, text: str, context: Dict) -> str:
        """Handle {{#each items}}...{{/each}} blocks."""
        pattern = r'\{\{#each\s+(\w+)\}\}(.*?)\{\{/each\}\}'

        def replace_loop(match):
            var_name = match.group(1)
            content = match.group(2)
            raw_items = context.get(var_name, [])

            if not raw_items:
                return ""

            # Handle both list and dict iteration
            if isinstance(raw_items, dict):
                items = list(raw_items.items())  # [(key, value), ...]
            else:
                items = [(i, item) for i, item in enumerate(raw_items)]

            result = []
            for i, (key, value) in enumerate(items):
                item_content = content
                # Replace @key with the key (for dicts) or index (for lists)
                item_content = item_content.replace("{{@key}}", str(key))
                item_content = item_content.replace("{{@index}}", str(i))
                # Replace this with value
                if isinstance(value, dict):
                    for subkey, subvalue in value.items():
                        item_content = item_content.replace(f"{{{{this.{subkey}}}}}", str(subvalue))
                else:
                    item_content = item_content.replace("{{this}}", str(value))
                result.append(item_content)

            return "\n".join(result)

        return re.sub(pattern, replace_loop, text, flags=re.DOTALL)


class PromptManager:
    """Manages prompt loading, versioning, and caching."""

    def __init__(self, prompts_dir: Optional[Path] = None):
        self.prompts_dir = prompts_dir or Path(__file__).parent
        self._cache: Dict[str, tuple[Any, float]] = {}  # (data, mtime)
        self._cache_ttl = 5.0  # seconds for hot-reload in dev

    def _get_prompt_path(self, name: str) -> Path:
        """Get path to prompt file."""
        return self.prompts_dir / f"{name}.yaml"

    def _is_cache_valid(self, name: str, path: Path) -> bool:
        """Check if cached version is still valid."""
        if name not in self._cache:
            return False
        cached_time = self._cache[name][1]
        current_mtime = path.stat().st_mtime
        return (time.time() - cached_time) < self._cache_ttl

    def load(self, name: str, variant: Optional[str] = None) -> Dict[str, Any]:
        """Load a prompt configuration from YAML."""
        path = self._get_prompt_path(name)

        if not path.exists():
            raise FileNotFoundError(f"Prompt file not found: {path}")

        # Use cache if valid
        if self._is_cache_valid(name, path):
            data = self._cache[name][0]
        else:
            with open(path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
            self._cache[name] = (data, time.time())

        # Get prompt template
        if variant and 'variants' in data and variant in data['variants']:
            template = data['variants'][variant].get('prompt', data.get('default', ''))
        else:
            template = data.get('default', '')

        # Add partials reference
        data['_template'] = PromptTemplate(template)
        data['_partials'] = data.get('partials', {})

        return data

    def get_prompt(self, name: str, variant: Optional[str] = None, **kwargs) -> str:
        """Get rendered prompt text."""
        data = self.load(name, variant)
        template = data['_template']

        # Build context with partials
        context = {**kwargs, '_partials': data.get('partials', {})}

        return template.render(**context)

    def get_metadata(self, name: str) -> Dict[str, Any]:
        """Get prompt metadata."""
        data = self.load(name)
        return data.get('metadata', {})

    def list_variants(self, name: str) -> list[str]:
        """List available variants for a prompt."""
        data = self.load(name)
        return list(data.get('variants', {}).keys())

    def reload(self, name: str):
        """Force reload a prompt from disk."""
        if name in self._cache:
            del self._cache[name]

    def validate(self, name: str) -> tuple[bool, list[str]]:
        """Validate a prompt file."""
        path = self._get_prompt_path(name)
        errors = []

        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
        except Exception as e:
            return False, [f"Failed to parse YAML: {e}"]

        # Check required fields
        if 'version' not in data:
            errors.append("Missing 'version' field")
        if 'default' not in data:
            errors.append("Missing 'default' prompt")

        # Validate metadata
        if 'metadata' in data:
            meta = data['metadata']
            if 'temperature' in meta:
                if not 0 <= meta['temperature'] <= 2:
                    errors.append(f"Invalid temperature: {meta['temperature']}")

        return len(errors) == 0, errors


# Global prompt manager instance
_prompt_manager: Optional[PromptManager] = None


def get_prompt_manager() -> PromptManager:
    """Get or create the global prompt manager."""
    global _prompt_manager
    if _prompt_manager is None:
        _prompt_manager = PromptManager()
    return _prompt_manager


def get_prompt(name: str, variant: Optional[str] = None, **kwargs) -> str:
    """Convenience function to get a prompt."""
    return get_prompt_manager().get_prompt(name, variant, **kwargs)


def get_metadata(name: str) -> Dict[str, Any]:
    """Convenience function to get prompt metadata."""
    return get_prompt_manager().get_metadata(name)


def list_prompts() -> list[str]:
    """List all available prompt files."""
    prompts_dir = Path(__file__).parent
    return [f.stem for f in prompts_dir.glob("*.yaml") if f.suffix == '.yaml']


# Backwards compatibility - export the old constant name
# This will be populated at runtime
SALES_PROMPT = None


def initialize():
    """Initialize prompt system and validate all prompts."""
    manager = get_prompt_manager()

    for prompt_name in list_prompts():
        is_valid, errors = manager.validate(prompt_name)
        if not is_valid:
            print(f"[!] Prompt validation failed for '{prompt_name}':")
            for error in errors:
                print(f"   - {error}")
        else:
            print(f"[OK] Prompt '{prompt_name}' loaded successfully")


if __name__ == "__main__":
    # Test the prompt system
    initialize()

    # Test rendering
    print("\n--- Default Prompt ---")
    print(get_prompt("sales_qualification"))

    print("\n--- With Variables ---")
    print(get_prompt(
        "sales_qualification",
        current_question="What challenges are you facing?",
        responses={"timeline": "immediate", "budget": "confirmed"}
    ))

    print("\n--- Consultative Variant ---")
    print(get_prompt("sales_qualification", variant="consultative"))
