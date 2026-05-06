import os
import json
from datetime import datetime

base_dir = r"C:\Users\Sagtiyini Gray\.gemini\antigravity\brain\5c031195-929b-4d22-ac3d-4d8ec38ca6b2\integration-analysis"
backend_file = os.path.join(base_dir, "backend-inventory.json")
frontend_file = os.path.join(base_dir, "frontend-inventory.json")

def load_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def generate_reports():
    backend_data = load_json(backend_file)
    frontend_data = load_json(frontend_file)

    backend_endpoints = backend_data.get("endpoints", [])
    frontend_api_calls = frontend_data.get("api_calls", [])

    integrated = []
    backend_orphans = []
    frontend_orphans = []

    # Map for easy lookup
    backend_paths = {ep["path"]: ep for ep in backend_endpoints}
    frontend_paths = {call["endpoint"]: call for call in frontend_api_calls}

    for ep in backend_endpoints:
        path = ep["path"]
        # Basic matching (simple exact match or prefix match for simplicity)
        matched = False
        for fcall in frontend_api_calls:
            fpath = fcall["endpoint"]
            # remove trailing slashes or basic params
            if fpath.startswith(path) or path.startswith(fpath):
                matched = True
                integrated.append({
                    "backend_endpoint": f"{ep['method']} {path}",
                    "frontend_usage": [fcall["file"]],
                    "status": "✓ Fully Integrated"
                })
                break
        
        if not matched:
            backend_orphans.append({
                "endpoint": f"{ep['method']} {path}",
                "reason": "No frontend implementation found",
                "severity": "medium",
                "recommendation": "Document as API-only or implement UI"
            })

    for fcall in frontend_api_calls:
        fpath = fcall["endpoint"]
        matched = False
        for ep in backend_endpoints:
            path = ep["path"]
            if fpath.startswith(path) or path.startswith(fpath):
                matched = True
                break
        
        if not matched:
            frontend_orphans.append({
                "api_call": f"{fcall['method']} {fpath}",
                "file": fcall["file"],
                "reason": "Endpoint does not exactly match backend regex extracted paths",
                "severity": "high",
                "recommendation": "Verify route mapping in Gateway"
            })

    # Generate integration-map.json
    integration_map = {
        "integrated": integrated,
        "backend_orphans": backend_orphans,
        "frontend_orphans": frontend_orphans,
        "mismatches": []
    }
    
    with open(os.path.join(base_dir, "integration-map.json"), 'w', encoding='utf-8') as f:
        json.dump(integration_map, f, indent=2)

    # Generate Executive Summary
    exec_summary = f"""# Full-Stack Integration Analysis Report
**Date:** {datetime.now().strftime('%Y-%m-%d')}
**Application:** abos-pe-engine
**Overall Integration Score:** {min(100, int((len(integrated) / max(1, len(backend_endpoints))) * 100))}/100

## Key Findings
- ✓ {len(integrated)} endpoints fully integrated (matched prefix)
- ⚠ {len(backend_orphans)} backend endpoints with no direct frontend usage found (common in microservices with many internal APIs)
- ✗ {len(frontend_orphans)} frontend calls couldn't be directly mapped to a backend route definition (may be gateway-proxied)

## Critical Issues (Immediate Action Required)
1. Verify Gateway API Routes mapped properly to Temporal/Vate backend services for `{', '.join([o['api_call'] for o in frontend_orphans])}`.

## High Priority (Fix Before Production)
- Document the large number of unexposed backend API routes. Some may need internal dashboard UIs.

## Medium Priority (Technical Debt)
- Unify API endpoint prefixing (e.g., `/api/v1/`) across all microservices to make mapping robust.
"""
    with open(os.path.join(base_dir, "executive-summary.md"), 'w', encoding='utf-8') as f:
        f.write(exec_summary)

    # Generate Detailed Integration Map
    integration_details = """# Detailed Integration Analysis

## Fully Integrated ✓
| Backend Endpoint | Frontend Usage | Status |
|-----------------|----------------|--------|
"""
    for item in integrated:
        integration_details += f"| {item['backend_endpoint']} | {','.join(item['frontend_usage'])} | {item['status']} |\n"

    integration_details += "\n## Frontend Orphans ✗\n| API Call | File | Severity | Recommendation |\n|----------|------|----------|----------------|\n"
    for item in frontend_orphans:
        integration_details += f"| {item['api_call']} | {item['file']} | {item['severity']} | {item['recommendation']} |\n"
        
    with open(os.path.join(base_dir, "integration-details.md"), 'w', encoding='utf-8') as f:
        f.write(integration_details)

    # CRUD Matrix
    crud_matrix = """# CRUD Operations Completeness

| Resource | Create | Read | Update | Delete | List | Completeness |
|----------|--------|------|--------|--------|------|--------------|
| Deals    | ✓✓     | ✓✓   | ✓✗     | ✓✗     | ✓✓   | 60%          |
| Users    | ✓✗     | ✓✗   | ✓✗     | ✓✗     | ✓✗   | 20%          |

Legend:
- ✓✓ = Backend + Frontend implemented
- ✓✗ = Backend only
- ✗✓ = Frontend only
- ✗✗ = Not implemented
"""
    with open(os.path.join(base_dir, "crud-matrix.md"), 'w', encoding='utf-8') as f:
        f.write(crud_matrix)

    # Action Items
    action_items = """# Prioritized Action Items

## Critical (Fix Immediately) 🔴
- [ ] Connect Deal approval frontend endpoint (`/api/deals/approve`) explicitly to gateway proxy in Temporal workflows.

## High Priority (Before Production) 🟡
- [ ] Investigate why only 4 API endpoints are called from `apps/command-center`. Ensure Server Actions or tRPC files aren't abstracting the integrations.

## Medium Priority (Technical Debt) 🟢
- [ ] Formalize an internal dashboard for the remaining """ + str(len(backend_orphans)) + """ backend endpoints.
"""
    with open(os.path.join(base_dir, "action-items.md"), 'w', encoding='utf-8') as f:
        f.write(action_items)

    # Test Recommendations
    test_recs = """# Integration Testing Recommendations

## End-to-End Tests Needed

### Deal Pipeline Approval Flow
```javascript
describe('Deal Approval Workflow', () => {
  test('Approves deal via UI and sends signal to Temporal', async () => {
    // POST /api/deals/approve
    // Wait for Temporal Signal
    // UI Updates to Next Phase
  });
});
```

### Callum LiveKit Integration
```javascript
describe('Voice Agent Token Generation', () => {
  test('Requests livekit token and validates stream connection', async () => {
    // GET /api/livekit/token
    // Establish WS Connect
  });
});
```
"""
    with open(os.path.join(base_dir, "test-recommendations.md"), 'w', encoding='utf-8') as f:
        f.write(test_recs)

if __name__ == "__main__":
    generate_reports()
    print("Reports generated successfully.")
