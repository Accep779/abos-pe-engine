# Fix Plan: Workstream 4 - Skill Architecture

## Goal
Complete the skill-based architecture by converting existing logic to skills and building the skills library.

## Current State
- ✅ Phase 10.1: Core Skill Engine (COMPLETE)
  - Skill loader, registry, engine all implemented
  - Database models created
  - API endpoints operational
- ⚠️ Phase 10.2: Convert Logic to Skills (30%)
  - Hardcoded questions still in sales_agent.py
  - Skill files exist but need completion
- ⚠️ Phase 10.3: Skills Library (0%)
  - No new skills created yet
- ⚠️ Phase 10.4: Dashboard UI (80%)
  - API endpoints done
  - Frontend pages needed

---

## Phase 10.2: Convert Existing Logic to Skills

### qualification.skill.md (TODO)
- [ ] Analyze current QUALIFICATION_QUESTIONS in sales_agent.py
- [ ] Design skill state schema (BANT tracking)
- [ ] Create qualification.skill.md file
- [ ] Implement qualification.py runtime
- [ ] Add tools: record_answer, calculate_score, get_next_question
- [ ] Emit events: lead.qualified, lead.hot, lead.cold
- [ ] Update sales_agent.py to use skill instead of hardcoded questions
- [ ] Test qualification flow end-to-end

### greeting.skill.md (TODO)
- [ ] Extract greeting logic from sales_agent.py
- [ ] Create greeting.skill.md file
- [ ] Implement greeting.py runtime
- [ ] Add tools: identify_caller, confirm_identity, set_context
- [ ] Emit event: greeting.complete
- [ ] Update sales_agent.py to use greeting skill
- [ ] Test greeting flow

### closing.skill.md (TODO)
- [ ] Extract closing logic from sales_agent.py
- [ ] Create closing.skill.md file
- [ ] Implement closing.py runtime
- [ ] Add tools: summarize_call, schedule_followup, create_meeting
- [ ] Emit event: call.completed
- [ ] Update sales_agent.py to use closing skill
- [ ] Test closing flow

---

## Phase 10.3: Built-in Skills Library

### hubspot_sync.skill.md (TODO)
- [ ] Analyze current HubSpot integration code
- [ ] Create hubspot_sync.skill.md file
- [ ] Move sync logic to skill runtime
- [ ] Add tools: sync_contact, sync_engagement, create_deal
- [ ] Emit events: hubspot.synced, hubspot.error
- [ ] Add state tracking for last sync
- [ ] Test bi-directional sync

### proactive_hot_detection.skill.md (TODO)
- [ ] Design hot lead detection algorithm
- [ ] Create skill file with triggers
- [ ] Implement runtime with sentiment analysis
- [ ] Add tools: analyze_sentiment, check_buying_signals, escalate_to_human
- [ ] Emit events: lead.hot_detected, escalation.requested
- [ ] Test detection accuracy

### duplicate_detection.skill.md (TODO)
- [ ] Design duplicate detection logic
- [ ] Create skill file
- [ ] Implement runtime with search capabilities
- [ ] Add tools: search_by_phone, search_by_email, merge_leads
- [ ] Emit events: duplicate.found, duplicate.merged
- [ ] Test duplicate finding

### campaign_manager.skill.md (TODO)
- [ ] Design campaign management logic
- [ ] Create skill file
- [ ] Implement runtime
- [ ] Add tools: start_campaign, pause_campaign, get_campaign_stats
- [ ] Emit events: campaign.started, campaign.paused, campaign.completed
- [ ] Test campaign operations

### analytics.skill.md (TODO)
- [ ] Design analytics tracking schema
- [ ] Create skill file
- [ ] Implement runtime
- [ ] Add tools: track_metric, generate_report, export_data
- [ ] Emit events: metric.tracked, report.generated
- [ ] Test analytics collection

---

## Phase 10.4: Skill Management Dashboard UI

### Skills List Page (TODO)
- [ ] Create `/dashboard/skills` route
- [ ] Build skills table component
- [ ] Show skill status (loaded, active, error)
- [ ] Add enable/disable toggle
- [ ] Link to skill detail page
- [ ] Fetch data from `/api/skills` endpoint

### Skill Detail Page (TODO)
- [ ] Create `/dashboard/skills/[name]` route
- [ ] Show skill definition viewer
- [ ] Add configuration editor
- [ ] Build sandbox tester
- [ ] Show execution history table
- [ ] Fetch from `/api/skills/{name}` endpoint

### Skill Upload Page (TODO)
- [ ] Create `/dashboard/skills/upload` route
- [ ] Build file upload component
- [ ] Add skill validation preview
- [ ] Show tools and state schema preview
- [ ] Submit to `/api/skills/load` endpoint

### Execution Logs Page (TODO)
- [ ] Create `/dashboard/skills/logs` route
- [ ] Build logs table with filters
- [ ] Add date range filter
- [ ] Add skill/status filters
- [ ] Build input/output viewer
- [ ] Fetch from `/api/skills/{name}` execution data

---

## Testing & Validation

### Unit Tests (TODO)
- [ ] Test qualification skill runtime
- [ ] Test greeting skill runtime
- [ ] Test closing skill runtime
- [ ] Test each new skill runtime
- [ ] Test skill loading/unloading
- [ ] Test hot-reload functionality

### Integration Tests (TODO)
- [ ] Test full call flow with skills
- [ ] Test skill event emission
- [ ] Test state persistence
- [ ] Test skill-to-skill communication
- [ ] Test error handling in skills

### Dashboard Tests (TODO)
- [ ] Test skills list page
- [ ] Test skill detail page
- [ ] Test upload flow
- [ ] Test logs page

---

## Success Criteria

| # | Criteria | Status |
|---|----------|--------|
| 1 | qualification.skill.md created and working | [ ] |
| 2 | greeting.skill.md created and working | [ ] |
| 3 | closing.skill.md created and working | [ ] |
| 4 | sales_agent.py uses skills not hardcoded questions | [ ] |
| 5 | 5+ new skills in library | [ ] |
| 6 | Skills dashboard pages functional | [ ] |
| 7 | Hot-reload working in dev mode | [ ] |
| 8 | All tests passing | [ ] |
| 9 | Documentation complete | [ ] |
| 10 | No regression in existing functionality | [ ] |

---

## Status: IN PROGRESS

### Estimated Tasks: 60+
### Current Progress: ~40%
### Remaining: ~35 tasks
