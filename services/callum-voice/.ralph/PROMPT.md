# Ralph Mission: Workstream 4 - Skill Architecture

## Objective
Execute all remaining tasks from `workstream_4_architecture.md` to complete the skill-based architecture that allows new capabilities to be added by dropping in skill files without code changes.

## Context
This is a production sales agent system. The skill architecture enables:
- No-code customization of agent behavior
- Hot-reload of skills in development
- Modular, testable components
- Easy extension for new use cases

## Current State
- ✅ Phase 10.1: Core Skill Engine (COMPLETE)
- ⚠️ Phase 10.2: Convert Existing Logic to Skills (30%)
- ⚠️ Phase 10.3: Built-in Skills Library (0%)
- ⚠️ Phase 10.4: Skill Management API & UI (80%)

## Workstream Tasks to Complete

### Phase 10.2: Convert Existing Logic to Skills

#### qualification.skill.md
- [ ] Extract from hardcoded `QUALIFICATION_QUESTIONS` in sales_agent.py
- [ ] Create `.skill.md` file with:
  - BANT criteria (Budget, Authority, Need, Timeline)
  - Question templates
  - Scoring logic
  - State schema for tracking progress
- [ ] Tools: `record_answer`, `calculate_score`, `get_next_question`
- [ ] Events: `lead.qualified`, `lead.hot`, `lead.cold`

#### greeting.skill.md
- [ ] Create greeting skill file
- [ ] Extract greeting logic from sales_agent.py
- [ ] Tools: `identify_caller`, `confirm_identity`, `set_context`
- [ ] Events: `greeting.complete`

#### closing.skill.md
- [ ] Create closing skill file
- [ ] Extract call wrap-up logic
- [ ] Tools: `summarize_call`, `schedule_followup`, `create_meeting`
- [ ] Events: `call.completed`

### Phase 10.3: Built-in Skills Library

#### hubspot_sync.skill.md
- [ ] Move CRM sync logic to skill
- [ ] Tools: `sync_contact`, `sync_engagement`, `create_deal`
- [ ] Events: `hubspot.synced`, `hubspot.error`
- [ ] State: track last sync timestamp

#### proactive_hot_detection.skill.md
- [ ] Create skill for detecting hot leads during conversation
- [ ] Tools: `analyze_sentiment`, `check_buying_signals`, `escalate_to_human`
- [ ] Events: `lead.hot_detected`, `escalation.requested`

#### duplicate_detection.skill.md
- [ ] Create skill for checking existing leads
- [ ] Tools: `search_by_phone`, `search_by_email`, `merge_leads`
- [ ] Events: `duplicate.found`, `duplicate.merged`

#### campaign_manager.skill.md
- [ ] Create skill for managing outbound campaigns
- [ ] Tools: `start_campaign`, `pause_campaign`, `get_campaign_stats`
- [ ] Events: `campaign.started`, `campaign.paused`, `campaign.completed`

#### analytics.skill.md
- [ ] Create skill for tracking and reporting
- [ ] Tools: `track_metric`, `generate_report`, `export_data`
- [ ] Events: `metric.tracked`, `report.generated`

### Phase 10.4: Skill Management Dashboard UI

#### Dashboard Pages
- [ ] Skills list page (`/dashboard/skills`)
  - View all loaded skills with status
  - Enable/disable skills
  - View skill details (tools, state schema)

- [ ] Skill detail page (`/dashboard/skills/{name}`)
  - View skill definition
  - Edit skill configuration
  - Test skill in sandbox
  - View execution history

- [ ] Skill upload page (`/dashboard/skills/upload`)
  - Upload `.skill.md` files
  - Validate skill before loading
  - Preview skill tools and state

- [ ] Skill execution logs (`/dashboard/skills/logs`)
  - View all skill executions
  - Filter by skill, status, date
  - View input/output snapshots
  - Debug failed executions

## Technical Requirements

### Code Quality Standards
- Full type hints on all functions
- Comprehensive docstrings (Google style)
- Error handling with specific exceptions
- Logging with correlation IDs
- No "pass" or "TODO" left in code

### Skill File Format
```yaml
---
skill:
  name: "qualification"
  version: "1.0.0"
  description: "Qualify leads using BANT criteria"
  author: "system"

triggers:
  - event: "call.started"
    condition: "lead.status == 'new'"

tools:
  - name: "record_answer"
    description: "Record answer to qualification question"
    parameters:
      - name: "question_id"
        type: "string"
        required: true
      - name: "answer"
        type: "string"
        required: true

events:
  emitted:
    - "lead.qualified"
    - "lead.hot"
  consumed:
    - "call.started"

state_schema:
  required:
    - current_question_index
    - answers
    - score
  produced:
    - qualification_complete
    - bant_scores
---

# Prompt Template

You are a sales qualification expert. Ask questions to understand:
- Budget: What is their budget range?
- Authority: Are they the decision maker?
- Need: What problem are they trying to solve?
- Timeline: When do they need a solution?
```

### Testing Requirements
- Unit tests for each skill runtime
- Integration tests for skill loading/unloading
- Hot-reload tests
- State management tests
- Event emission tests

## Exit Criteria
All tasks above must be marked complete with:
- Skill files created and validated
- Runtime implementations complete
- API endpoints working
- Dashboard UI functional
- Tests passing

## Success Metrics
- New skill can be added by dropping in a .skill.md file
- Skills hot-reload in < 5 seconds in development
- All existing functionality works with new skill system
- Dashboard shows skill status and execution logs
- Zero downtime skill updates

## Important Notes
- Do NOT break existing sales agent functionality
- Maintain backward compatibility during transition
- Test frequently - run `pytest tests/` after major changes
- Focus on PRODUCTION-READY code, not prototypes
- The skill engine is already built - focus on skills and integration
