"""
Prometheus metrics collection for the sales agent application.

Features:
- API latency histograms (p50, p95, p99)
- Error rate tracking by endpoint
- Call success/failure rates
- Cost per call metrics
- Per-tenant usage metrics
- Prometheus metrics endpoint
"""
import os
import time
import functools
from contextlib import contextmanager
from typing import Optional, List, Dict, Any, Callable

from prometheus_client import (
    Counter, Histogram, Gauge, Info,
    generate_latest, CONTENT_TYPE_LATEST,
    CollectorRegistry, multiprocess,
)
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

# Create a custom registry for multiprocess support
if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
else:
    registry = CollectorRegistry()

# Application info
app_info = Info(
    "sales_agent_info",
    "Application information",
    registry=registry,
)

# HTTP request metrics
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code", "tenant_id"],
    registry=registry,
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint", "tenant_id"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0],
    registry=registry,
)

http_request_size_bytes = Histogram(
    "http_request_size_bytes",
    "HTTP request size in bytes",
    ["method", "endpoint"],
    buckets=[100, 1000, 10000, 100000, 1000000],
    registry=registry,
)

http_response_size_bytes = Histogram(
    "http_response_size_bytes",
    "HTTP response size in bytes",
    ["method", "endpoint"],
    buckets=[100, 1000, 10000, 100000, 1000000],
    registry=registry,
)

# API error metrics
api_errors_total = Counter(
    "api_errors_total",
    "Total API errors",
    ["endpoint", "error_type", "tenant_id"],
    registry=registry,
)

# Call metrics
calls_total = Counter(
    "calls_total",
    "Total calls initiated/completed",
    ["status", "tenant_id", "campaign_id"],
    registry=registry,
)

call_duration_seconds = Histogram(
    "call_duration_seconds",
    "Call duration in seconds",
    ["status", "tenant_id", "campaign_id"],
    buckets=[30, 60, 120, 300, 600, 900, 1800, 3600],
    registry=registry,
)

call_outcomes_total = Counter(
    "call_outcomes_total",
    "Total call outcomes",
    ["outcome", "tenant_id", "campaign_id"],
    registry=registry,
)

# Database metrics
db_queries_total = Counter(
    "db_queries_total",
    "Total database queries",
    ["operation", "table", "tenant_id"],
    registry=registry,
)

db_query_duration_seconds = Histogram(
    "db_query_duration_seconds",
    "Database query duration in seconds",
    ["operation", "table"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0],
    registry=registry,
)

db_connections_active = Gauge(
    "db_connections_active",
    "Active database connections",
    registry=registry,
)

db_pool_size = Gauge(
    "db_pool_size",
    "Database connection pool size",
    registry=registry,
)

# Redis metrics
redis_operations_total = Counter(
    "redis_operations_total",
    "Total Redis operations",
    ["operation", "tenant_id"],
    registry=registry,
)

redis_operation_duration_seconds = Histogram(
    "redis_operation_duration_seconds",
    "Redis operation duration in seconds",
    ["operation"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1],
    registry=registry,
)

# Cost tracking metrics
cost_per_call_dollars = Histogram(
    "cost_per_call_dollars",
    "Cost per call in USD",
    ["tenant_id", "campaign_id", "cost_type"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
    registry=registry,
)

ai_tokens_used_total = Counter(
    "ai_tokens_used_total",
    "Total AI tokens used",
    ["model", "token_type", "tenant_id"],
    registry=registry,
)

# Rate limiting metrics
rate_limit_hits_total = Counter(
    "rate_limit_hits_total",
    "Total rate limit hits",
    ["endpoint", "tenant_id"],
    registry=registry,
)

# Agent worker metrics
agent_workers_active = Gauge(
    "agent_workers_active",
    "Active agent workers",
    registry=registry,
)

agent_worker_errors_total = Counter(
    "agent_worker_errors_total",
    "Total agent worker errors",
    ["error_type"],
    registry=registry,
)

# Memory and resource metrics
memory_usage_bytes = Gauge(
    "memory_usage_bytes",
    "Memory usage in bytes",
    ["type"],
    registry=registry,
)

# Authentication metrics
auth_attempts_total = Counter(
    "auth_attempts_total",
    "Total authentication attempts",
    ["status", "auth_type"],
    registry=registry,
)

# Tenant usage metrics
tenant_leads_total = Gauge(
    "tenant_leads_total",
    "Total leads per tenant",
    ["tenant_id"],
    registry=registry,
)

tenant_calls_active = Gauge(
    "tenant_calls_active",
    "Active calls per tenant",
    ["tenant_id"],
    registry=registry,
)

# CRM sync metrics
crm_sync_total = Counter(
    "crm_sync_total",
    "Total CRM sync operations",
    ["crm_type", "status", "tenant_id"],
    registry=registry,
)

crm_sync_duration_seconds = Histogram(
    "crm_sync_duration_seconds",
    "CRM sync duration in seconds",
    ["crm_type", "status"],
    buckets=[0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0],
    registry=registry,
)


class MetricsMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware for collecting HTTP metrics."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Process request and collect metrics."""
        start_time = time.time()

        # Get tenant ID from request state if available
        tenant_id = getattr(request.state, "tenant_id", "unknown")
        if hasattr(tenant_id, "id"):
            tenant_id = tenant_id.id

        # Track request size
        request_size = int(request.headers.get("content-length", 0))

        try:
            response = await call_next(request)
        except Exception as e:
            # Track error
            api_errors_total.labels(
                endpoint=request.url.path,
                error_type=type(e).__name__,
                tenant_id=str(tenant_id),
            ).inc()
            raise

        # Calculate duration
        duration = time.time() - start_time

        # Get status code
        status_code = str(response.status_code)

        # Get endpoint (route path or fallback to path)
        endpoint = request.url.path
        if hasattr(request, "route") and request.route:
            endpoint = request.route.path

        # Track metrics
        http_requests_total.labels(
            method=request.method,
            endpoint=endpoint,
            status_code=status_code,
            tenant_id=str(tenant_id),
        ).inc()

        http_request_duration_seconds.labels(
            method=request.method,
            endpoint=endpoint,
            tenant_id=str(tenant_id),
        ).observe(duration)

        http_request_size_bytes.labels(
            method=request.method,
            endpoint=endpoint,
        ).observe(request_size)

        # Track response size
        response_size = int(response.headers.get("content-length", 0))
        http_response_size_bytes.labels(
            method=request.method,
            endpoint=endpoint,
        ).observe(response_size)

        return response


@contextmanager
def track_db_query(operation: str, table: str, tenant_id: Optional[str] = None):
    """Context manager for tracking database query metrics."""
    start_time = time.time()
    try:
        yield
    finally:
        duration = time.time() - start_time
        db_queries_total.labels(
            operation=operation,
            table=table,
            tenant_id=tenant_id or "unknown",
        ).inc()
        db_query_duration_seconds.labels(
            operation=operation,
            table=table,
        ).observe(duration)


@contextmanager
def track_redis_operation(operation: str, tenant_id: Optional[str] = None):
    """Context manager for tracking Redis operation metrics."""
    start_time = time.time()
    try:
        yield
    finally:
        duration = time.time() - start_time
        redis_operations_total.labels(
            operation=operation,
            tenant_id=tenant_id or "unknown",
        ).inc()
        redis_operation_duration_seconds.labels(
            operation=operation,
        ).observe(duration)


def track_call_outcome(
    outcome: str,
    tenant_id: str,
    campaign_id: Optional[str] = None,
    duration: Optional[float] = None,
):
    """Track call outcome metrics."""
    call_outcomes_total.labels(
        outcome=outcome,
        tenant_id=tenant_id,
        campaign_id=campaign_id or "unknown",
    ).inc()

    if duration is not None:
        call_duration_seconds.labels(
            status=outcome,
            tenant_id=tenant_id,
            campaign_id=campaign_id or "unknown",
        ).observe(duration)


def track_ai_tokens(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    tenant_id: str,
):
    """Track AI token usage."""
    ai_tokens_used_total.labels(
        model=model,
        token_type="prompt",
        tenant_id=tenant_id,
    ).inc(prompt_tokens)

    ai_tokens_used_total.labels(
        model=model,
        token_type="completion",
        tenant_id=tenant_id,
    ).inc(completion_tokens)


def track_cost(
    cost_type: str,
    amount: float,
    tenant_id: str,
    campaign_id: Optional[str] = None,
):
    """Track cost per call."""
    cost_per_call_dollars.labels(
        tenant_id=tenant_id,
        campaign_id=campaign_id or "unknown",
        cost_type=cost_type,
    ).observe(amount)


def update_memory_metrics():
    """Update memory usage metrics."""
    import psutil

    process = psutil.Process()
    memory_info = process.memory_info()

    memory_usage_bytes.labels(type="rss").set(memory_info.rss)
    memory_usage_bytes.labels(type="vms").set(memory_info.vms)


def set_app_info(version: str, environment: str):
    """Set application information metrics."""
    app_info.info({
        "version": version,
        "environment": environment,
    })


def get_metrics_response() -> tuple:
    """Get Prometheus metrics in the correct format."""
    data = generate_latest(registry)
    return data, CONTENT_TYPE_LATEST


def timer(metric: Histogram, **labels) -> Callable:
    """Decorator to time function execution and record to histogram."""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with metric.time():
                return func(*args, **kwargs)
        return wrapper
    return decorator
