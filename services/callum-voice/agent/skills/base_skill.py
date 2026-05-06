"""
Base skill definitions for the LiveKit AI Sales Agent.

Skills are self-contained capabilities that define:
- What they can do (tools)
- What data they need (state)
- How they integrate with the system
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, TypeVar, Generic
import yaml
import logging
import json

logger = logging.getLogger(__name__)


class ToolType(Enum):
    """Types of tools a skill can expose."""
    FUNCTION = "function"
    HANDLER = "handler"
    WEBHOOK = "webhook"
    SCHEDULED = "scheduled"


@dataclass
class ToolParameter:
    """Parameter definition for a tool."""
    name: str
    type: str  # string, number, boolean, object, array
    description: str
    required: bool = True
    default: Any = None
    enum: Optional[List[Any]] = None


@dataclass
class Tool:
    """A tool exposed by a skill."""
    name: str
    description: str
    parameters: List[ToolParameter] = field(default_factory=list)
    tool_type: ToolType = ToolType.FUNCTION
    handler: Optional[Callable] = None
    return_type: str = "string"

    def to_openai_schema(self) -> Dict[str, Any]:
        """Convert to OpenAI function calling schema."""
        properties = {}
        required = []

        for param in self.parameters:
            prop = {
                "type": param.type,
                "description": param.description
            }
            if param.enum:
                prop["enum"] = param.enum
            properties[param.name] = prop
            if param.required:
                required.append(param.name)

        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required
                }
            }
        }


@dataclass
class SkillState:
    """State container for a skill execution."""
    skill_name: str
    execution_id: str
    data: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        """Get state value."""
        return self.data.get(key, default)

    def set(self, key: str, value: Any):
        """Set state value."""
        self.data[key] = value

    def to_dict(self) -> Dict[str, Any]:
        """Serialize state to dict."""
        return {
            "skill_name": self.skill_name,
            "execution_id": self.execution_id,
            "data": self.data,
            "metadata": self.metadata
        }


@dataclass
class SkillConfig:
    """Configuration loaded from .skill.md YAML frontmatter."""
    name: str
    version: str
    description: str
    author: Optional[str] = None
    dependencies: List[str] = field(default_factory=list)
    required_state: List[str] = field(default_factory=list)
    produces_state: List[str] = field(default_factory=list)
    triggers: List[str] = field(default_factory=list)
    permissions: List[str] = field(default_factory=list)
    tools: List[str] = field(default_factory=list)
    excels_in: Optional[str] = None
    ideal_customer: Optional[str] = None
    category: Optional[str] = None
    config: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, yaml_data: Dict[str, Any]) -> "SkillConfig":
        """Create config from parsed YAML."""
        return cls(
            name=yaml_data.get("name", "unnamed"),
            version=yaml_data.get("version", "0.1.0"),
            description=yaml_data.get("description", ""),
            author=yaml_data.get("author"),
            dependencies=yaml_data.get("dependencies", []),
            required_state=yaml_data.get("requires_state", []),
            produces_state=yaml_data.get("produces_state", []),
            triggers=yaml_data.get("triggers", []),
            permissions=yaml_data.get("permissions", []),
            tools=cls._parse_tools(yaml_data.get("tools", [])),
            excels_in=yaml_data.get("excels_in"),
            ideal_customer=yaml_data.get("ideal_customer"),
            category=yaml_data.get("category"),
            config=yaml_data.get("config", {})
        )

    @staticmethod
    def _parse_tools(tools_data: Any) -> List[str]:
        """Parse tools field from YAML (can be list or comma-separated string)."""
        if isinstance(tools_data, list):
            return [str(t).strip() for t in tools_data]
        if isinstance(tools_data, str):
            return [t.strip() for t in tools_data.split(",") if t.strip()]
        return []


class BaseSkill(ABC):
    """Base class for all skills.

    Skills are self-contained capabilities that can be loaded/unloaded dynamically.
    Each skill defines what it can do (tools), what data it needs (state), and
    how it integrates with the system.

    Example:
        ```python
        class GreetingSkill(BaseSkill):
            def __init__(self):
                super().__init__("greeting", "1.0.0")

            def get_tools(self) -> List[Tool]:
                return [
                    Tool(
                        name="greet",
                        description="Greet the caller",
                        parameters=[
                            ToolParameter("name", "string", "Caller's name")
                        ],
                        handler=self.handle_greet
                    )
                ]

            def handle_greet(self, name: str, state: SkillState) -> str:
                return f"Hello {name}! Welcome to our service."
        ```
    """

    def __init__(self, name: str, version: str, config: Optional[SkillConfig] = None):
        self.name = name
        self.version = version
        self.config = config
        self._tools: Dict[str, Tool] = {}
        self._state_schema: Dict[str, Any] = {}
        self._is_loaded = False
        # --- CRITICAL REMEDIATION: Tool Guardrails ---
        self._execution_counts: Dict[str, int] = {}
        self._max_tool_iterations = 10  # Prevent infinite loops
        # Register tools immediately so they're available
        self._register_tools()

    @property
    def is_loaded(self) -> bool:
        """Check if skill is loaded."""
        return self._is_loaded

    @abstractmethod
    def get_tools(self) -> List[Tool]:
        """Return list of tools this skill provides."""
        pass

    @abstractmethod
    def get_prompt(self) -> Optional[str]:
        """Return system prompt addition for this skill."""
        pass

    def on_load(self) -> None:
        """Called when skill is loaded. Override to initialize."""
        self._is_loaded = True

    def on_unload(self) -> None:
        """Called when skill is unloaded. Override to cleanup."""
        self._is_loaded = False

    def on_call_start(self, state: SkillState) -> None:
        """Called at the start of each call."""
        pass

    def on_call_end(self, state: SkillState) -> None:
        """Called at the end of each call."""
        # Reset execution counts
        self._execution_counts = {}

    def _validate_params(self, tool: Tool, params: Dict[str, Any]) -> None:
        """Validate parameters against tool definition."""
        required_params = [p.name for p in tool.parameters if p.required]
        for rp in required_params:
            if rp not in params:
                raise ValueError(f"Missing required parameter '{rp}' for tool '{tool.name}'")

        # Type validation (basic)
        param_defs = {p.name: p for p in tool.parameters}
        for name, value in params.items():
            if name not in param_defs:
                continue  # Extra params ignored or handled by handler
            
            p_def = param_defs[name]
            # Simple type mapping
            type_map = {
                "string": str,
                "number": (int, float),
                "boolean": bool,
                "object": dict,
                "array": list
            }
            expected_type = type_map.get(p_def.type)
            if expected_type and not isinstance(value, expected_type):
                raise TypeError(f"Parameter '{name}' must be of type {p_def.type}, got {type(value).__name__}")

    def validate_state(self, state: SkillState) -> tuple[bool, List[str]]:
        """Validate that required state is present.

        Returns:
            Tuple of (is_valid, list_of_missing_keys)
        """
        if not self.config:
            return True, []

        missing = []
        for key in self.config.required_state:
            if state.get(key) is None:
                missing.append(key)

        return len(missing) == 0, missing

    async def execute_tool(self, tool_name: str, params: Dict[str, Any], state: SkillState) -> Any:
        """Execute a tool by name with sandboxing and guardrails."""
        if tool_name not in self._tools:
            raise ValueError(f"Tool '{tool_name}' not found in skill '{self.name}'")

        tool = self._tools[tool_name]
        
        # --- CRITICAL REMEDIATION: Tool Guardrails ---
        # 1. Prevent infinite loops
        count = self._execution_counts.get(tool_name, 0)
        if count >= self._max_tool_iterations:
            logger.error(f"Infinite loop detected: tool '{tool_name}' called {count} times")
            raise RuntimeError(f"Tool execution limit reached for '{tool_name}' (limit: {self._max_tool_iterations})")
        self._execution_counts[tool_name] = count + 1

        # 2. Strict Parameter Validation
        self._validate_params(tool, params)

        if not tool.handler:
            raise ValueError(f"Tool '{tool_name}' has no handler")

        # Inject state as last parameter if handler expects it
        import inspect
        sig = inspect.signature(tool.handler)
        if len(sig.parameters) > len(params):
            # Only inject if 'state' is a parameter in the signature
            if "state" in sig.parameters:
                params["state"] = state

        try:
            result = tool.handler(**params)
            if inspect.iscoroutine(result) or asyncio.iscoroutine(result):
                return await result
            return result
        except Exception as e:
            logger.error(f"Error executing tool '{tool_name}': {e}")
            return json.dumps({
                "error": "ToolExecutionError",
                "message": str(e),
                "tool": tool_name
            })

    def _register_tools(self) -> None:
        """Internal: register all tools from get_tools()."""
        for tool in self.get_tools():
            self._tools[tool.name] = tool

    def to_dict(self) -> Dict[str, Any]:
        """Serialize skill info to dict."""
        return {
            "name": self.name,
            "version": self.version,
            "description": self.config.description if self.config else "",
            "is_loaded": self.is_loaded,
            "tools": [
                {
                    "name": t.name,
                    "description": t.description,
                    "type": t.tool_type.value,
                    "parameters": [
                        {"name": p.name, "type": p.type, "required": p.required}
                        for p in t.parameters
                    ]
                }
                for t in self._tools.values()
            ]
        }
