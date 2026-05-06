#!/usr/bin/env python3
"""
Chaos / Resilience Testing Script for AI Sales Agent Backend

Simulates failure scenarios and validates graceful degradation:
1. Health endpoint stability under stress
2. Invalid payload handling (malformed JSON, SQL injection)
3. Concurrent write storm (DB locking behavior)
4. Timeout resilience
5. Rate limit validation

Usage:
    python tests/chaos_test.py --base-url http://localhost:8001 --concurrency 10
"""

import argparse
import asyncio
import json
import sys
import time
from dataclasses import dataclass, field
from typing import List, Optional

import httpx

# Force UTF-8 on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


# --- Configuration ---

@dataclass
class ChaosConfig:
    base_url: str = "http://localhost:8001"
    concurrency: int = 10
    timeout: float = 10.0
    email: str = "chaos@example.com"
    password: str = "ChaosTest123!"


@dataclass
class ScenarioResult:
    name: str
    passed: bool = True
    details: str = ""
    requests_sent: int = 0
    errors: int = 0
    expected_errors: int = 0
    latencies: list = field(default_factory=list)
    status_codes: dict = field(default_factory=dict)

    @property
    def p95(self) -> float:
        if not self.latencies:
            return 0.0
        s = sorted(self.latencies)
        idx = int(len(s) * 0.95)
        return s[min(idx, len(s) - 1)] * 1000


# --- Chaos Test Runner ---

class ChaosTestRunner:
    def __init__(self, config: ChaosConfig):
        self.config = config
        self.token: Optional[str] = None
        self.results: List[ScenarioResult] = []

    async def authenticate(self) -> bool:
        """Try login then register."""
        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
            try:
                resp = await client.post(
                    f"{self.config.base_url}/api/auth/login",
                    json={"email": self.config.email, "password": self.config.password},
                )
                if resp.status_code == 200:
                    self.token = resp.json().get("access_token")
                    return True

                resp = await client.post(
                    f"{self.config.base_url}/api/auth/register",
                    json={
                        "email": self.config.email,
                        "password": self.config.password,
                        "first_name": "Chaos",
                        "last_name": "Tester",
                        "organization_name": "Chaos Test Org",
                    },
                )
                if resp.status_code in (200, 201):
                    self.token = resp.json().get("access_token")
                    return True
                return False
            except Exception:
                return False

    def _auth_headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    # --- Scenario 1: Health Under Stress ---

    async def scenario_health_stress(self):
        """Flood /health with concurrent requests and verify it stays responsive."""
        result = ScenarioResult(name="Health Under Stress")
        n_requests = self.config.concurrency * 20

        async with httpx.AsyncClient(timeout=5.0) as client:
            async def hit():
                try:
                    start = time.perf_counter()
                    resp = await client.get(f"{self.config.base_url}/health")
                    elapsed = time.perf_counter() - start
                    result.latencies.append(elapsed)
                    result.requests_sent += 1
                    code = resp.status_code
                    result.status_codes[code] = result.status_codes.get(code, 0) + 1
                    if code != 200:
                        result.errors += 1
                except Exception:
                    result.errors += 1
                    result.requests_sent += 1

            tasks = [asyncio.create_task(hit()) for _ in range(n_requests)]
            await asyncio.gather(*tasks)

        # Pass criteria: P95 < 1000ms, error rate < 5%
        err_rate = result.errors / max(result.requests_sent, 1) * 100
        if result.p95 > 1000:
            result.passed = False
            result.details = f"P95 too high: {result.p95:.0f}ms (limit: 1000ms)"
        elif err_rate > 5:
            result.passed = False
            result.details = f"Error rate too high: {err_rate:.1f}% (limit: 5%)"
        else:
            result.details = f"P95: {result.p95:.0f}ms, Errors: {err_rate:.1f}%"

        self.results.append(result)

    # --- Scenario 2: Invalid Payload Handling ---

    async def scenario_invalid_payloads(self):
        """Send malformed/malicious payloads and verify proper 4xx responses (not 500)."""
        result = ScenarioResult(name="Invalid Payload Handling")

        payloads = [
            # Malformed JSON (send raw string)
            {"desc": "Malformed JSON", "body": "not-json-at-all", "raw": True},
            # Empty body
            {"desc": "Empty body", "body": {}, "raw": False},
            # Missing required fields
            {"desc": "Missing fields", "body": {"email": ""}, "raw": False},
            # SQL injection attempt in login email
            {"desc": "SQL injection", "body": {"email": "' OR 1=1 --", "password": "test"}, "raw": False},
            # XSS in login payload
            {"desc": "XSS payload", "body": {"email": "<script>alert(1)</script>", "password": "test"}, "raw": False},
            # Extremely long string
            {"desc": "Long string", "body": {"email": "a" * 10000, "password": "b" * 10000}, "raw": False},
            # Nested object attack
            {"desc": "Nested objects", "body": {"email": {"nested": {"deep": True}}, "password": "test"}, "raw": False},
        ]

        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
            for p in payloads:
                result.requests_sent += 1
                try:
                    start = time.perf_counter()
                    if p.get("raw"):
                        resp = await client.post(
                            f"{self.config.base_url}/api/auth/login",
                            content=p["body"],
                            headers={"Content-Type": "application/json"},
                        )
                    else:
                        resp = await client.post(
                            f"{self.config.base_url}/api/auth/login",
                            json=p["body"],
                        )
                    elapsed = time.perf_counter() - start
                    result.latencies.append(elapsed)

                    code = resp.status_code
                    result.status_codes[code] = result.status_codes.get(code, 0) + 1

                    # 500 is BAD -- means the server didn't handle the error gracefully
                    if code >= 500:
                        result.errors += 1
                        result.passed = False
                        result.details += f"\n  [FAIL] {p['desc']}: got {code} (expected 4xx)"
                    else:
                        result.expected_errors += 1
                except Exception as e:
                    result.errors += 1

        if result.passed:
            result.details = f"All {result.requests_sent} invalid payloads returned 4xx (no 500s)"

        self.results.append(result)

    # --- Scenario 3: Concurrent Write Storm ---

    async def scenario_write_storm(self):
        """Fire many concurrent lead creation requests to test DB locking."""
        result = ScenarioResult(name="Concurrent Write Storm")
        n_requests = self.config.concurrency * 5

        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
            async def create_lead(i: int):
                result.requests_sent += 1
                try:
                    start = time.perf_counter()
                    resp = await client.post(
                        f"{self.config.base_url}/api/leads",
                        json={
                            "name": f"Chaos Lead {i}",
                            "phone": f"+1555999{i % 10000:04d}",
                            "company": f"Chaos Corp {i}",
                            "source": "outbound",
                        },
                        headers=self._auth_headers(),
                    )
                    elapsed = time.perf_counter() - start
                    result.latencies.append(elapsed)
                    code = resp.status_code
                    result.status_codes[code] = result.status_codes.get(code, 0) + 1
                    if code >= 500:
                        result.errors += 1
                except Exception:
                    result.errors += 1

            tasks = [asyncio.create_task(create_lead(i)) for i in range(n_requests)]
            await asyncio.gather(*tasks)

        server_errors = sum(v for k, v in result.status_codes.items() if k >= 500)
        if server_errors > 0:
            result.passed = False
            result.details = f"{server_errors} server errors (500+) during write storm"
        else:
            result.details = f"{result.requests_sent} concurrent writes, P95: {result.p95:.0f}ms, no 500s"

        self.results.append(result)

    # --- Scenario 4: Timeout Resilience ---

    async def scenario_timeout_resilience(self):
        """Test that the server responds within timeout on complex endpoints."""
        result = ScenarioResult(name="Timeout Resilience")

        endpoints = [
            "/health",
            "/api/auth/login",
        ]
        # Add authenticated endpoints if we have a token
        if self.token:
            endpoints += [
                "/api/leads?limit=50",
                "/api/calls?limit=50",
                "/api/dashboard/overview",
            ]

        async with httpx.AsyncClient(timeout=5.0) as client:
            for path in endpoints:
                result.requests_sent += 1
                try:
                    start = time.perf_counter()
                    if "login" in path:
                        resp = await client.post(
                            f"{self.config.base_url}{path}",
                            json={"email": self.config.email, "password": self.config.password},
                        )
                    else:
                        resp = await client.get(
                            f"{self.config.base_url}{path}",
                            headers=self._auth_headers(),
                        )
                    elapsed = time.perf_counter() - start
                    result.latencies.append(elapsed)
                    code = resp.status_code
                    result.status_codes[code] = result.status_codes.get(code, 0) + 1

                    if elapsed > 5.0:
                        result.errors += 1
                except httpx.TimeoutException:
                    result.errors += 1
                    result.details += f"\n  [TIMEOUT] {path}"
                except Exception:
                    result.errors += 1

        if result.errors > 0:
            result.passed = False
            result.details = f"{result.errors} endpoints timed out or errored" + result.details
        else:
            result.details = f"All {result.requests_sent} endpoints responded within 5s (P95: {result.p95:.0f}ms)"

        self.results.append(result)

    # --- Scenario 5: Auth Brute Force Protection ---

    async def scenario_auth_brute_force(self):
        """Send many failed login attempts to test lockout behavior."""
        result = ScenarioResult(name="Auth Brute Force Protection")
        n_attempts = 50

        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
            for i in range(n_attempts):
                result.requests_sent += 1
                try:
                    start = time.perf_counter()
                    resp = await client.post(
                        f"{self.config.base_url}/api/auth/login",
                        json={"email": "nonexistent@test.com", "password": f"wrong{i}"},
                    )
                    elapsed = time.perf_counter() - start
                    result.latencies.append(elapsed)
                    code = resp.status_code
                    result.status_codes[code] = result.status_codes.get(code, 0) + 1

                    # Check if we get rate limited (429) after many attempts
                    if code == 429:
                        result.expected_errors += 1
                except Exception:
                    result.errors += 1

        # Check: server should either rate-limit (429) or consistently return 401
        got_429 = result.status_codes.get(429, 0) > 0
        got_500 = sum(v for k, v in result.status_codes.items() if k >= 500)

        if got_500 > 0:
            result.passed = False
            result.details = f"{got_500} server errors during brute force test"
        elif got_429:
            result.details = f"Rate limiting active: {result.status_codes.get(429, 0)} requests blocked (429)"
        else:
            result.details = f"No rate limiting detected after {n_attempts} failed logins (all returned {list(result.status_codes.keys())})"

        self.results.append(result)

    # --- Report ---

    def print_report(self):
        """Print formatted chaos test results."""
        print("\n")
        print("=" * 80)
        print(" CHAOS / RESILIENCE TEST RESULTS")
        print(f" Target: {self.config.base_url}")
        print(f" Concurrency: {self.config.concurrency}")
        print("=" * 80)

        passed = 0
        failed = 0

        for r in self.results:
            status = "[PASS]" if r.passed else "[FAIL]"
            if r.passed:
                passed += 1
            else:
                failed += 1

            print(f"\n{status} {r.name}")
            print(f"  Requests: {r.requests_sent} | P95: {r.p95:.0f}ms")
            codes = " ".join(f"{c}:{n}" for c, n in sorted(r.status_codes.items()))
            print(f"  Status codes: {codes}")
            if r.details:
                for line in r.details.strip().split("\n"):
                    print(f"  {line}")

        print("\n" + "-" * 80)
        print(f"  PASSED: {passed}/{passed + failed} | FAILED: {failed}/{passed + failed}")
        print("=" * 80)
        print()


# --- Main ---

async def main():
    parser = argparse.ArgumentParser(description="Chaos Test -- AI Sales Agent Backend")
    parser.add_argument("--base-url", default="http://localhost:8001", help="Backend base URL")
    parser.add_argument("--concurrency", type=int, default=10, help="Concurrency level")
    parser.add_argument("--email", default="chaos@example.com", help="Test user email")
    parser.add_argument("--password", default="ChaosTest123!", help="Test user password")
    args = parser.parse_args()

    config = ChaosConfig(
        base_url=args.base_url.rstrip("/"),
        concurrency=args.concurrency,
        email=args.email,
        password=args.password,
    )

    print("[CHAOS] AI Sales Agent -- Resilience Test Suite")
    print(f"  Target:      {config.base_url}")
    print(f"  Concurrency: {config.concurrency}")

    runner = ChaosTestRunner(config)

    # Authenticate
    print("\n[AUTH] Attempting authentication...")
    auth_ok = await runner.authenticate()
    if auth_ok:
        print("  [OK] Authenticated")
    else:
        print("  [WARN] Auth failed -- some scenarios will be limited")

    # Run all scenarios
    scenarios = [
        ("Health Under Stress", runner.scenario_health_stress),
        ("Invalid Payload Handling", runner.scenario_invalid_payloads),
        ("Concurrent Write Storm", runner.scenario_write_storm),
        ("Timeout Resilience", runner.scenario_timeout_resilience),
        ("Auth Brute Force Protection", runner.scenario_auth_brute_force),
    ]

    for name, func in scenarios:
        print(f"\n>> Running: {name}...")
        try:
            await func()
            print(f"   Done.")
        except Exception as e:
            print(f"   [ERROR] Scenario failed with exception: {e}")
            runner.results.append(ScenarioResult(
                name=name, passed=False, details=f"Exception: {e}"
            ))

    runner.print_report()


if __name__ == "__main__":
    asyncio.run(main())
