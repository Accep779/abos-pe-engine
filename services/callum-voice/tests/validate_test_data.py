#!/usr/bin/env python3
"""
Test Data Validator

Validates that trap data was seeded correctly and is ready for testing.

Usage:
    python tests/validate_test_data.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import from the single-file models (bypassing the modular package)
import importlib.util
spec = importlib.util.spec_from_file_location("models", "backend/models.py")
models_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(models_module)
Lead = models_module.Lead
Call = models_module.Call
Campaign = models_module.Campaign
init_db = models_module.init_db

# Simple table formatter (no external deps needed)
def tabulate(data, headers, tablefmt="grid"):
    if not data:
        return "No data"
    # Calculate column widths
    widths = [len(h) for h in headers]
    for row in data:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))
    # Build table
    lines = []
    # Header
    lines.append(" | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)))
    lines.append("-" * (sum(widths) + 3 * (len(headers) - 1)))
    # Data
    for row in data:
        lines.append(" | ".join(str(cell).ljust(widths[i]) for i, cell in enumerate(row)))
    return "\n".join(lines)

TEST_MARKER = "[TEST_DATA]"


def validate_test_data():
    """Validate all test data exists and is properly configured"""
    SessionLocal = init_db()
    db = SessionLocal()

    print("[FIND] Validating Test Data\n")
    print("=" * 70)

    # Check leads
    test_leads = db.query(Lead).filter(Lead.notes.like(f"%{TEST_MARKER}%")).all()
    print(f"\n[DATA] Test Leads: {len(test_leads)}")

    if test_leads:
        lead_data = []
        for lead in test_leads:
            scenario = lead.custom_fields.get("test_scenario", "unknown") if lead.custom_fields else "unknown"
            lead_data.append([
                lead.name,
                lead.phone,
                lead.email,
                lead.status,
                scenario
            ])

        print(tabulate(
            lead_data,
            headers=["Name", "Phone", "Email", "Status", "Scenario"],
            tablefmt="grid"
        ))
    else:
        print("  [!]  No test leads found. Run: python tests/seed_trap_data.py")

    # Check calls
    test_calls = db.query(Call).filter(Call.summary.like(f"%{TEST_MARKER}%")).all()
    print(f"\n[TEL] Test Call Records: {len(test_calls)}")

    if test_calls:
        call_data = []
        for call in test_calls:
            call_data.append([
                call.lead_phone,
                call.status,
                call.outcome,
                f"{call.duration}s" if call.duration else "N/A"
            ])
        print(tabulate(
            call_data,
            headers=["Phone", "Status", "Outcome", "Duration"],
            tablefmt="grid"
        ))

    # Check campaigns
    test_campaigns = db.query(Campaign).filter(Campaign.name.like(f"%{TEST_MARKER}%")).all()
    print(f"\n[MSG] Test Campaigns: {len(test_campaigns)}")
    for campaign in test_campaigns:
        print(f"  * {campaign.name}")
        print(f"    Status: {campaign.status}")
        print(f"    Total Leads: {campaign.total_leads}")

    # Summary
    print("\n" + "=" * 70)
    print("[OK] Validation Complete")
    print("\nQuick Test Commands:")
    print("  # Test duplicate detection")
    print("  python -c \"import tests.simulate_call; tests.simulate_call.simulate_call('+1-555-DUPLICATE')\"")
    print("\n  # Test proactive hot lead")
    print("  python -c \"import tests.simulate_call; tests.simulate_call.simulate_call('+1-555-HIGH-VAL')\"")

    db.close()


if __name__ == "__main__":
    validate_test_data()
