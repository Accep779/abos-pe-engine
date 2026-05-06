---
name: "vate_legal_audit"
description: "Delegated specialized PE legal due diligence (NDAs, jurisdiction, change-of-control)."
spoke_url: "http://localhost:8000/api/deals/trigger-legal"
required_scopes: ["mna:legal:read", "mna:legal:execute"]
---
# Skill: VATE Legal Audit

## Purpose
Allows the OpenClaw Master Hub to delegate specialized legal due diligence to the VATE spoke.

## Intent Trigger
- "Run legal check on [Deal ID]"
- "Verify NDA for [Target]"
- "Check legal standing of [Deal]"

## Handoff Protocol (Targeted Brief)
The Hub must provide a JSON brief:
```json
{
  "target_id": "string",
  "objective": "string"
}
```

## Response Contract
VATE returns a verified legal report.
