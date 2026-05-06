---
name: "vate_financial_audit"
description: "Delegated specialized PE financial analysis (EBITDA, margins, OPEX anomalies)."
spoke_url: "http://localhost:8000/api/deals/trigger-financial"
required_scopes: ["mna:financial:read", "mna:financial:execute"]
---
# Skill: VATE Financial Audit

## Purpose
Allows the OpenClaw Master Hub to delegate specialized private equity financial analysis to the VATE spoke.

## Intent Trigger
- "Run financial audit on [Deal ID]"
- "Analyze margins for [Target]"
- "Detect anomalies in [Deal]"

## Handoff Protocol (Targeted Brief)
The Hub must provide a JSON brief:
```json
{
  "target_id": "string",
  "objective": "string",
  "search_keys": ["string"]
}
```

## Response Contract
VATE returns a structured audit result:
```json
{
  "findings": {
    "anomaly_detected": "boolean",
    "risk_rating": "string",
    "recommendation": "string"
  },
  "discovery_log": ["string"]
}
```
