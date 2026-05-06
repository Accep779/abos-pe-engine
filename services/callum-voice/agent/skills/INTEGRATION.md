# Skill Engine Integration Guide

This guide shows how to integrate the skill-based architecture with the LiveKit sales agent.

## Quick Start

### 1. Initialize the Skill Engine

```python
from agent.skills import initialize_engine, GreetingSkill, QualificationSkill, ClosingSkill

# Initialize engine with hot-reload in development
engine = await initialize_engine(hot_reload=True)

# Register built-in skills
engine.register_skill_class("greeting", GreetingSkill)
engine.register_skill_class("qualification", QualificationSkill)
engine.register_skill_class("closing", ClosingSkill)

# Load all skills (including from .skill.md files)
await engine.load_all()
```

### 2. Use Skills in the Sales Agent

```python
from agent.skills import get_engine, SkillState

class SalesQualificationAgent:
    def __init__(self):
        self.engine = get_engine()
        self.state = None

    async def entrypoint(self, ctx: JobContext):
        await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)

        # Create skill state for this call
        self.state = self.engine.create_state(
            skill_name="sales_session",
            execution_id=str(ctx.room.name),
            initial_data={"call_started_at": time.time()}
        )

        # Notify skills that call started
        for skill_name in self.engine.registry.list_skills():
            skill = self.engine.registry.get_skill(skill_name)
            skill.on_call_start(self.state)

        # Get system prompt from all skills
        system_prompt = self._build_system_prompt()

        # Create assistant with skill tools
        assistant = VoiceAssistant(
            vad=turn_detector.EOVAD(),
            stt=deepgram.STT(),
            llm=openai.LLM(
                model="gpt-4o-mini",
                temperature=0.7,
            ),
            tts=elevenlabs.TTS(voice_id="21m00Tcm4TlvDq8ikWAM"),
            chat_ctx=llm.ChatContext().append(
                role="system",
                text=system_prompt
            ),
        )

        # Set up function calling
        tools = self.engine.get_openai_tools()
        # ... configure assistant with tools

        assistant.start(ctx.room)

        # Keep running...
```

### 3. Execute Skill Tools

```python
from agent.skills import execute_tool, SkillState

# Create state for tool execution
state = SkillState(
    skill_name="greeting",
    execution_id="call_123",
    data={"caller_phone": "+1234567890"}
)

# Execute a tool
result = execute_tool(
    "greeting.lookup_caller",
    {"phone_number": "+1234567890"},
    state
)

print(result)  # {"found": True, "name": "John", ...}
```

## File-Based Skills

Create `.skill.md` files in the `skills/` directory:

```markdown
---
name: my_skill
version: 1.0.0
description: Does something useful
dependencies: []
triggers:
  - call.started
---

# My Skill

Description here...

## Prompt Template

Your system prompt addition here with {{variables}}.

## Tools

### my_tool

Description of what the tool does.

**Parameters:**
- param1 (string, required): Description
- param2 (number, optional): Description
```

## Built-in Skills vs File-Based Skills

**Built-in Skills** (Python classes):
- Complex logic
- Database integrations
- External API calls
- Custom state management

**File-Based Skills** (`.skill.md`):
- Simple prompt additions
- Configuration-driven behavior
- Quick customization
- Non-developer friendly

## Skill Lifecycle

1. **Load**: Skills loaded from files or registered classes
2. **Call Start**: `on_call_start()` called for each skill
3. **Execution**: Tools called as needed during conversation
4. **Call End**: `on_call_end()` called for cleanup
5. **Unload**: Skills can be unloaded/reloaded dynamically

## Hot Reload

In development mode, the engine automatically reloads changed skill files:

```python
engine = SkillEngine(hot_reload=True)
```

Changes to `.skill.md` files are detected and reloaded within 5 seconds.

## API Endpoints

The skill engine can be exposed via FastAPI:

```python
from fastapi import APIRouter
from agent.skills import get_engine

router = APIRouter()

@router.get("/api/skills")
async def list_skills():
    engine = get_engine()
    return {"skills": engine.get_skill_info()}

@router.post("/api/skills/{name}/reload")
async def reload_skill(name: str):
    engine = get_engine()
    skill = engine.reload_skill(name)
    return {"success": skill is not None}
```

## Testing Skills

```python
import pytest
from agent.skills import GreetingSkill, SkillState

def test_greeting_skill():
    skill = GreetingSkill()
    state = SkillState("test", "test_123")

    # Test tool execution
    result = skill.execute_tool(
        "get_greeting_message",
        {"identified": True, "name": "John"},
        state
    )

    assert "John" in result
    assert "Alex" in result  # Default agent name
```
