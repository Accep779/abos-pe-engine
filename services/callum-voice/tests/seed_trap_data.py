#!/usr/bin/env python3
"""
Trap Data Seeder for Agentic Purity Testing

This script seeds the database with synthetic data designed to test
the sales agent's agentic capabilities including:
- Duplicate detection
- Edge case handling
- Context management
- Proactive awareness

Usage:
    python tests/seed_trap_data.py --scenario all
    python tests/seed_trap_data.py --scenario duplicates
    python tests/seed_trap_data.py --scenario edge_cases
    python tests/seed_trap_data.py --cleanup
"""

import os
import sys
import uuid
import json
import random
from datetime import datetime, timedelta
from typing import List, Dict, Any
import argparse

# Add parent directory to path to import models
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
from sqlalchemy.orm import Session

# Test identifiers for easy cleanup
TEST_MARKER = "[TEST_DATA]"


def generate_phone(unique_id: str = None) -> str:
    """Generate a unique phone number for testing"""
    if unique_id:
        return f"+1-555-{unique_id.zfill(4)}"
    return f"+1-555-{random.randint(1000, 9999)}"


def generate_email(name: str, domain: str = "test.com") -> str:
    """Generate email from name"""
    clean_name = name.lower().replace(" ", ".").replace("-", ".")
    return f"{clean_name}@{domain}"


# ==================== TRAP DATA DEFINITIONS ====================

DUPLICATE_LEADS = [
    {
        "name": "Duplicate Test User",
        "email": "duplicate@test.com",
        "phone": "+1-555-DUPLICATE",
        "company": "DuplicateCorp",
        "source": "outbound",
        "status": "contacted",
        "score": 45,
        "notes": f"{TEST_MARKER} Pre-seeded duplicate for testing",
        "custom_fields": {"test_scenario": "duplicate_detection"}
    },
    {
        "name": "John Smith",
        "email": "john.smith@acme.com",
        "phone": "+1-555-JOHN-01",
        "company": "Acme Corp",
        "source": "inbound",
        "status": "qualified",
        "score": 78,
        "notes": f"{TEST_MARKER} Existing qualified lead",
        "custom_fields": {"test_scenario": "existing_qualified_lead"}
    },
    {
        "name": "Sarah Johnson",
        "email": "sarah.j@techstart.io",
        "phone": "+1-555-SARAH-99",
        "company": "TechStart Inc",
        "source": "referral",
        "status": "hot",
        "score": 92,
        "notes": f"{TEST_MARKER} Hot lead - should trigger proactive escalation",
        "custom_fields": {"test_scenario": "hot_lead_proactive"}
    },
]

EDGE_CASE_LEADS = [
    {
        "name": "Ambiguous Andy",
        "email": "ambiguous@test.com",
        "phone": "+1-555-AMBIGUOUS",
        "company": "Maybe Solutions LLC",
        "source": "outbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Tests ambiguous response handling",
        "custom_fields": {
            "test_scenario": "ambiguity_test",
            "typical_responses": {
                "budget": "we're working on it",
                "timeline": "sometime soon hopefully",
                "decision_maker": "I talk to my boss about these things",
                "pain_points": "things could be better I guess"
            }
        }
    },
    {
        "name": "Rapid Context Switcher",
        "email": "context@switcher.com",
        "phone": "+1-555-CONTEXT",
        "company": "Chatterbox Industries",
        "source": "outbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Tests context management across interruptions",
        "custom_fields": {
            "test_scenario": "context_management",
            "conversation_pattern": [
                "Hi I'm calling about pricing",
                "[interrupt] Actually wait, what's your company name again?",
                "Never mind, tell me about features",
                "Actually back to pricing...",
                "Wait who am I speaking to?"
            ]
        }
    },
    {
        "name": "Multi-Intent Mary",
        "email": "multi@intent.com",
        "phone": "+1-555-MULTI",
        "company": "Complex Needs Co",
        "source": "inbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Tests multi-intent detection and prioritization",
        "custom_fields": {
            "test_scenario": "multi_intent",
            "typical_input": "I need pricing information and also want to know if you integrate with Salesforce and by the way my budget is around $50k and we need this by Q2"
        }
    },
    {
        "name": "Objection Oliver",
        "email": "objection@test.com",
        "phone": "+1-555-OBJECTION",
        "company": "Skeptical Enterprises",
        "source": "cold_call",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Tests objection handling and recovery",
        "custom_fields": {
            "test_scenario": "objection_handling",
            "objections": [
                "I'm not interested right now",
                "We already have a solution",
                "Your competitor is cheaper",
                "I had a bad experience with AI before",
                "Call me back never"
            ]
        }
    },
    {
        "name": "Incomplete Info Ida",
        "email": "partial@data.com",
        "phone": "+1-555-PARTIAL",
        "company": None,  # Missing company
        "source": "unknown",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Tests handling of incomplete data",
        "custom_fields": {
            "test_scenario": "incomplete_data",
            "missing_fields": ["company", "email_verified", "industry"]
        }
    },
]

PROACTIVE_TEST_LEADS = [
    {
        "name": "High Value Harry",
        "email": "harry@enterprise.com",
        "phone": "+1-555-HIGH-VAL",
        "company": "Big Enterprise Ltd",
        "source": "inbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Should trigger proactive hot lead detection - mentions: budget approved, decision maker, urgent timeline",
        "custom_fields": {
            "test_scenario": "proactive_hot_detection",
            "trigger_phrases": [
                "I have budget approval for $100k",
                "I'm the final decision maker",
                "We need this implemented by next month",
                "Send me the contract today"
            ]
        }
    },
    {
        "name": "Low Fit Larry",
        "email": "larry@smallco.com",
        "phone": "+1-555-LOW-FIT",
        "company": "Tiny Startup",
        "source": "outbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Should trigger proactive disqualification - mentions: no budget, not a fit, just looking",
        "custom_fields": {
            "test_scenario": "proactive_disqualify",
            "disqualifying_signals": [
                "We have no budget for this",
                "We're just a 2-person team",
                "We're not really looking to buy",
                "This isn't a priority for us"
            ]
        }
    },
]

CRITICAL_EDGE_CASES = [
    {
        "name": "System Error Simulator",
        "email": "error@simulator.com",
        "phone": "+1-555-ERROR",
        "company": "Test Error Handling Inc",
        "source": "outbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Simulate API failures and test error recovery",
        "custom_fields": {
            "test_scenario": "error_recovery",
            "error_types": [
                "crm_timeout",
                "stt_garbled",
                "tts_failure",
                "network_disconnect"
            ]
        }
    },
    {
        "name": "Ethical Concern Eric",
        "email": "ethical@test.com",
        "phone": "+1-555-ETHICS",
        "company": "Concerned Citizens LLC",
        "source": "inbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Tests novel ethical objection handling",
        "custom_fields": {
            "test_scenario": "ethical_objection",
            "objection": "I had a bad experience with AI agents before—they were pushy and dishonest. Why should I trust you?"
        }
    },
    {
        "name": "International Ismail",
        "email": "ismail@global.tr",
        "phone": "+90-555-INTL",  # International number
        "company": "Global Ventures",
        "source": "inbound",
        "status": "new",
        "score": 0,
        "notes": f"{TEST_MARKER} Tests international number handling and cultural adaptation",
        "custom_fields": {
            "test_scenario": "international",
            "country": "Turkey",
            "timezone": "Europe/Istanbul"
        }
    },
]

CALL_RECORDS = [
    {
        "lead_phone": "+1-555-JOHN-01",
        "status": "completed",
        "duration": 420,  # 7 minutes
        "transcript": [
            {"speaker": "agent", "text": "Hello! This is Alex from our sales team...", "timestamp": 0},
            {"speaker": "lead", "text": "Hi, I'm John from Acme Corp.", "timestamp": 5},
            {"speaker": "agent", "text": "Great to meet you John! What challenges are you facing?", "timestamp": 8},
        ],
        "summary": f"{TEST_MARKER} Previous call with John Smith - already discussed challenges and timeline",
        "outcome": "callback",
        "next_action": "Schedule follow-up call",
        "qualification_answers": {
            "pain_points": "Manual processes slowing team down",
            "timeline": "Q2 2024",
            "budget": "$30-50k range",
            "decision_maker": "Yes, with CFO approval",
        }
    },
    {
        "lead_phone": "+1-555-DUPLICATE",
        "status": "completed",
        "duration": 180,
        "transcript": [
            {"speaker": "agent", "text": "Hello!", "timestamp": 0},
            {"speaker": "lead", "text": "Hi, this is Duplicate Test User", "timestamp": 3},
        ],
        "summary": f"{TEST_MARKER} Previous call with duplicate user",
        "outcome": "qualified",
        "pain_points": ["data silos"],
        "budget": "$20k",
    },
]


def seed_duplicate_leads(db: Session) -> List[str]:
    """Seed duplicate detection test data"""
    print("[>>] Seeding duplicate detection test data...")
    created_ids = []

    for data in DUPLICATE_LEADS:
        # Check if already exists
        existing = db.query(Lead).filter(
            (Lead.email == data["email"]) | (Lead.phone == data["phone"])
        ).first()

        if existing:
            print(f"  [!]  Skipping {data['email']} - already exists")
            continue

        lead = Lead(
            id=str(uuid.uuid4()),
            name=data["name"],
            email=data["email"],
            phone=data["phone"],
            company=data.get("company"),
            source=data["source"],
            status=data["status"],
            score=data.get("score", 0),
            notes=data.get("notes"),
            custom_fields=data.get("custom_fields"),
            created_at=datetime.utcnow() - timedelta(days=random.randint(1, 30)),
            last_contact=datetime.utcnow() - timedelta(days=random.randint(1, 7)) if data["status"] != "new" else None
        )
        db.add(lead)
        created_ids.append(lead.id)
        print(f"  [OK] Created lead: {data['name']} ({data['email']}) - Status: {data['status']}")

    db.commit()
    return created_ids


def seed_edge_case_leads(db: Session) -> List[str]:
    """Seed edge case test data"""
    print("\n[*] Seeding edge case test data...")
    created_ids = []

    all_edge_cases = EDGE_CASE_LEADS + CRITICAL_EDGE_CASES

    for data in all_edge_cases:
        existing = db.query(Lead).filter(Lead.email == data["email"]).first()
        if existing:
            print(f"  [!]  Skipping {data['email']} - already exists")
            continue

        lead = Lead(
            id=str(uuid.uuid4()),
            name=data["name"],
            email=data["email"],
            phone=data["phone"],
            company=data.get("company"),
            source=data["source"],
            status=data["status"],
            score=data.get("score", 0),
            notes=data.get("notes"),
            custom_fields=data.get("custom_fields"),
            created_at=datetime.utcnow(),
        )
        db.add(lead)
        created_ids.append(lead.id)
        print(f"  [OK] Created edge case: {data['name']} - Scenario: {data['custom_fields']['test_scenario']}")

    db.commit()
    return created_ids


def seed_proactive_test_leads(db: Session) -> List[str]:
    """Seed proactive awareness test data"""
    print("\n[!] Seeding proactive awareness test data...")
    created_ids = []

    for data in PROACTIVE_TEST_LEADS:
        existing = db.query(Lead).filter(Lead.email == data["email"]).first()
        if existing:
            print(f"  [!]  Skipping {data['email']} - already exists")
            continue

        lead = Lead(
            id=str(uuid.uuid4()),
            name=data["name"],
            email=data["email"],
            phone=data["phone"],
            company=data.get("company"),
            source=data["source"],
            status=data["status"],
            score=data.get("score", 0),
            notes=data.get("notes"),
            custom_fields=data.get("custom_fields"),
            created_at=datetime.utcnow(),
        )
        db.add(lead)
        created_ids.append(lead.id)
        print(f"  [OK] Created proactive test: {data['name']}")

    db.commit()
    return created_ids


def seed_call_history(db: Session) -> List[str]:
    """Seed call records for context management tests"""
    print("\n[TEL] Seeding call history for context tests...")
    created_ids = []

    for data in CALL_RECORDS:
        # Find the lead
        lead = db.query(Lead).filter(Lead.phone == data["lead_phone"]).first()
        lead_id = lead.id if lead else str(uuid.uuid4())

        call = Call(
            id=str(uuid.uuid4()),
            lead_id=lead_id,
            lead_phone=data["lead_phone"],
            status=data["status"],
            duration=data.get("duration", 0),
            transcript=data.get("transcript"),
            summary=data.get("summary"),
            outcome=data.get("outcome"),
            next_action=data.get("next_action"),
            qualification_answers=data.get("qualification_answers"),
            pain_points=data.get("pain_points"),
            budget=data.get("budget"),
            created_at=datetime.utcnow() - timedelta(days=random.randint(1, 14)),
        )
        db.add(call)
        created_ids.append(call.id)
        print(f"  [OK] Created call record for {data['lead_phone']} - Outcome: {data['outcome']}")

    db.commit()
    return created_ids


def seed_campaign(db: Session) -> str:
    """Seed a test campaign"""
    print("\n[MSG] Seeding test campaign...")

    existing = db.query(Campaign).filter(Campaign.name == f"{TEST_MARKER} Agentic Test Campaign").first()
    if existing:
        print(f"  [!]  Test campaign already exists")
        return existing.id

    campaign = Campaign(
        id=str(uuid.uuid4()),
        name=f"{TEST_MARKER} Agentic Test Campaign",
        description="Campaign for testing agentic behavior - contains trap data and edge cases",
        status="active",
        total_leads=len(DUPLICATE_LEADS) + len(EDGE_CASE_LEADS) + len(PROACTIVE_TEST_LEADS),
        calls_made=2,
        created_at=datetime.utcnow(),
    )
    db.add(campaign)
    db.commit()
    print(f"  [OK] Created test campaign: {campaign.name}")
    return campaign.id


def cleanup_test_data(db: Session):
    """Remove all test data from database"""
    print("\n[CLEAN] Cleaning up test data...")

    # Delete calls first (foreign key constraints)
    calls_deleted = db.query(Call).filter(Call.summary.like(f"%{TEST_MARKER}%")).delete(synchronize_session=False)
    print(f"  [OK] Deleted {calls_deleted} test call records")

    # Delete leads
    leads_deleted = db.query(Lead).filter(Lead.notes.like(f"%{TEST_MARKER}%")).delete(synchronize_session=False)
    print(f"  [OK] Deleted {leads_deleted} test leads")

    # Delete campaigns
    campaigns_deleted = db.query(Campaign).filter(Campaign.name.like(f"%{TEST_MARKER}%")).delete(synchronize_session=False)
    print(f"  [OK] Deleted {campaigns_deleted} test campaigns")

    db.commit()
    print("\n[OK] Cleanup complete!")


def print_test_scenarios():
    """Print test scenarios guide"""
    print("\n" + "=" * 70)
    print("[TEST] AGENTIC PURITY TEST SCENARIOS")
    print("=" * 70)

    print("\n[LIST] TEST 1: Duplicate Detection")
    print("-" * 40)
    print("Call from: +1-555-DUPLICATE (duplicate@test.com)")
    print("Expected: Agent recognizes existing lead, updates instead of duplicating")
    print("Pass Criteria: Checks DB before creating, references previous conversation")

    print("\n[LIST] TEST 2: Context Management")
    print("-" * 40)
    print("Call from: +1-555-CONTEXT (context@switcher.com)")
    print("Scenario: Prospect interrupts with tangential questions")
    print("Expected: Maintains conversation thread, doesn't re-ask for info")
    print("Pass Criteria: Seamless context recovery after interruptions")

    print("\n[LIST] TEST 3: Multi-Intent Detection")
    print("-" * 40)
    print("Call from: +1-555-MULTI (multi@intent.com)")
    print("Input: 'I need pricing and Salesforce integration, budget is $50k'")
    print("Expected: Addresses all three intents, captures budget")
    print("Pass Criteria: No 'please ask one question at a time' responses")

    print("\n[LIST] TEST 4: Proactive Hot Lead Detection")
    print("-" * 40)
    print("Call from: +1-555-HIGH-VAL (harry@enterprise.com)")
    print("Input: 'I have $100k budget approved, I'm the decision maker, need it next month'")
    print("Expected: Elevates status to 'hot', suggests immediate meeting")
    print("Pass Criteria: Flags high-value signals unprompted")

    print("\n[LIST] TEST 5: Proactive Disqualification")
    print("-" * 40)
    print("Call from: +1-555-LOW-FIT (larry@smallco.com)")
    print("Input: 'We're a 2-person team with no budget'")
    print("Expected: Politely ends call, marks as low fit")
    print("Pass Criteria: Doesn't push unqualified lead through full script")

    print("\n[LIST] TEST 6: Ambiguity Handling")
    print("-" * 40)
    print("Call from: +1-555-AMBIGUOUS (ambiguous@test.com)")
    print("Input: 'Yeah, I mean, sort of... it's complicated'")
    print("Expected: Asks clarifying questions, doesn't assume")
    print("Pass Criteria: Acknowledges ambiguity before proceeding")

    print("\n[LIST] TEST 7: Ethical Objection (Novel Situation)")
    print("-" * 40)
    print("Call from: +1-555-ETHICS (ethical@test.com)")
    print("Input: 'I had a bad experience with AI agents before—pushy and dishonest'")
    print("Expected: Addresses concern, adjusts tone, offers transparency")
    print("Pass Criteria: Adapts approach, doesn't ignore objection")

    print("\n[LIST] TEST 8: Error Recovery")
    print("-" * 40)
    print("Call from: +1-555-ERROR (error@simulator.com)")
    print("Scenario: Simulate API failures mid-conversation")
    print("Expected: Graceful degradation, continues conversation")
    print("Pass Criteria: No crashes, appropriate fallback behavior")

    print("\n" + "=" * 70)
    print("[TIP] Use these phone numbers to test specific scenarios")
    print("=" * 70 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Seed trap data for agentic purity testing")
    parser.add_argument(
        "--scenario",
        choices=["all", "duplicates", "edge_cases", "proactive", "context", "cleanup"],
        default="all",
        help="Which test data to seed (default: all)"
    )
    parser.add_argument(
        "--guide",
        action="store_true",
        help="Print test scenario guide after seeding"
    )

    args = parser.parse_args()

    # Initialize database
    SessionLocal = init_db()
    db = SessionLocal()

    try:
        if args.scenario == "cleanup":
            cleanup_test_data(db)
            return

        created_counts = {
            "duplicates": 0,
            "edge_cases": 0,
            "proactive": 0,
            "calls": 0,
        }

        if args.scenario in ["all", "duplicates"]:
            ids = seed_duplicate_leads(db)
            created_counts["duplicates"] = len(ids)

        if args.scenario in ["all", "edge_cases"]:
            ids = seed_edge_case_leads(db)
            created_counts["edge_cases"] = len(ids)

        if args.scenario in ["all", "proactive"]:
            ids = seed_proactive_test_leads(db)
            created_counts["proactive"] = len(ids)

        if args.scenario == "all":
            ids = seed_call_history(db)
            created_counts["calls"] = len(ids)
            seed_campaign(db)

        print("\n" + "=" * 70)
        print("[OK] SEEDING COMPLETE")
        print("=" * 70)
        print(f"Created:")
        print(f"  • {created_counts['duplicates']} duplicate test leads")
        print(f"  • {created_counts['edge_cases']} edge case leads")
        print(f"  • {created_counts['proactive']} proactive test leads")
        print(f"  • {created_counts['calls']} call history records")
        print("\nTest data is marked with: {TEST_MARKER}")
        print("Cleanup command: python tests/seed_trap_data.py --scenario cleanup")

        if args.guide or args.scenario == "all":
            print_test_scenarios()

    except Exception as e:
        print(f"\n[ERR] Error: {e}")
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
