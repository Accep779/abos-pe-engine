# Skills Directory

This directory contains `.skill.md` files that define the AI agent's capabilities.

## What is a Skill?

A skill is a self-contained capability that the AI can use during calls. Each skill:
- Has a clear purpose (greeting, qualifying, closing, etc.)
- Defines what triggers it (events like `call.started`)
- Specifies required and produced state
- Contains a prompt template for the AI
- Declares tools it can use

## Skill File Format

Skill files are Markdown with YAML frontmatter:

```markdown
---
name: skill_name
version: 1.0.0
description: What this skill does
dependencies:
  - other_skill
triggers:
  - event.name
requires_state:
  - required_field
produces_state:
  - produced_field
permissions:
  - read:resource
  - write:resource
config:
  option: value
---

# Skill Name

Description of what this skill does.

## Prompt Template

The instructions given to the AI when this skill runs.

## Tools

### tool_name

Description of what this tool does.

**Parameters:**
- `param1` (type): Description

**Returns:**
- `result` (type): Description
```

## Current Skills

| Skill | Description | Dependencies |
|-------|-------------|--------------|
| `greeting` | Initial greeting and caller identification | None |
| `qualification` | BANT qualification questions | greeting |
| `closing` | Call wrap-up and next steps | qualification |
| `hubspot_sync` | CRM synchronization | qualification |

## How Skills Work

1. **Trigger**: An event (like `call.started`) triggers a skill
2. **Check Dependencies**: Required skills must have already run
3. **Validate State**: Required state fields must be present
4. **Load Prompt**: The skill's prompt template is added to the AI context
5. **Execute**: The AI follows the instructions, using available tools
6. **Update State**: The skill writes results to shared state

## Creating a New Skill

1. Create a new `.skill.md` file in this directory
2. Define the YAML frontmatter with name, version, triggers, etc.
3. Write the prompt template
4. Document the tools
5. Reload skills via API: `POST /api/skills/reload-all`

### Example: Simple Skill

```markdown
---
name: my_skill
version: 1.0.0
description: Does something useful
dependencies: []
triggers:
  - some.event
requires_state:
  - input_data
produces_state:
  - output_data
permissions:
  - read:leads
config:
  option: default_value
---

# My Skill

This skill does something useful.

## Prompt Template

Do something with {{input_data}}.

## Tools

### do_something

Does the thing.

**Parameters:**
- `input` (string): The input

**Returns:**
- `output` (string): The result
```

## State Management

Skills communicate through shared state:

- **Requires State**: Fields that must exist before the skill runs
- **Produces State**: Fields the skill writes for other skills to use

Example state flow:
```
greeting.produces: caller_name
qualification.requires: caller_name
qualification.produces: qualification_score
closing.requires: qualification_score
```

## Configuration

Each skill can have config values that customize its behavior:

```yaml
config:
  greeting_style: friendly  # or "professional", "casual"
  timeout_seconds: 30
  max_attempts: 3
```

Config is accessible in prompts via `{{config.option}}`.

## Permissions

Skills declare what resources they need access to:

- `read:leads` - Can read lead data
- `write:leads` - Can update leads
- `read:calls` - Can read call data
- `write:calls` - Can update calls
- `read:integrations` - Can access CRM integrations

## Events

### Triggers (Listen)
Skills can listen for:
- `call.started` - Call begins
- `call.answered` - Outbound call answered
- `call.ending` - Call about to end
- `call.completed` - Call ended
- `greeting.completed` - Greeting finished
- `lead.qualified` - Lead became qualified
- `lead.updated` - Lead data changed

### Emits (Publish)
Skills can emit:
- `skill_name.completed` - Skill finished successfully
- `skill_name.failed` - Skill encountered an error
- Custom events for other skills

## Tool Definitions

Tools are functions the AI can call. Each tool needs:

1. **Name**: What to call it
2. **Description**: What it does
3. **Parameters**: Input schema
4. **Returns**: Output schema

Example:
```markdown
### lookup_caller

Finds caller info by phone number.

**Parameters:**
- `phone_number` (string, required): Phone to look up

**Returns:**
```json
{
  "found": true,
  "name": "John",
  "company": "Acme"
}
```
```

## Hot Reload

In development mode, skills automatically reload when files change. In production, use the API:

```bash
# Reload a specific skill
POST /api/skills/reload
{ "skill_name": "greeting" }

# Reload all skills
POST /api/skills/reload-all
```

## Validation

The skill loader validates:
- YAML frontmatter syntax
- Required fields (name, version, description)
- Version format (semver)
- No circular dependencies
- File is readable

Validation errors appear in:
- API response when loading
- Server logs
- `GET /api/skills/available` endpoint

## Best Practices

1. **Keep prompts focused**: One clear purpose per skill
2. **Document tools well**: Clear parameter/return schemas
3. **Handle errors**: Document what happens when things fail
4. **Use state wisely**: Don't overload state, be clear about requirements
5. **Version properly**: Use semver, document changes in changelog
6. **Test configs**: Provide sensible defaults, validate config values
7. **Add examples**: Show conversation flows in the docs

## Troubleshooting

### Skill won't load
- Check YAML syntax (use a validator)
- Verify required fields are present
- Check file permissions
- Look at server logs for errors

### Skill not triggered
- Verify trigger event is being emitted
- Check dependencies are satisfied
- Ensure required state is present
- Check skill is loaded: `GET /api/skills`

### Prompt not working
- Check template syntax (use `{{variable}}`)
- Verify state is being passed correctly
- Test with hardcoded values first
- Check for typos in variable names

## Resources

- Skill Engine: `agent/skills/skill_engine.py`
- Skill Loader: `agent/skills/skill_loader.py`
- Base Skill: `agent/skills/base_skill.py`
- API Endpoints: `backend/api/skills.py`
