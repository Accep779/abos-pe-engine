#!/usr/bin/env python3
"""
Load test runner script.

This script provides a convenient way to run k6 load tests
with proper configuration and reporting.

Usage:
    python tests/load/run_load_tests.py
    python tests/load/run_load_tests.py --test api
    python tests/load/run_load_tests.py --url https://api.example.com --token <jwt_token>
"""
import os
import sys
import subprocess
import argparse
import json
from pathlib import Path


def run_k6_test(script_path, env_vars=None, duration=None, vus=None):
    """Run a k6 test script with optional parameters."""
    cmd = ["k6", "run"]

    if duration:
        cmd.extend(["--duration", duration])

    if vus:
        cmd.extend(["--vus", str(vus)])

    # Add environment variables
    if env_vars:
        for key, value in env_vars.items():
            cmd.extend(["-e", f"{key}={value}"])

    cmd.append(script_path)

    print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=False)
    return result.returncode == 0


def main():
    parser = argparse.ArgumentParser(description="Run k6 load tests")
    parser.add_argument(
        "--test",
        choices=["api", "db", "redis", "rate-limit", "all"],
        default="all",
        help="Which test to run"
    )
    parser.add_argument(
        "--url",
        default=os.getenv("API_URL", "http://localhost:8000"),
        help="Base URL for the API"
    )
    parser.add_argument(
        "--token",
        default=os.getenv("API_TOKEN", ""),
        help="JWT token for authenticated requests"
    )
    parser.add_argument(
        "--duration",
        help="Test duration (e.g., '30s', '5m', '1h')"
    )
    parser.add_argument(
        "--vus",
        type=int,
        help="Number of virtual users"
    )
    parser.add_argument(
        "--output",
        help="Output directory for results"
    )

    args = parser.parse_args()

    # Set up environment variables
    env_vars = {
        "API_URL": args.url,
        "API_TOKEN": args.token,
    }

    # Determine script directory
    script_dir = Path(__file__).parent

    # Define tests
    tests = {
        "api": script_dir / "api_load_test.js",
        "db": script_dir / "db_stress_test.js",
        "redis": script_dir / "redis_stress_test.js",
        "rate-limit": script_dir / "rate_limit_test.js",
    }

    # Run tests
    results = {}

    if args.test == "all":
        for test_name, test_path in tests.items():
            if test_path.exists():
                print(f"\n{'=' * 70}")
                print(f"Running {test_name.upper()} load test")
                print('=' * 70)
                success = run_k6_test(str(test_path), env_vars, args.duration, args.vus)
                results[test_name] = "PASSED" if success else "FAILED"
            else:
                print(f"Warning: Test script not found: {test_path}")
                results[test_name] = "SKIPPED"
    else:
        test_path = tests.get(args.test)
        if test_path and test_path.exists():
            print(f"\n{'=' * 70}")
            print(f"Running {args.test.upper()} load test")
            print('=' * 70)
            success = run_k6_test(str(test_path), env_vars, args.duration, args.vus)
            results[args.test] = "PASSED" if success else "FAILED"
        else:
            print(f"Error: Test script not found: {test_path}")
            return 1

    # Print summary
    print(f"\n{'=' * 70}")
    print("LOAD TEST SUMMARY")
    print('=' * 70)
    for test_name, status in results.items():
        icon = "✅" if status == "PASSED" else "❌" if status == "FAILED" else "⏭️"
        print(f"{icon} {test_name.upper()}: {status}")

    # Return exit code
    return 0 if all(s == "PASSED" for s in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
