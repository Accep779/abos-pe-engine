#!/usr/bin/env python3
"""
Run All Agentic Purity Tests

Master script that runs the complete test suite:
1. Seeds test data
2. Validates data
3. Runs all simulations
4. Generates scoring report

Usage:
    python tests/run_all_tests.py
    python tests/run_all_tests.py --skip-seed    # Skip data seeding (use existing)
    python tests/run_all_tests.py --cleanup      # Cleanup after tests
"""

import os
import sys
import subprocess
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_command(cmd, description):
    """Run a command and show output"""
    print(f"\n{'=' * 70}")
    print(f"🚀 {description}")
    print('=' * 70)

    result = subprocess.run(cmd, shell=True, capture_output=False, text=True)

    if result.returncode != 0:
        print(f"\n❌ Failed: {description}")
        return False

    print(f"\n✅ Completed: {description}")
    return True


def main():
    parser = argparse.ArgumentParser(description="Run all agentic purity tests")
    parser.add_argument("--skip-seed", action="store_true", help="Skip data seeding")
    parser.add_argument("--cleanup", action="store_true", help="Cleanup after tests")
    parser.add_argument("--quick", action="store_true", help="Run quick tests only")

    args = parser.parse_args()

    print("\n" + "=" * 70)
    print("🧪 AGENTIC PURITY TEST SUITE")
    print("=" * 70)
    print("\nThis will run the complete test suite for your sales agent.")
    print("Make sure your database is configured and agent is ready to test.\n")

    results = []

    # Step 1: Seed test data
    if not args.skip_seed:
        success = run_command(
            "python tests/seed_trap_data.py --scenario all",
            "Seeding test data"
        )
        results.append(("Data Seeding", success))
    else:
        print("\n⏭️  Skipping data seeding...")

    # Step 2: Validate test data
    success = run_command(
        "python tests/validate_test_data.py",
        "Validating test data"
    )
    results.append(("Data Validation", success))

    if args.quick:
        # Quick mode: Only run a few key tests
        key_tests = [
            ("duplicate_detection", "Duplicate Detection"),
            ("proactive_hot", "Proactive Hot Lead Detection"),
        ]

        for test_key, test_name in key_tests:
            success = run_command(
                f"python tests/simulate_call.py --scenario {test_key}",
                f"Test: {test_name}"
            )
            results.append((test_name, success))
    else:
        # Full test suite
        all_tests = [
            ("duplicate_detection", "Duplicate Detection"),
            ("context_management", "Context Management"),
            ("proactive_hot", "Proactive Hot Lead Detection"),
            ("proactive_disqualify", "Proactive Disqualification"),
            ("multi_intent", "Multi-Intent Detection"),
            ("ambiguity", "Ambiguity Handling"),
            ("ethical_objection", "Ethical Objection Handling"),
        ]

        for test_key, test_name in all_tests:
            success = run_command(
                f"python tests/simulate_call.py --scenario {test_key}",
                f"Test: {test_name}"
            )
            results.append((test_name, success))

    # Step 4: Show scoring rubric
    if not args.quick:
        success = run_command(
            "python tests/score_agent.py --rubric",
            "Scoring Rubric"
        )
        results.append(("Scoring Rubric", success))

    # Step 5: Generate example report
    success = run_command(
        "python tests/score_agent.py --example --output tests/example_report.txt",
        "Generating Example Report"
    )
    results.append(("Example Report", success))

    # Summary
    print("\n" + "=" * 70)
    print("📊 TEST SUMMARY")
    print("=" * 70)

    for name, success in results:
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"  {status}: {name}")

    total = len(results)
    passed = sum(1 for _, s in results if s)

    print(f"\nTotal: {passed}/{total} steps completed")

    if passed == total:
        print("\n✅ All test setup complete!")
        print("\nNext steps:")
        print("  1. Make test calls using the phone numbers in the scenarios")
        print("  2. Score your agent's responses: python tests/score_agent.py --interactive")
        print("  3. Review the example report: tests/example_report.txt")
    else:
        print("\n⚠️  Some steps failed. Check output above for errors.")

    # Cleanup if requested
    if args.cleanup:
        print("\n" + "=" * 70)
        print("🧹 CLEANING UP TEST DATA")
        print("=" * 70)
        run_command("python tests/seed_trap_data.py --scenario cleanup", "Cleanup")

    print("\n" + "=" * 70)


if __name__ == "__main__":
    main()
