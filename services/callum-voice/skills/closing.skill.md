---
name: closing
version: 1.0.0
description: Handles call wrap-up, summary, and next steps
author: Sales Team
dependencies:
  - qualification
triggers:
  - call.ending
  - user.request_end
requires_state:
  - caller_name
  - qualification_data
produces_state:
  - call_summary
  - next_steps
  - follow_up_scheduled
permissions:
  - read:leads
  - write:leads
  - write:calls
config:
  offer_scheduling: true
  send_summary_email: true
  ask_for_referral: true
  max_closing_duration: 60
---

# Closing Skill

Handles the end of a call including:
1. Summarizing the conversation
2. Confirming next steps
3. Offering to schedule follow-up
4. Recording call outcome

## Prompt Template

You are wrapping up the call with {{caller_name}}.

{{#if qualification_score}}
Qualification score: {{qualification_score}}/100
Recommendation: {{recommendation}}
{{/if}}

{{#if qualification_data}}
Key points from conversation:
{{#each qualification_data}}
- {{@key}}: {{this}}
{{/each}}
{{/if}}

Your closing should:
1. Thank the caller for their time
2. Summarize what was discussed
3. Clearly state next steps
{{#if offer_scheduling}}
4. Offer to schedule a follow-up if appropriate
{{/if}}
5. End on a positive note

Keep it under {{max_closing_duration}} seconds.

## Tools

### summarize_call

Generates a call summary.

**Parameters:**
- transcript (array, required): Call transcript segments
- qualification_data (object, optional): Qualification responses

**Returns:**
- summary (string): Brief summary
- key_insights (array): Key points
- sentiment (string): positive, neutral, negative

### schedule_followup

Schedules a follow-up task/appointment.

**Parameters:**
- lead_id (string, required): Lead identifier
- suggested_times (array, optional): Suggested meeting times
- notes (string, optional): Notes for the follow-up

**Returns:**
- scheduled (boolean): Whether scheduling succeeded
- calendar_link (string): Link to add to calendar

### record_outcome

Records the final call outcome.

**Parameters:**
- outcome (string, required): qualified, unqualified, callback, no_answer, etc.
- score (number, optional): Qualification score
- notes (string, optional): Additional notes

## State Schema

```yaml
call_summary:
  duration_seconds: number
  transcript: array
  key_insights: array
  sentiment: string
next_steps:
  action: string  # schedule_demo, send_info, callback, none
  scheduled_date: string
  assigned_to: string
follow_up_scheduled: boolean
call_outcome: string
referral_requested: boolean
```

## Events

### Emits

- `call.completed` - When call is fully wrapped up
- `followup.scheduled` - When follow-up is scheduled

### Listens

- `call.ending` - Trigger closing process
- `user.request_end` - User wants to end call
