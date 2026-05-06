---
name: greeting
version: 1.0.0
description: Handles initial caller greeting and identification
author: Sales Team
excels_in: Warming up cold leads, identifying callers, setting a professional tone.
ideal_customer: Every sales organization, high-volume call centers.
category: Toolkit
dependencies: []
triggers:
  - call.started
requires_state:
  - caller_name
  - caller_phone
produces_state:
  - greeting_completed
  - caller_identified
permissions:
  - read:leads
config:
  greeting_style: friendly  # friendly, professional, casual
  ask_for_name: true
  timeout_seconds: 30
---

# Greeting Skill

Handles the initial greeting when a call starts. This skill:
1. Greets the caller warmly
2. Attempts to identify the caller from the database
3. Asks for name if not identified
4. Sets the tone for the conversation

## When This Skill Runs

Automatically triggered when a call connects (`call.started` event).

## Behavior

### If Caller Is Known
Greets by name: "Hi {{caller_name}}! Thanks for calling. I'm {{agent_name}}..."

### If Caller Is Unknown
Greets generically and asks for name: "Hello! Thanks for calling. I'm {{agent_name}}. May I ask who's calling?"

### Configuration Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `greeting_style` | string | "friendly" | Tone: friendly, professional, casual |
| `ask_for_name` | boolean | true | Whether to ask for name if unknown |
| `timeout_seconds` | integer | 30 | Max time to spend on greeting |

## Prompt Template

```
You are {{agent_name}}, a helpful sales representative for {{company_name}}.

{{#if caller_name}}
The caller is {{caller_name}}. Greet them by name warmly.
{{else}}
Greet the caller warmly and ask for their name.
{{/if}}

Your greeting should be:
- {{greeting_style}} in tone
- Brief (under {{timeout_seconds}} seconds)
- Professional but welcoming
- Followed by asking how you can help today
```

## Tools

### lookup_caller

Looks up caller information from the database by phone number.

**Parameters:**
- `phone_number` (string, required): The caller's phone number

**Returns:**
```json
{
  "found": true,
  "name": "John Smith",
  "company": "Acme Corp",
  "previous_calls": 3,
  "lead_status": "qualified",
  "last_call_date": "2024-01-15"
}
```

### confirm_identity

Confirms the caller's identity and updates state.

**Parameters:**
- `name` (string, required): Confirmed name
- `company` (string, optional): Company name

**Returns:**
```json
{
  "confirmed": true,
  "state_updated": true
}
```

## State Schema

### Required State
- `caller_phone` (string): The caller's phone number for lookup

### Produced State
```yaml
greeting_completed: boolean      # Whether greeting phase finished
caller_identified: boolean       # Whether we successfully identified caller
caller_name: string              # Caller's name (from DB or collected)
caller_company: string           # Company if available
caller_phone: string             # Normalized phone number
previous_interactions: number    # Count of previous calls
lead_status: string              # new, contacted, qualified, opportunity, customer
```

## Events

### Emits
- `greeting.complete` - When greeting is finished
- `caller.identified` - When caller is identified (with name and ID)

### Listens
- `call.started` - Trigger to start greeting

## Examples

### Example 1: Known Caller
```
AI: Hi Sarah! Thanks for calling Acme Corp. I'm Alex, your sales assistant. How can I help you today?
Caller: I wanted to check on my quote from last week.
```

### Example 2: Unknown Caller
```
AI: Hello! Thanks for calling Acme Corp. I'm Alex, your sales assistant. May I ask who's calling?
Caller: This is Mike from TechStart.
AI: Thanks Mike! How can I help you today?
```

## Changelog

### v1.0.0 (2024-02-01)
- Initial greeting skill
- Caller ID lookup
- Name collection
- Configurable greeting style
