---
name: "vate_radar"
description: "Autonomous M&A business listing extraction engine (Radar)."
spoke_url: "http://localhost:8001/api/v1/scrape/radar"
required_scopes: ["mna:radar:execute"]
---
# Skill: VATE Radar

## Purpose
Triggers a stealth scraping sweep across BizBuySell and other marketplaces to identify new acquisition targets.

## Intent Trigger
- "Start radar sweep"
- "Scrape BizBuySell for new deals"
- "Trigger business extraction"
- "Look for new HVAC businesses on the radar"

## Response Contract
Returns a status indicator and the number of verticals being swept.
