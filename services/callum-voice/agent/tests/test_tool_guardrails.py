import pytest
import logging
from typing import List, Optional, Any, Dict
from skills.base_skill import BaseSkill, Tool, ToolParameter, SkillState

# Configure logging
logging.basicConfig(level=logging.INFO)

class DummySkill(BaseSkill):
    """A dummy skill for testing guardrails."""
    def __init__(self):
        super().__init__("dummy", "1.0.0")
        self.call_count = 0

    def get_tools(self) -> List[Tool]:
        return [
            Tool(
                name="loop_tool",
                description="A tool that does nothing",
                handler=self.handle_loop
            ),
            Tool(
                name="param_tool",
                description="A tool with parameters",
                parameters=[
                    ToolParameter("name", "string", "A name", required=True),
                    ToolParameter("age", "number", "An age", required=False)
                ],
                handler=self.handle_params
            )
        ]

    def get_prompt(self) -> Optional[str]:
        return None

    def handle_loop(self) -> str:
        self.call_count += 1
        return "looping"

    def handle_params(self, name: str, age: Optional[int] = None) -> str:
        return f"Hello {name}, age {age}"

def test_tool_execution_limit():
    """Verify that a tool cannot be called more than the limit."""
    skill = DummySkill()
    state = SkillState("dummy", "exec-123")
    
    # Execution limit is 10
    for i in range(10):
        skill.execute_tool("loop_tool", {}, state)
    
    # 11th call should raise RuntimeError
    with pytest.raises(RuntimeError) as excinfo:
        skill.execute_tool("loop_tool", {}, state)
    
    assert "Tool execution limit reached" in str(excinfo.value)
    assert skill.call_count == 10

def test_tool_parameter_validation():
    """Verify that parameters are validated correctly."""
    skill = DummySkill()
    state = SkillState("dummy", "exec-123")
    
    # 1. Missing required parameter
    with pytest.raises(ValueError) as excinfo:
        skill.execute_tool("param_tool", {}, state)
    assert "Missing required parameter 'name'" in str(excinfo.value)
    
    # 2. Wrong type
    with pytest.raises(TypeError) as excinfo:
        skill.execute_tool("param_tool", {"name": 123}, state)
    assert "Parameter 'name' must be of type string" in str(excinfo.value)
    
    # 3. Valid parameters
    result = skill.execute_tool("param_tool", {"name": "Alice", "age": 30}, state)
    assert result == "Hello Alice, age 30"

def test_state_reset_on_call_end():
    """Verify that execution counts are reset at the end of a call."""
    skill = DummySkill()
    state = SkillState("dummy", "exec-123")
    
    # Reach limit
    for i in range(10):
        skill.execute_tool("loop_tool", {}, state)
        
    # Reset
    skill.on_call_end(state)
    
    # Should be able to call again
    result = skill.execute_tool("loop_tool", {}, state)
    assert result == "looping"
