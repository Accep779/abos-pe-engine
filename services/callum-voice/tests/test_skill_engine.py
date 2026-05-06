"""
Tests for the skill engine and skill-based architecture.
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from agent.skills import (
    BaseSkill, Tool, ToolParameter, SkillState, SkillConfig, ToolType,
    SkillLoader, SkillRegistry, SkillEngine,
    GreetingSkill, QualificationSkill, ClosingSkill,
    get_registry, reset_registry
)


class TestBaseSkill:
    """Tests for the base skill class."""

    def test_tool_creation(self):
        """Test creating a tool."""
        tool = Tool(
            name="test_tool",
            description="A test tool",
            parameters=[
                ToolParameter(name="param1", type="string", description="Param 1", required=True),
                ToolParameter(name="param2", type="number", description="Param 2", required=False, default=42)
            ],
            tool_type=ToolType.FUNCTION
        )

        assert tool.name == "test_tool"
        assert len(tool.parameters) == 2
        assert tool.parameters[0].required is True
        assert tool.parameters[1].default == 42

    def test_tool_to_openai_schema(self):
        """Test converting tool to OpenAI function schema."""
        tool = Tool(
            name="lookup_caller",
            description="Look up caller by phone",
            parameters=[
                ToolParameter(name="phone", type="string", description="Phone number", required=True),
                ToolParameter(name="format", type="string", description="Output format", required=False, enum=["json", "text"])
            ],
            tool_type=ToolType.FUNCTION
        )

        schema = tool.to_openai_schema()

        assert schema["type"] == "function"
        assert schema["function"]["name"] == "lookup_caller"
        assert "properties" in schema["function"]["parameters"]
        assert "phone" in schema["function"]["parameters"]["properties"]
        assert "format" in schema["function"]["parameters"]["properties"]
        assert schema["function"]["parameters"]["properties"]["format"].get("enum") == ["json", "text"]

    def test_skill_state(self):
        """Test skill state operations."""
        state = SkillState(
            skill_name="test",
            execution_id="exec_123",
            data={"key1": "value1"},
            metadata={"source": "test"}
        )

        assert state.get("key1") == "value1"
        assert state.get("nonexistent", "default") == "default"

        state.set("key2", "value2")
        assert state.get("key2") == "value2"

        state_dict = state.to_dict()
        assert state_dict["skill_name"] == "test"
        assert state_dict["execution_id"] == "exec_123"


class TestSkillConfig:
    """Tests for skill configuration."""

    def test_config_from_yaml(self):
        """Test parsing config from YAML data."""
        yaml_data = {
            "name": "test_skill",
            "version": "1.0.0",
            "description": "A test skill",
            "author": "Test Author",
            "dependencies": ["other_skill"],
            "requires_state": ["caller_name"],
            "produces_state": ["result"],
            "triggers": ["call.started"],
            "config": {"timeout": 30}
        }

        config = SkillConfig.from_yaml(yaml_data)

        assert config.name == "test_skill"
        assert config.version == "1.0.0"
        assert config.description == "A test skill"
        assert config.author == "Test Author"
        assert config.dependencies == ["other_skill"]
        assert config.required_state == ["caller_name"]
        assert config.config == {"timeout": 30}


class TestSkillLoader:
    """Tests for the skill loader."""

    def test_list_skills(self):
        """Test listing available skills."""
        loader = SkillLoader()
        skills = loader.list_skills()

        # Should find our sample skills
        assert "greeting" in skills
        assert "qualification" in skills
        assert "closing" in skills

    def test_load_greeting_skill(self):
        """Test loading the greeting skill file."""
        loader = SkillLoader()
        parsed = loader.load("greeting")

        assert parsed.config.name == "greeting"
        assert parsed.config.version == "1.0.0"
        assert "Handles initial caller greeting" in parsed.config.description
        assert parsed.prompt_template is not None
        assert "greeting_skill" in parsed.markdown_sections

    def test_load_qualification_skill(self):
        """Test loading the qualification skill file."""
        loader = SkillLoader()
        parsed = loader.load("qualification")

        assert parsed.config.name == "qualification"
        assert "greeting" in parsed.config.dependencies
        assert parsed.config.config.get("min_qualification_score") == 60

    def test_validate_skill(self):
        """Test skill validation."""
        loader = SkillLoader()
        is_valid, errors = loader.validate("greeting")

        assert is_valid is True
        assert len(errors) == 0

    def test_get_skill_info(self):
        """Test getting skill info."""
        loader = SkillLoader()
        info = loader.get_skill_info("closing")

        assert info["name"] == "closing"
        assert info["version"] == "1.0.0"
        assert info["has_prompt_template"] is True


class TestSkillRegistry:
    """Tests for the skill registry."""

    def setup_method(self):
        """Reset registry before each test."""
        reset_registry()

    def test_register_skill(self):
        """Test registering a skill."""
        registry = get_registry()
        skill = GreetingSkill()

        registry.register(skill)

        assert registry.has_skill("greeting")
        assert "greeting" in registry.list_skills()

    def test_unregister_skill(self):
        """Test unregistering a skill."""
        registry = get_registry()
        skill = GreetingSkill()

        registry.register(skill)
        assert registry.has_skill("greeting")

        result = registry.unregister("greeting")
        assert result is True
        assert not registry.has_skill("greeting")

    def test_get_skill_tools(self):
        """Test getting tools for a skill."""
        registry = get_registry()
        skill = GreetingSkill()

        registry.register(skill)
        tools = registry.get_skill_tools("greeting")

        assert len(tools) >= 3  # lookup_caller, confirm_identity, get_greeting_message
        tool_names = [t.name for t in tools]
        assert "lookup_caller" in tool_names
        assert "confirm_identity" in tool_names

    def test_get_all_tools(self):
        """Test getting all tools from registry."""
        registry = get_registry()

        registry.register(GreetingSkill())
        registry.register(QualificationSkill())

        all_tools = registry.get_all_tools()

        assert len(all_tools) >= 6  # 3 from greeting + 4 from qualification

    def test_resolve_dependencies(self):
        """Test dependency resolution."""
        registry = get_registry()

        configs = {
            "greeting": SkillConfig(name="greeting", version="1.0.0", description="Greeting", dependencies=[]),
            "qualification": SkillConfig(name="qualification", version="1.0.0", description="Qualification", dependencies=["greeting"]),
            "closing": SkillConfig(name="closing", version="1.0.0", description="Closing", dependencies=["qualification"])
        }

        order = registry.resolve_dependencies(configs)

        assert order[0] == "greeting"
        assert order.index("greeting") < order.index("qualification")
        assert order.index("qualification") < order.index("closing")


class TestBuiltInSkills:
    """Tests for built-in skills."""

    def test_greeting_skill_tools(self):
        """Test greeting skill tool execution."""
        skill = GreetingSkill()
        state = SkillState("greeting", "test_123", data={"caller_phone": "+1234567890"})

        tools = skill.get_tools()
        assert len(tools) >= 3

        # Test get_greeting_message
        result = skill.execute_tool("get_greeting_message", {"identified": True, "name": "John"}, state)
        assert "John" in result
        assert "Alex" in result

    def test_greeting_lookup_caller(self):
        """Test greeting skill lookup."""
        skill = GreetingSkill()
        state = SkillState("greeting", "test_123")

        result = skill.execute_tool("lookup_caller", {"phone_number": "+1234567890"}, state)

        assert "found" in result
        assert result["found"] is False  # Mock returns False

    def test_greeting_confirm_identity(self):
        """Test greeting skill identity confirmation."""
        skill = GreetingSkill()
        state = SkillState("greeting", "test_123")

        result = skill.execute_tool("confirm_identity", {"name": "Jane", "company": "Acme Corp"}, state)

        assert result["success"] is True
        assert result["name"] == "Jane"
        assert state.get("caller_name") == "Jane"
        assert state.get("caller_company") == "Acme Corp"

    def test_qualification_skill(self):
        """Test qualification skill."""
        skill = QualificationSkill()
        state = SkillState("qualification", "test_123", data={"caller_name": "John"})

        tools = skill.get_tools()
        assert len(tools) >= 4

        # Test get_next_question
        result = skill.execute_tool("get_next_question", {"current_index": 0}, state)
        assert "question" in result
        assert "challenges" in result["question"]  # First question

    def test_qualification_scoring(self):
        """Test qualification scoring."""
        skill = QualificationSkill()
        state = SkillState("qualification", "test_123")

        # Simulate qualification data
        qual_data = {
            "0": {"answer": "We have a critical problem with our current system", "insights": {}},
            "1": {"answer": "We need something immediately, within a month", "insights": {}},
            "2": {"answer": "Yes, we have $50000 budget allocated", "insights": {}},
            "3": {"answer": "Yes, I am the decision maker", "insights": {}}
        }

        result = skill.execute_tool("calculate_score", {"qualification_data": qual_data}, state)

        assert "score" in result
        assert "recommendation" in result
        assert result["score"] >= 80  # Should be a hot lead
        assert result["recommendation"] == "hot"

    def test_closing_skill(self):
        """Test closing skill."""
        skill = ClosingSkill()
        state = SkillState("closing", "test_123", data={"caller_name": "John"})

        tools = skill.get_tools()
        assert len(tools) >= 4

        # Test get_closing_message
        result = skill.execute_tool("get_closing_message", {"outcome": "qualified"}, state)
        assert "John" in result
        assert "Thanks" in result

    def test_closing_record_outcome(self):
        """Test recording call outcome."""
        skill = ClosingSkill()
        state = SkillState("closing", "test_123")

        result = skill.execute_tool("record_outcome", {"outcome": "qualified", "score": 85}, state)

        assert result["outcome"] == "qualified"
        assert result["score"] == 85
        assert state.get("call_outcome") == "qualified"


class TestSkillEngine:
    """Tests for the skill engine."""

    def test_engine_initialization(self):
        """Test engine initialization."""
        engine = SkillEngine()

        assert engine.skills_dir.exists()
        assert engine.registry is not None
        assert engine.loader is not None

    def test_register_skill_class(self):
        """Test registering a skill class."""
        engine = SkillEngine()

        engine.register_skill_class("greeting", GreetingSkill)
        assert "greeting" in engine._skill_classes

    def test_load_skill_from_class(self):
        """Test loading a skill from registered class."""
        engine = SkillEngine()

        engine.register_skill_class("greeting", GreetingSkill)
        skill = engine.load_skill("greeting")

        assert skill is not None
        assert skill.name == "greeting"

    def test_get_openai_tools(self):
        """Test getting OpenAI-formatted tools."""
        engine = SkillEngine()

        engine.register_skill_class("greeting", GreetingSkill)
        engine.load_skill("greeting")

        tools = engine.get_openai_tools()

        assert len(tools) >= 3
        assert all(t["type"] == "function" for t in tools)
        assert all("function" in t for t in tools)

    def test_create_state(self):
        """Test creating skill state."""
        engine = SkillEngine()

        state = engine.create_state(
            skill_name="test",
            execution_id="exec_123",
            initial_data={"key": "value"}
        )

        assert state.skill_name == "test"
        assert state.execution_id == "exec_123"
        assert state.get("key") == "value"


if __name__ == "__main__":
    # Run tests with pytest if available, otherwise basic execution
    try:
        pytest.main([__file__, "-v"])
    except ImportError:
        print("Running basic tests without pytest...")

        # Run basic tests
        test_classes = [
            TestBaseSkill(),
            TestSkillConfig(),
            TestSkillLoader(),
            TestSkillRegistry(),
            TestBuiltInSkills(),
            TestSkillEngine()
        ]

        for test_class in test_classes:
            class_name = test_class.__class__.__name__
            print(f"\n=== {class_name} ===")

            for method_name in dir(test_class):
                if method_name.startswith("test_"):
                    try:
                        # Run setup if exists
                        if hasattr(test_class, "setup_method"):
                            test_class.setup_method()

                        # Run test
                        getattr(test_class, method_name)()
                        print(f"  ✓ {method_name}")
                    except Exception as e:
                        print(f"  ✗ {method_name}: {e}")

        print("\n=== Tests Complete ===")
