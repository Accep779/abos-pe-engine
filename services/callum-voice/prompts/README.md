# Prompt Management System

Externalized, version-controlled prompt management for the LiveKit AI Sales Agent.

## Quick Start

```python
from prompts import get_prompt, get_metadata

# Get default prompt
prompt = get_prompt("sales_qualification")

# Get prompt with variables
prompt = get_prompt(
    "sales_qualification",
    current_question="What's your timeline?",
    responses={"budget": "confirmed", "timeline": "immediate"}
)

# Get metadata
metadata = get_metadata("sales_qualification")
# Returns: {model, temperature, max_tokens, voice, expected_duration, ...}
```

## File Structure

```
prompts/
├── __init__.py              # Prompt manager and loader
├── sales_qualification.yaml # Main prompt file
└── README.md               # This file
```

## Prompt File Format (YAML)

```yaml
version: "1.0.0"                    # Prompt version
name: sales_qualification
description: Sales qualification agent for B2B software prospects
created_at: "2026-02-12"
author: AI Engineering Team

# Default prompt template
default: |
  You are an AI sales qualification agent...

  {{#if current_question}}
  Current question: {{current_question}}
  {{/if}}

# Alternative variants for A/B testing
variants:
  consultative:
    description: More consultative approach
    prompt: |
      You are a sales advisor...

# Reusable partial templates
partials:
  common_rules: |
    Always be respectful...

# Metadata for tracking and configuration
metadata:
  model: gpt-4o-mini
  temperature: 0.7
  max_tokens: 200
  voice: rachel
  expected_duration: 300
```

## Template Syntax

### Variables
```yaml
Welcome {{name}}, your score is {{score}}.
```

### Conditionals
```yaml
{{#if premium}}
As a premium user, you have access to...
{{/if}}
```

### Loops
```yaml
{{#each pain_points}}
- {{this}}
{{/each}}
```

### Partials
```yaml
{{> common_rules }}
```

## Running with Different Variants

```bash
# Default prompt
python agent/sales_agent.py start

# Consultative variant
python agent/sales_agent.py start --prompt-variant consultative

# Or via environment variable
export PROMPT_VARIANT=consultative
python agent/sales_agent.py start
```

## Validation

```bash
# Validate all prompts
python prompts/__init__.py

# Validate specific prompt
python agent/sales_agent.py --validate
```

## A/B Testing

Use environment variables to test different variants:

```bash
# Control group
export PROMPT_VARIANT=default
python agent/sales_agent.py start

# Treatment group
export PROMPT_VARIANT=consultative
python agent/sales_agent.py start
```

Track performance by variant using the metadata in your analytics.

## Version Control Workflow

1. Create feature branch: `git checkout -b feature/new-prompt-variant`
2. Edit `prompts/sales_qualification.yaml`
3. Bump the `version` field
4. Test: `python agent/sales_agent.py --validate`
5. Commit and PR: `git commit -m "feat: add consultative prompt variant"`
6. Deploy: The prompt system hot-reloads (5 second cache TTL in dev)

## Best Practices

1. **Version bumps**: Always bump version when changing prompts
2. **A/B variants**: Test significant changes as variants first
3. **Metadata**: Keep metadata updated with expected performance
4. **Validation**: Run validation before committing
5. **Documentation**: Document what each variant is testing

## Hot Reload

In development, prompts are cached for 5 seconds. In production, you may want to adjust this:

```python
from prompts import get_prompt_manager

manager = get_prompt_manager()
manager._cache_ttl = 60.0  # 60 second cache
```

## Troubleshooting

**Prompt not found**: Ensure `prompts/` is in your Python path

**Variables not rendering**: Check template syntax - use double curly braces `{{}}`

**Cache issues**: Call `manager.reload("sales_qualification")` to force refresh
