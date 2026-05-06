---
name: "vate_valuation"
description: "AI-powered company valuation using industry multiples and comparable exits."
spoke_url: "http://localhost:8001/api/companies/{target_id}/valuation"
required_scopes: ["mna:valuation:read"]
---
# Skill: VATE Valuation

## Purpose
Enables the Hub to request a rapid, data-driven enterprise valuation for a specific target company.

## Intent Trigger
- "What is [Target] worth?"
- "Get a valuation for [Deal ID]"
- "Run valuation engine on [Company]"

## Response Contract
Returns a `ValuationEstimate` object:
```json
{
  "estimate": {
    "lower_bound": "number",
    "upper_bound": "number",
    "drivers": ["string"]
  }
}
```
