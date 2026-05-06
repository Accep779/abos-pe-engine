---
name: "vate_comps"
description: "Market comparable transaction engine for PE deal context."
spoke_url: "http://localhost:8001/api/companies/{target_id}/comps"
required_scopes: ["mna:comps:read"]
---
# Skill: VATE Comps

## Purpose
Fetches similar transactions and exits to provide market context for a specific target.

## Intent Trigger
- "Show me comps for [Target]"
- "What are recent exits in [Sector]?"
- "Fetch market comparables for [Deal]"

## Response Contract
Returns a list of `ComparableExit` objects.
