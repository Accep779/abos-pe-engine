#!/usr/bin/env python3
"""
Load Testing Script for AI Sales Agent Backend

Uses async httpx to stress-test critical API endpoints and measure:
- P50, P95, P99 response times
- Requests per second (RPS)
- Error rates
- Timeout counts

Usage:
    python tests/load_test.py --base-url http://localhost:8001 --concurrency 10 --duration 30
"""

import argparse
import asyncio
import statistics
import sys
import time
from dataclasses import dataclass, field
from typing import Optional, List

import httpx


# Force UTF-8 on Windows to prevent cp1252 codec errors
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


# --- Configuration ---

@dataclass
class LoadTestConfig:
    base_url: str = "http://localhost:8001"
    concurrency: int = 10
    duration_seconds: int = 30
    email: str = "admin@example.com"
    password: str = "Password123!"
    timeout: float = 10.0


@dataclass
class EndpointResult:
    name: str
    method: str
    path: str
    latencies: list = field(default_factory=list)
    errors: int = 0
    timeouts: int = 0
    status_codes: dict = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.latencies) + self.errors + self.timeouts

    @property
    def successful(self) -> int:
        return len(self.latencies)

    @property
    def p50(self) -> float:
        if not self.latencies:
            return 0.0
        sorted_lats = sorted(self.latencies)
        idx = int(len(sorted_lats) * 0.50)
        return sorted_lats[min(idx, len(sorted_lats) - 1)] * 1000

    @property
    def p95(self) -> float:
        if not self.latencies:
            return 0.0
        sorted_lats = sorted(self.latencies)
        idx = int(len(sorted_lats) * 0.95)
        return sorted_lats[min(idx, len(sorted_lats) - 1)] * 1000

    @property
    def p99(self) -> float:
        if not self.latencies:
            return 0.0
        sorted_lats = sorted(self.latencies)
        idx = int(len(sorted_lats) * 0.99)
        return sorted_lats[min(idx, len(sorted_lats) - 1)] * 1000

    @property
    def avg(self) -> float:
        if not self.latencies:
            return 0.0
        return statistics.mean(self.latencies) * 1000

    @property
    def error_rate(self) -> float:
        if self.total == 0:
            return 0.0
        return ((self.errors + self.timeouts) / self.total) * 100


# --- Test Scenarios ---

ALL_ENDPOINTS = [
    {"name": "Health Check",     "method": "GET",  "path": "/health",                   "auth": False},
    {"name": "Login",            "method": "POST", "path": "/api/auth/login",            "auth": False, "body_key": "login"},
    {"name": "List Leads",       "method": "GET",  "path": "/api/leads?limit=20",        "auth": True},
    {"name": "Create Lead",      "method": "POST", "path": "/api/leads",                 "auth": True,  "body_key": "create_lead"},
    {"name": "List Calls",       "method": "GET",  "path": "/api/calls?limit=20",        "auth": True},
    {"name": "Live Calls",       "method": "GET",  "path": "/api/calls/live",            "auth": True},
    {"name": "Dashboard",        "method": "GET",  "path": "/api/dashboard/overview",    "auth": True},
    {"name": "Org Stats",        "method": "GET",  "path": "/api/organizations/me/stats","auth": True},
]


def get_request_body(body_key: str, config: LoadTestConfig, iteration: int) -> dict:
    """Generate request bodies for POST endpoints."""
    if body_key == "login":
        return {"email": config.email, "password": config.password}
    elif body_key == "create_lead":
        return {
            "name": f"Load Test Lead {iteration}",
            "phone": f"+1555000{iteration % 10000:04d}",
            "company": f"Test Corp {iteration}",
            "source": "outbound",
        }
    return {}


# --- Load Test Engine ---

class LoadTestRunner:
    def __init__(self, config: LoadTestConfig):
        self.config = config
        self.token: Optional[str] = None
        self.results: dict[str, EndpointResult] = {}
        self._iteration = 0
        self._stop = False

    async def authenticate(self) -> bool:
        """Get a JWT token. Try login first, then register + login if user doesn't exist."""
        print(f"\n[AUTH] Authenticating as {self.config.email}...")
        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
            try:
                # Try login first
                resp = await client.post(
                    f"{self.config.base_url}/api/auth/login",
                    json={"email": self.config.email, "password": self.config.password},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    self.token = data.get("access_token")
                    print(f"  [OK] Authenticated (existing user)")
                    return True

                # If login fails, try registering
                print(f"  [INFO] Login failed ({resp.status_code}): {resp.text[:200]}")
                print(f"  [INFO] Attempting registration...")
                resp = await client.post(
                    f"{self.config.base_url}/api/auth/register",
                    json={
                        "email": self.config.email,
                        "password": self.config.password,
                        "first_name": "Load",
                        "last_name": "Tester",
                        "organization_name": "Load Test Org",
                    },
                )
                if resp.status_code in (200, 201):
                    data = resp.json()
                    self.token = data.get("access_token")
                    print(f"  [OK] Registered & authenticated (new user)")
                    return True
                else:
                    print(f"  [FAIL] Registration failed: {resp.status_code} -- {resp.text[:200]}")
                    return False
            except Exception as e:
                print(f"  [FAIL] Auth error: {e}")
                return False

    def _headers(self, endpoint: dict) -> dict:
        """Build request headers. Skip auth for unauthenticated endpoints."""
        headers = {"Content-Type": "application/json"}
        if endpoint.get("auth", True) and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def _fire_request(self, client: httpx.AsyncClient, endpoint: dict):
        """Fire a single request and record the result."""
        name = endpoint["name"]
        if name not in self.results:
            self.results[name] = EndpointResult(
                name=name, method=endpoint["method"], path=endpoint["path"]
            )
        result = self.results[name]

        url = f"{self.config.base_url}{endpoint['path']}"
        headers = self._headers(endpoint)
        body = None
        if "body_key" in endpoint:
            self._iteration += 1
            body = get_request_body(endpoint["body_key"], self.config, self._iteration)

        try:
            start = time.perf_counter()
            if endpoint["method"] == "GET":
                resp = await client.get(url, headers=headers)
            else:
                resp = await client.post(url, json=body, headers=headers)
            elapsed = time.perf_counter() - start

            code = resp.status_code
            result.status_codes[code] = result.status_codes.get(code, 0) + 1

            if 200 <= code < 400:
                result.latencies.append(elapsed)
            else:
                result.errors += 1

        except httpx.TimeoutException:
            result.timeouts += 1
        except Exception:
            result.errors += 1

    async def _worker(self, client: httpx.AsyncClient, endpoint: dict):
        """Worker loop: keep firing requests until stop signal."""
        while not self._stop:
            await self._fire_request(client, endpoint)
            # Small jitter to avoid thundering herd
            await asyncio.sleep(0.01)

    async def run_endpoint(self, endpoint: dict):
        """Run load test for a single endpoint."""
        self._stop = False
        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
            tasks = [
                asyncio.create_task(self._worker(client, endpoint))
                for _ in range(self.config.concurrency)
            ]
            await asyncio.sleep(self.config.duration_seconds)
            self._stop = True
            # Wait for workers to finish their current request
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run_all(self, endpoints: List[dict]):
        """Run load tests for all endpoints sequentially."""
        total_endpoints = len(endpoints)
        for i, endpoint in enumerate(endpoints, 1):
            print(f"\n>> [{i}/{total_endpoints}] Testing: {endpoint['name']} ({endpoint['method']} {endpoint['path']})")
            print(f"   Concurrency: {self.config.concurrency} | Duration: {self.config.duration_seconds}s")
            await self.run_endpoint(endpoint)
            result = self.results[endpoint["name"]]
            print(f"   -> {result.total} requests | {result.successful} OK | {result.errors} errors | {result.timeouts} timeouts")

    def print_report(self):
        """Print formatted results table."""
        duration_s = self.config.duration_seconds

        print("\n")
        print("=" * 110)
        print(" LOAD TEST RESULTS")
        print(f" Base URL:    {self.config.base_url}")
        print(f" Concurrency: {self.config.concurrency}")
        print(f" Duration:    {self.config.duration_seconds}s per endpoint")
        print("=" * 110)

        header = f"{'Endpoint':<20} {'Reqs':>6} {'RPS':>8} {'P50 (ms)':>10} {'P95 (ms)':>10} {'P99 (ms)':>10} {'Avg (ms)':>10} {'Err%':>8} {'Timeouts':>9}"
        print(header)
        print("-" * 110)

        total_requests = 0
        bottlenecks = []

        for name, r in self.results.items():
            rps = r.successful / duration_s if duration_s > 0 else 0
            total_requests += r.total

            flag = " !!" if r.p95 > 500 else ""
            if r.p95 > 500:
                bottlenecks.append(name)

            # Status code breakdown
            codes_str = " ".join(f"{c}:{n}" for c, n in sorted(r.status_codes.items()))

            line = (
                f"{r.name:<20} "
                f"{r.total:>6} "
                f"{rps:>8.1f} "
                f"{r.p50:>10.1f} "
                f"{r.p95:>10.1f} "
                f"{r.p99:>10.1f} "
                f"{r.avg:>10.1f} "
                f"{r.error_rate:>7.1f}% "
                f"{r.timeouts:>9}{flag}"
            )
            print(line)
            print(f"{'':>20}  Status codes: {codes_str}")

        print("-" * 110)
        print(f"{'TOTAL':<20} {total_requests:>6}")
        print("=" * 110)

        if bottlenecks:
            print(f"\n[!!] BOTTLENECKS (P95 > 500ms): {', '.join(bottlenecks)}")
        else:
            print("\n[OK] No bottlenecks detected (all P95 < 500ms)")

        # Overall error rate
        total_errors = sum(r.errors + r.timeouts for r in self.results.values())
        overall_err = (total_errors / total_requests * 100) if total_requests > 0 else 0
        print(f"   Overall Error Rate: {overall_err:.1f}%")
        print()


# --- Main ---

async def main():
    parser = argparse.ArgumentParser(description="Load Test -- AI Sales Agent Backend")
    parser.add_argument("--base-url", default="http://localhost:8001", help="Backend base URL")
    parser.add_argument("--concurrency", type=int, default=10, help="Concurrent workers per endpoint")
    parser.add_argument("--duration", type=int, default=30, help="Test duration per endpoint (seconds)")
    parser.add_argument("--email", default="admin@example.com", help="Login email")
    parser.add_argument("--password", default="Password123!", help="Login password")
    parser.add_argument("--timeout", type=float, default=10.0, help="Request timeout (seconds)")
    args = parser.parse_args()

    config = LoadTestConfig(
        base_url=args.base_url.rstrip("/"),
        concurrency=args.concurrency,
        duration_seconds=args.duration,
        email=args.email,
        password=args.password,
        timeout=args.timeout,
    )

    print("[LOAD TEST] AI Sales Agent -- Load Test Suite")
    print(f"   Target:      {config.base_url}")
    print(f"   Concurrency: {config.concurrency} workers")
    print(f"   Duration:    {config.duration_seconds}s per endpoint")
    print(f"   Timeout:     {config.timeout}s")

    runner = LoadTestRunner(config)

    # Authenticate first
    auth_ok = await runner.authenticate()
    endpoints = ALL_ENDPOINTS
    if not auth_ok:
        print("\n[WARN] Authentication failed. Running unauthenticated endpoints only (Health Check + Login).")
        endpoints = [e for e in ALL_ENDPOINTS if not e.get("auth", True)]

    start_time = time.perf_counter()
    await runner.run_all(endpoints)
    total_time = time.perf_counter() - start_time

    runner.print_report()
    print(f"[TIME] Total test time: {total_time:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
