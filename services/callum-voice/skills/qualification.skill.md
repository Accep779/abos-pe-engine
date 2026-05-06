---
name: qualification
version: 1.0.0
description: Qualifies leads through structured questioning
author: Sales Team
excels_in: Identifying BANT criteria, filtering out tire-kickers, surfacing high-value opportunities.
ideal_customer: B2B sales teams, high-ticket services, complex sales cycles.
category: Toolkit
dependencies:
  - greeting
triggers:
  - greeting.complete
requires_state:
  - caller_name
  - greeting_completed
produces_state:
  - qualification_score
  - qualification_data
  - bant_criteria
permissions:
  - read:leads
  - write:leads
config:
  min_qualification_score: 60
  questions:
    - What challenges are you currently facing with your current solution?
    - What's your timeline for implementing a new solution?
    - Do you have a budget allocated for this project?
    - Are you the person who would make the final decision on this?
    - Have you looked at other solutions? What did you think of them?
  scoring_weights:
    budget: 30
    authority: 25
    need: 25
    timeline: 20
---

# Qualification Skill

Systematically qualifies leads using BANT criteria (Budget, Authority, Need, Timeline).

## Prompt Template

You are qualifying {{caller_name}} as a potential customer.

Current qualification progress: {{question_number}} of {{total_questions}}

{{#if responses}}
Information gathered so far:
{{#each responses}}
- {{@key}}: {{this}}
{{/each}}
{{/if}}

{{#if current_question}}
Ask this question naturally: "{{current_question}}"
{{/if}}

Guidelines:
- Ask one question at a time
- Listen actively to responses
- If they mention budget/timeline/authority/decision-making, note it
- Don't be robotic - have a natural conversation
- If they resist answering, be polite and move on

## Tools

### record_answer

Records the answer to a qualification question.

**Parameters:**
- question_id (string, required): ID of the question
- answer (string, required): Caller's response
- insights (object, optional): Extracted insights (budget, timeline, etc.)

### calculate_score

Calculates the qualification score based on gathered data.

**Parameters:**
- qualification_data (object, required): All qualification responses

**Returns:**
- score (number): 0-100 qualification score
- bant_criteria (object): BANT breakdown
- recommendation (string): hot, warm, cold

### escalate_to_human

Escalates hot leads to a human sales rep.

**Parameters:**
- reason (string, required): Why escalation is needed
- urgency (string, required): low, medium, high

## State Schema

```yaml
qualification_completed: boolean
qualification_score: number  # 0-100
bant_criteria:
  budget: boolean
  authority: boolean
  need: boolean
  timeline: boolean
qualification_data:
  challenges: string
  timeline: string
  budget: string
  authority: string
  alternatives: string
recommendation: string  # hot, warm, cold
```

## Scoring Logic

The qualification score is calculated based on:

1. **Budget (30%)**: Do they have budget allocated?
   - Clear budget: 30 points
   - Budget in planning: 15 points
   - No budget: 0 points

2. **Authority (25%)**: Can they make the decision?
   - Decision maker: 25 points
   - Influencer: 15 points
   - No authority: 0 points

3. **Need (25%)**: Do they have a clear need?
   - Critical pain point: 25 points
   - Nice to have: 10 points
   - No clear need: 0 points

4. **Timeline (20%)**: When do they need a solution?
   - Immediate (0-1 month): 20 points
   - Short-term (1-3 months): 15 points
   - Medium-term (3-6 months): 10 points
   - Long-term (6+ months): 5 points
   - No timeline: 0 points

Score Thresholds:
- 80-100: Hot lead - escalate immediately
- 60-79: Warm lead - schedule follow-up
- 0-59: Cold lead - add to nurture campaign

## Events

### Emits

- `lead.qualified` - When qualification is complete
- `lead.hot` - When hot lead detected (score >= 80)
- `lead.cold` - When cold lead (score < 60)

### Listens

- `greeting.complete` - Start qualification after greeting
