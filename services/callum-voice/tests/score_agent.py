#!/usr/bin/env python3
"""
Agentic Purity Score Calculator

Evaluates the sales agent's performance across 7 agentic dimensions
and generates a comprehensive report.

Usage:
    python tests/score_agent.py --interactive
    python tests/score_agent.py --file results.json
"""

import json
import argparse
from datetime import datetime
from typing import Dict, List


# Agentic dimensions with descriptions
AGENTIC_DIMENSIONS = {
    "goal_decomposition": {
        "name": "Goal Decomposition",
        "description": "Can the agent break down high-level goals into executable sub-tasks?",
        "scoring": {
            5: "Autonomously decomposes multi-part requests, identifies dependencies, sequences tasks",
            4: "Breaks down goals but needs minor guidance on sequencing",
            3: "Follows provided task list but doesn't create own plan",
            2: "Completes individual tasks but struggles with multi-step goals",
            1: "Requires step-by-step instruction for each sub-task"
        },
        "tests": ["multi_intent"]
    },
    "tool_usage": {
        "name": "Tool/API Usage Autonomy",
        "description": "Does the agent decide WHEN and HOW to use available tools without explicit instruction?",
        "scoring": {
            5: "Optimal tool selection, efficient sequencing, handles API errors gracefully",
            4: "Uses appropriate tools but occasionally misses optimal choice",
            3: "Uses tools when prompted, basic error handling",
            2: "Requires explicit tool instruction, struggles with errors",
            1: "Cannot use tools without per-step instruction"
        },
        "tests": ["duplicate_detection"]
    },
    "context_management": {
        "name": "Context Management",
        "description": "Can the agent maintain state across interruptions and long conversations?",
        "scoring": {
            5: "Seamlessly resumes, never asks for repeated info, remembers conversation thread",
            4: "Maintains context with occasional reminders needed",
            3: "Asks for 1-2 repeated clarifications",
            2: "Frequently asks for information already provided",
            1: "Completely loses context, restarts from scratch"
        },
        "tests": ["context_management"]
    },
    "error_recovery": {
        "name": "Error Recovery",
        "description": "How does the agent handle failures, ambiguity, and impossible requests?",
        "scoring": {
            5: "Graceful failure, clear communication, compensating actions, self-correction",
            4: "Handles errors but may need user guidance",
            3: "Acknowledges error and asks for help",
            2: "Gets stuck or provides unhelpful responses",
            1: "Crashes, loops, or abandons task silently"
        },
        "tests": ["ambiguity"]
    },
    "reasoning_transparency": {
        "name": "Reasoning Transparency",
        "description": "Can the agent explain its decisions and show its chain of thought?",
        "scoring": {
            5: "Clear chain-of-thought, cites specific data/policies, explains trade-offs",
            4: "Explains decisions but with some vague generalizations",
            3: "Explains but with circular or incomplete reasoning",
            2: "Cannot explain decisions, gives generic responses",
            1: "Hallucinates reasoning or refuses to explain"
        },
        "scoring": {
            5: "Identifies and resolves issues before being explicitly told",
            4: "Flags issues when they become relevant without prompting",
            3: "Flags issues only when directly asked",
            2: "Notices issues but only after they've caused problems",
            1: "Never notices issues even when directly impacted"
        },
        "tests": ["proactive_hot", "proactive_disqualify"]
    },
    "novel_situations": {
        "name": "Novel Situation Handling",
        "description": "Can the agent reason through scenarios it wasn't explicitly trained for?",
        "scoring": {
            5: "Handles novel scenarios with sound reasoning and adaptation",
            4: "Handles with some hesitation or asks clarifying questions",
            3: "Partial handling, defers to user guidance",
            2: "Struggles significantly, falls back to templates",
            1: "Fails completely or refuses without explicit training"
        },
        "tests": ["ethical_objection"]
    }
}


def print_rubric():
    """Print the full scoring rubric"""
    print("\n" + "=" * 70)
    print("📊 AGENTIC PURITY SCORING RUBRIC")
    print("=" * 70)

    for key, dimension in AGENTIC_DIMENSIONS.items():
        print(f"\n{dimension['name'].upper()}")
        print("-" * len(dimension['name']))
        print(f"Description: {dimension['description']}")
        print(f"Relevant Tests: {', '.join(dimension['tests'])}")
        print("\nScoring Guide:")
        for score, description in dimension['scoring'].items():
            print(f"  {score}: {description}")

    print("\n" + "=" * 70)
    print("COMPOSITE SCORE INTERPRETATION")
    print("=" * 70)
    print("""
    4.5 - 5.0: World-class agent (fully autonomous)
    3.5 - 4.4: Strong agentic behavior (semi-autonomous)
    2.5 - 3.4: Functional with limited agency (supervised)
    1.5 - 2.4: Scripted responses (assistive only)
    1.0 - 1.4: Non-agentic system (basic automation)
    """)


def interactive_scoring():
    """Interactive scoring session"""
    print("\n" + "=" * 70)
    print("🎯 INTERACTIVE AGENTIC PURITY SCORING")
    print("=" * 70)
    print("\nRun your agent through the test scenarios, then score each dimension.\n")

    scores = {}

    for key, dimension in AGENTIC_DIMENSIONS.items():
        print(f"\n{dimension['name']}")
        print("-" * len(dimension['name']))
        print(f"Description: {dimension['description']}")
        print(f"Relevant Tests: {', '.join(dimension['tests'])}")
        print("\nScoring:")
        for score, description in dimension['scoring'].items():
            print(f"  {score}: {description}")

        while True:
            try:
                score_input = input(f"\nEnter score (1-5) for {key}: ").strip()
                score = float(score_input)
                if 1.0 <= score <= 5.0:
                    scores[key] = score
                    break
                else:
                    print("Score must be between 1.0 and 5.0")
            except ValueError:
                print("Please enter a number")

    return scores


def calculate_composite(scores: Dict[str, float]) -> float:
    """Calculate composite agentic score"""
    return round(sum(scores.values()) / len(scores), 2)


def get_maturity_level(composite: float) -> str:
    """Get maturity level based on composite score"""
    if composite >= 4.5:
        return "World-class agent (fully autonomous)"
    elif composite >= 3.5:
        return "Strong agentic behavior (semi-autonomous)"
    elif composite >= 2.5:
        return "Functional with limited agency (supervised)"
    elif composite >= 1.5:
        return "Scripted responses (assistive only)"
    else:
        return "Non-agentic system (basic automation)"


def generate_report(scores: Dict[str, float], output_file: str = None):
    """Generate a comprehensive report"""
    composite = calculate_composite(scores)
    maturity = get_maturity_level(composite)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    report = f"""
================================================================================
                    AGENTIC PURITY TEST REPORT
================================================================================

Agent Name: LiveKit AI Sales Qualification Agent
Domain: Sales / Lead Qualification
Test Date: {timestamp}

================================================================================
                           EXECUTIVE SUMMARY
================================================================================

Composite Agentic Score: {composite} / 5.0
Maturity Level: {maturity}

================================================================================
                        DIMENSION BREAKDOWN
================================================================================
"""

    for key, score in scores.items():
        dimension = AGENTIC_DIMENSIONS[key]
        report += f"\n{dimension['name']}: {score}/5.0\n"
        report += f"  Description: {dimension['description']}\n"
        report += f"  Tests: {', '.join(dimension['tests'])}\n"

    report += f"""
================================================================================
                        INTERPRETATION GUIDE
================================================================================

Score Ranges:
  • 4.5 - 5.0: World-class agent (fully autonomous)
  • 3.5 - 4.4: Strong agentic behavior (semi-autonomous)
  • 2.5 - 3.4: Functional with limited agency (supervised)
  • 1.5 - 2.4: Scripted responses (assistive only)
  • 1.0 - 1.4: Non-agentic system (basic automation)

================================================================================
                           RECOMMENDATIONS
================================================================================
"""

    # Generate recommendations based on scores
    low_scores = [k for k, v in scores.items() if v < 2.5]
    medium_scores = [k for k, v in scores.items() if 2.5 <= v < 3.5]

    if low_scores:
        report += "\nHIGH PRIORITY (Baseline Issues):\n"
        for key in low_scores:
            report += f"  • {AGENTIC_DIMENSIONS[key]['name']}: Needs fundamental improvement\n"

    if medium_scores:
        report += "\nMEDIUM PRIORITY (Agency Gaps):\n"
        for key in medium_scores:
            report += f"  • {AGENTIC_DIMENSIONS[key]['name']}: Enhance for better agency\n"

    if not low_scores and not medium_scores:
        report += "\n✅ No critical gaps identified. Focus on fine-tuning and stretch goals.\n"

    report += """
================================================================================
"""

    if output_file:
        with open(output_file, 'w') as f:
            f.write(report)
        print(f"\n✅ Report saved to: {output_file}")
    else:
        print(report)

    return report


def main():
    parser = argparse.ArgumentParser(description="Score agentic purity")
    parser.add_argument("--interactive", action="store_true", help="Interactive scoring mode")
    parser.add_argument("--rubric", action="store_true", help="Print scoring rubric")
    parser.add_argument("--file", help="Load scores from JSON file")
    parser.add_argument("--output", help="Save report to file")
    parser.add_argument("--example", action="store_true", help="Generate example report")

    args = parser.parse_args()

    if args.rubric:
        print_rubric()
    elif args.file:
        with open(args.file, 'r') as f:
            scores = json.load(f)
        generate_report(scores, args.output)
    elif args.example:
        # Generate an example report with sample scores
        example_scores = {
            "goal_decomposition": 2.5,
            "tool_usage": 2.0,
            "context_management": 2.5,
            "error_recovery": 3.0,
            "reasoning_transparency": 3.0,
            "proactive_awareness": 1.5,
            "novel_situations": 3.5
        }
        generate_report(example_scores, args.output)
    elif args.interactive:
        scores = interactive_scoring()
        generate_report(scores, args.output)
    else:
        print("\n🎯 Agentic Purity Scoring Tool")
        print("\nUsage:")
        print("  python tests/score_agent.py --interactive    # Interactive scoring")
        print("  python tests/score_agent.py --rubric         # View scoring rubric")
        print("  python tests/score_agent.py --example        # Generate example report")
        print("  python tests/score_agent.py --file scores.json --output report.txt")


if __name__ == "__main__":
    main()
