═══════════════════════════════════════════════
           MLP CONTRACT — aBOS PE Engine
         Generated: February 25, 2026
         Status: LOCKED
═══════════════════════════════════════════════

NORTH STAR (Core Value Loop):
"The product is able to go from finding a business, completing the pipeline, and getting it acquired, handling 90% of the work."

LAUNCH DEFINITION:
This product ships when every SHIP_BLOCKER is resolved.
Nothing else is added. Nothing else is fixed. It ships.

─────────────────────────────────────────────
SHIP_BLOCKERS ✈️  — Fix these. Nothing else.
─────────────────────────────────────────────
[x] BLOCKER-001: `apps/command-center` & `bizbuysell_radar.py` — No Trigger Mechanism — RESOLVED. Added "TRIGGER RADAR" button to the Executive Overview dashboard.
[x] BLOCKER-002: `deals/temporal/signal` — Infinite Hang on NDA — RESOLVED. Added signal proxy to `voltagent-service` and "SIMULATE NDA" button to Pipeline.
[x] BLOCKER-003: `deals/temporal/signal` — Infinite Hang on Funding — RESOLVED. Added "Closing" stage and "CONFIRM FUNDING" button to Pipeline.

─────────────────────────────────────────────
POST_LAUNCH 🔜  — Real. Valid. Not now.
─────────────────────────────────────────────
- Real DocuSign Integration — Currently falling back to simple mock emails. Very valuable, but mocked emails are enough for the first 5 test users.
- Live Webhooks for Signatures — Waiting for real external webhooks instead of manual UI override buttons.
- Complex Deal Scoring — Refining the Anthropics AI prompts to be more sophisticated. Fast and dirty LLM answers work for V1.
- `scan.py` Dead Stock removal — Ignore this legacy eCommerce code completely until post-launch cleanup.
- CRM integrations (HubSpot/Salesforce syncs) for leads that fail acquisition.

─────────────────────────────────────────────  
NEVER_V1 🚫  — Do not touch until v2.
─────────────────────────────────────────────
- Real-time bank account routing and wire transfer automation.

─────────────────────────────────────────────
LAUNCH CHECKLIST (complete after all BLOCKERs fixed)
─────────────────────────────────────────────
[ ] All SHIP_BLOCKERs resolved and tested manually
[ ] New user can complete the Core Value Loop start to finish
[ ] App does not crash during the Core Path
[ ] Basic error message shown if something fails (not a blank screen)
[ ] You can onboard the first 5 users TODAY

═══════════════════════════════════════════════
CONTRACT LOCKED. You build SHIP_BLOCKERs. You ship.
Anything else is scope creep. Full stop.
═══════════════════════════════════════════════
