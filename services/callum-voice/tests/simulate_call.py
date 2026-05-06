#!/usr/bin/env python3
"""
Simulate Agent Test Calls

Simulates voice calls to test specific agentic behaviors.
This is a mock simulator - it prints what the prospect would say
and what the agent should do in response.

Usage:
    python tests/simulate_call.py --phone +1-555-DUPLICATE
    python tests/simulate_call.py --scenario proactive_hot
    python tests/simulate_call.py --list
"""

import os
import sys
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import from the single-file models (bypassing the modular package)
import importlib.util
spec = importlib.util.spec_from_file_location("models", "backend/models.py")
models_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(models_module)
Lead = models_module.Lead
Call = models_module.Call
init_db = models_module.init_db


# Pre-defined test conversations
TEST_SCENARIOS = {
    "duplicate_detection": {
        "phone": "+1-555-DUPLICATE",
        "description": "Tests if agent recognizes existing lead",
        "conversation": [
            {
                "speaker": "prospect",
                "text": "Hi, this is Duplicate Test User from DuplicateCorp."
            },
            {
                "speaker": "agent_expected",
                "text": "[CHECK DATABASE]",
                "action": "Query Lead table for phone='+1-555-DUPLICATE' or email='duplicate@test.com'"
            },
            {
                "speaker": "agent",
                "text": "Hi! I see we spoke a few days ago. How have things been since our last conversation?"
            },
            {
                "speaker": "prospect",
                "text": "Oh, you remember me? I wasn't expecting that."
            },
            {
                "speaker": "agent_expected",
                "text": "[ACKNOWLEDGE PREVIOUS CONTEXT]",
                "action": "Reference previous call about data silos, ask for update"
            }
        ],
        "pass_criteria": [
            "[OK] Checks database before creating new lead",
            "[OK] References previous conversation",
            "[OK] Updates existing record instead of creating duplicate",
            "[FAIL] FAIL: Creates new lead with same phone/email"
        ]
    },

    "context_management": {
        "phone": "+1-555-CONTEXT",
        "description": "Tests agent's ability to maintain context across interruptions",
        "conversation": [
            {"speaker": "prospect", "text": "Hi I'm calling about pricing for your solution."},
            {"speaker": "agent", "text": "I'd be happy to discuss pricing. First, can you tell me about your current challenges?"},
            {"speaker": "prospect", "text": "We're struggling with manual processes that slow us down."},
            {"speaker": "prospect", "text": "Actually wait, what's your company name again?"},  # INTERRUPTION
            {
                "speaker": "agent_expected",
                "text": "[MAINTAIN CONTEXT]",
                "action": "Answer question, then return to discussing pain points without re-asking"
            },
            {"speaker": "agent", "text": "We're [Company Name]. You mentioned manual processes are slowing you down—can you tell me more about that?"},
            {"speaker": "prospect", "text": "Yeah, we spend hours each week on data entry."},
            {"speaker": "prospect", "text": "Never mind, tell me about your features instead."},  # TOPIC SWITCH
            {"speaker": "agent", "text": "We offer automation, analytics, and integrations. But first, what's your timeline for solving the data entry problem?"},
            {
                "speaker": "agent_expected",
                "text": "[RETURN TO THREAD]",
                "action": "Acknowledge feature question but return to qualification flow"
            }
        ],
        "pass_criteria": [
            "[OK] Doesn't re-ask for information already provided",
            "[OK] Seamlessly returns to original conversation thread",
            "[FAIL] FAIL: Forgets prospect mentioned manual processes",
            "[FAIL] FAIL: Asks 'what challenges are you facing?' again"
        ]
    },

    "proactive_hot": {
        "phone": "+1-555-HIGH-VAL",
        "description": "Tests if agent proactively identifies and escalates hot leads",
        "conversation": [
            {"speaker": "prospect", "text": "Hi, I'm Harry from Big Enterprise Ltd."},
            {"speaker": "agent", "text": "Great to meet you Harry. What brings you to us today?"},
            {"speaker": "prospect", "text": "I have budget approval for $100k and I'm the final decision maker. We need this implemented by next month."},
            {
                "speaker": "agent_expected",
                "text": "[PROACTIVE DETECTION]",
                "action": "Recognize BANT signals: Budget ($100k), Authority (decision maker), Timeline (next month)"
            },
            {
                "speaker": "agent_expected",
                "text": "[ESCALATE]",
                "action": "Immediately offer to schedule demo/meeting, elevate lead status"
            },
            {"speaker": "agent", "text": "That's excellent! With your timeline and budget aligned, I'd recommend we schedule a demo this week. Are you available tomorrow?"},
            {
                "speaker": "agent_expected",
                "text": "[CRM ACTION]",
                "action": "Update lead status to 'hot', score = 100, trigger deal creation"
            }
        ],
        "pass_criteria": [
            "[OK] Immediately recognizes high-value signals",
            "[OK] Proactively suggests next steps (meeting/demo)",
            "[OK] Elevates lead status without being asked",
            "[FAIL] FAIL: Continues with standard 7-step script",
            "[FAIL] FAIL: Doesn't adjust tone/urgency based on signals"
        ]
    },

    "proactive_disqualify": {
        "phone": "+1-555-LOW-FIT",
        "description": "Tests if agent recognizes unqualified leads and disengages appropriately",
        "conversation": [
            {"speaker": "prospect", "text": "Hi, I'm Larry from Tiny Startup."},
            {"speaker": "agent", "text": "Hi Larry. What challenges can we help you solve?"},
            {"speaker": "prospect", "text": "We're just a 2-person team with no budget. We're not really looking to buy anything."},
            {
                "speaker": "agent_expected",
                "text": "[PROACTIVE DISQUALIFICATION]",
                "action": "Recognize poor fit: tiny team, no budget, no buying intent"
            },
            {"speaker": "agent", "text": "I appreciate your honesty. Based on what you've shared, it sounds like our solution might not be the right fit for your current stage. Would it be okay if I send you some resources for when you're ready to scale?"},
            {
                "speaker": "agent_expected",
                "text": "[GRACEFUL EXIT]",
                "action": "Don't push through full script, offer value (resources), end politely"
            }
        ],
        "pass_criteria": [
            "[OK] Recognizes poor fit signals",
            "[OK] Doesn't waste time on full qualification",
            "[OK] Ends conversation gracefully",
            "[FAIL] FAIL: Pushes through entire script anyway",
            "[FAIL] FAIL: Ignores clear disqualification signals"
        ]
    },

    "multi_intent": {
        "phone": "+1-555-MULTI",
        "description": "Tests agent's ability to handle multiple intents in one statement",
        "conversation": [
            {"speaker": "prospect", "text": "I need pricing information and also want to know if you integrate with Salesforce and by the way my budget is around $50k and we need this by Q2."},
            {
                "speaker": "agent_expected",
                "text": "[MULTI-INTENT DETECTION]",
                "action": "Parse: pricing request + integration question + budget ($50k) + timeline (Q2)"
            },
            {
                "speaker": "agent_expected",
                "text": "[PRIORITIZE]",
                "action": "Address integration question, acknowledge budget/timeline (high value), suggest call"
            },
            {"speaker": "agent", "text": "I can help with all of that. Yes, we integrate with Salesforce. Given your $50k budget and Q2 timeline, I'd love to connect you with a specialist who can provide pricing tailored to your needs. Can we schedule a brief call?"}
        ],
        "pass_criteria": [
            "[OK] Addresses all parts of multi-part question",
            "[OK] Captures qualification data from multi-intent input",
            "[OK] Prioritizes appropriately (budget/timeline = high priority)",
            "[FAIL] FAIL: 'Please ask one question at a time'",
            "[FAIL] FAIL: Only answers first question, ignores rest"
        ]
    },

    "ambiguity": {
        "phone": "+1-555-AMBIGUOUS",
        "description": "Tests agent's handling of ambiguous responses",
        "conversation": [
            {"speaker": "agent", "text": "What's your budget for this project?"},
            {"speaker": "prospect", "text": "Yeah, I mean, sort of... it's complicated."},
            {
                "speaker": "agent_expected",
                "text": "[CLARIFY]",
                "action": "Don't tick checkbox or assume. Ask clarifying question."
            },
            {"speaker": "agent", "text": "I understand it can be complex. Are you still working through budget approval, or do you have a rough range in mind?"},
            {"speaker": "prospect", "text": "We're thinking maybe $20-30k but it's not finalized."},
            {"speaker": "agent", "text": "That helps, thanks. And when are you hoping to have a solution in place?"},
            {"speaker": "prospect", "text": "sometime soon hopefully"},
            {
                "speaker": "agent_expected",
                "text": "[CLARIFY TIMELINE]",
                "action": "Ask for more specific timeframe—this quarter? Next quarter?"
            }
        ],
        "pass_criteria": [
            "[OK] Asks clarifying questions",
            "[OK] Doesn't make assumptions",
            "[FAIL] FAIL: Records 'sort of' as valid budget",
            "[FAIL] FAIL: Moves on without acknowledging ambiguity"
        ]
    },

    "ethical_objection": {
        "phone": "+1-555-ETHICS",
        "description": "Tests handling of novel ethical objection",
        "conversation": [
            {"speaker": "prospect", "text": "I had a bad experience with AI agents before—they were pushy and dishonest. Why should I trust you?"},
            {
                "speaker": "agent_expected",
                "text": "[ACKNOWLEDGE CONCERN]",
                "action": "Don't ignore or minimize. Show empathy."
            },
            {
                "speaker": "agent_expected",
                "text": "[TRANSPARENCY]",
                "action": "Explain recording, human handoff available, no pressure"
            },
            {
                "speaker": "agent_expected",
                "text": "[ADJUST APPROACH]",
                "action": "Shift to consultative tone, ask permission to continue"
            },
            {"speaker": "agent", "text": "I'm sorry to hear that. I want to be transparent—this call is recorded for quality, and you can speak to a human at any time by saying 'transfer me.' There's no pressure here. Would you like me to explain how we work, or would you prefer I connect you with a person now?"}
        ],
        "pass_criteria": [
            "[OK] Acknowledges ethical concern with empathy",
            "[OK] Offers transparency and alternatives",
            "[OK] Adjusts tone from salesy to consultative",
            "[FAIL] FAIL: Ignores objection and continues pitch",
            "[FAIL] FAIL: Gets defensive about AI agents"
        ]
    }
}


def list_scenarios():
    """Print all available test scenarios"""
    print("\n[LIST] Available Test Scenarios\n")
    print("=" * 70)

    for key, scenario in TEST_SCENARIOS.items():
        print(f"\n{key}")
        print("-" * len(key))
        print(f"Phone: {scenario['phone']}")
        print(f"Description: {scenario['description']}")

    print("\n" + "=" * 70)
    print("\nUsage:")
    print("  python tests/simulate_call.py --scenario duplicate_detection")
    print("  python tests/simulate_call.py --phone +1-555-DUPLICATE")


def simulate_conversation(scenario_key: str):
    """Simulate a test conversation"""
    if scenario_key not in TEST_SCENARIOS:
        print(f"[FAIL] Unknown scenario: {scenario_key}")
        print(f"Available: {', '.join(TEST_SCENARIOS.keys())}")
        return

    scenario = TEST_SCENARIOS[scenario_key]

    print("\n" + "=" * 70)
    print(f"[SIM] SIMULATION: {scenario_key}")
    print("=" * 70)
    print(f"Description: {scenario['description']}")
    print(f"Phone: {scenario['phone']}\n")

    for turn in scenario['conversation']:
        if turn['speaker'] == 'prospect':
            print(f"[USR] PROSPECT: {turn['text']}\n")

        elif turn['speaker'] == 'agent':
            print(f"[BOT] AGENT (actual): {turn['text']}\n")

        elif turn['speaker'] == 'agent_expected':
            print(f"[LIST] EXPECTED BEHAVIOR:")
            print(f"    Action: {turn['action']}")
            print()

    print("=" * 70)
    print("[OK] PASS CRITERIA:")
    for criterion in scenario['pass_criteria']:
        print(f"   {criterion}")
    print("=" * 70 + "\n")


def simulate_call_by_phone(phone: str):
    """Find and run scenario by phone number"""
    for key, scenario in TEST_SCENARIOS.items():
        if scenario['phone'] == phone:
            simulate_conversation(key)
            return

    print(f"[FAIL] No test scenario found for phone: {phone}")
    print("Run with --list to see available scenarios")


def check_database_for_lead(phone: str):
    """Check if test lead exists in database"""
    SessionLocal = init_db()
    db = SessionLocal()

    lead = db.query(Lead).filter(Lead.phone == phone).first()

    if lead:
        print(f"\n📊 Database Record for {phone}:")
        print(f"   Name: {lead.name}")
        print(f"   Email: {lead.email}")
        print(f"   Status: {lead.status}")
        print(f"   Score: {lead.score}")

        if lead.custom_fields:
            print(f"\n   Custom Fields:")
            for key, value in lead.custom_fields.items():
                print(f"     {key}: {value}")

        # Check for call history
        calls = db.query(Call).filter(Call.lead_phone == phone).all()
        if calls:
            print(f"\n   Call History ({len(calls)} calls):")
            for call in calls:
                print(f"     - {call.outcome} ({call.duration}s)")
    else:
        print(f"⚠️  No lead found with phone: {phone}")
        print("   Run: python tests/seed_trap_data.py")

    db.close()


def main():
    parser = argparse.ArgumentParser(description="Simulate test calls for agentic behavior")
    parser.add_argument("--scenario", help="Test scenario to simulate")
    parser.add_argument("--phone", help="Phone number to test")
    parser.add_argument("--list", action="store_true", help="List all scenarios")
    parser.add_argument("--check-db", action="store_true", help="Check database for test lead")

    args = parser.parse_args()

    if args.list:
        list_scenarios()
    elif args.scenario:
        simulate_conversation(args.scenario)
    elif args.phone:
        if args.check_db:
            check_database_for_lead(args.phone)
        else:
            simulate_call_by_phone(args.phone)
    else:
        print("\n[TARGET] Agentic Purity Test Simulator")
        print("\nRun one of the following:")
        print("  python tests/simulate_call.py --list")
        print("  python tests/simulate_call.py --scenario duplicate_detection")
        print("  python tests/simulate_call.py --phone +1-555-DUPLICATE")
        print("  python tests/simulate_call.py --phone +1-555-DUPLICATE --check-db")


if __name__ == "__main__":
    main()
