# AI Workflow Automation Tools

This directory contains scripts to automate and harden the development workflow for the aBOS PE Engine.

## 🛠️ Tools

### 1. `generate_pr.py`
Generates a Markdown pull request description by analyzing staged git changes.
**Usage:** `python generate_pr.py`

### 2. `ai_review.py`
Performs a sanity check on the codebase for:
- PII leakage (missing scrubbing in sensitive areas)
- Insecure crypto patterns (HS256 vs RS256)
- Workflow durability (Temporal best practices)
**Usage:** `python ai_review.py`

### 3. `audit_docs.py`
Ensures that `ARCHITECTURE.md` and `README.md` remain consistent and follow AI-Native standards.
**Usage:** `python audit_docs.py`

---
*These tools align the project with Level 2 (Script-Based) and Level 3 (Event-Driven) automation hierarchies.*
