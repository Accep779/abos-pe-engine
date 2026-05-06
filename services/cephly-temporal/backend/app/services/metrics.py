"""
Custom Business Metrics for Prometheus
Tracks campaign performance, agent execution, LLM costs, and business KPIs.
"""

from prometheus_client import Counter, Histogram, Gauge, Info
import time
from functools import wraps
from typing import Callable, Optional

# ============================================================================
# Business Metrics
# ============================================================================

# Campaign Metrics
CAMPAIGN_EXECUTIONS = Counter(
    "cephly_campaign_executions_total",
    "Total number of campaign executions",
    ["merchant_id", "campaign_type", "status"]
)

CAMPAIGN_REVENUE = Counter(
    "cephly_campaign_revenue_dollars",
    "Revenue generated from campaigns",
    ["merchant_id", "campaign_type"]
)

# Agent Metrics
AGENT_EXECUTIONS = Counter(
    "cephly_agent_executions_total",
    "Total number of agent executions",
    ["agent_type", "status"]
)

AGENT_EXECUTION_DURATION = Histogram(
    "cephly_agent_execution_duration_seconds",
    "Time spent executing agents",
    ["agent_type"],
    buckets=[.005, .01, .025, .05, .075, .1, .25, .5, .75, 1.0, 2.5, 5.0, 7.5, 10.0, 30.0, 60.0]
)

# LLM Metrics
LLM_REQUESTS = Counter(
    "cephly_llm_requests_total",
    "Total number of LLM API requests",
    ["merchant_id", "model", "provider"]
)

LLM_COST = Counter(
    "cephly_llm_cost_dollars",
    "Cost of LLM API usage",
    ["merchant_id", "model", "provider"]
)

LLM_TOKENS = Counter(
    "cephly_llm_tokens_total",
    "Total tokens used in LLM requests",
    ["merchant_id", "model", "token_type"]  # token_type: prompt, completion
)

LLM_LATENCY = Histogram(
    "cephly_llm_latency_seconds",
    "LLM API response time",
    ["model"],
    buckets=[.1, .25, .5, .75, 1.0, 2.5, 5.0, 7.5, 10.0, 30.0]
)

# Inventory Metrics
INVENTORY_SCANS = Counter(
    "cephly_inventory_scans_total",
    "Total number of inventory scans",
    ["merchant_id", "scan_type"]
)

INVENTORY_ITEMS_CLEARED = Counter(
    "cephly_inventory_items_cleared_total",
    "Total items cleared through campaigns",
    ["merchant_id"]
)

INVENTORY_VALUE_CLEARED = Counter(
    "cephly_inventory_value_cleared_dollars",
    "Total value of inventory cleared",
    ["merchant_id"]
)

# Reactivation Metrics
REACTIVATION_JOURNEYS = Counter(
    "cephly_reactivation_journeys_total",
    "Total customer reactivation journeys",
    ["merchant_id", "stage"]
)

REACTIVATION_SUCCESS = Counter(
    "cephly_reactivation_success_total",
    "Successful customer reactivations",
    ["merchant_id", "channel"]
)

# System Health
ACTIVE_CAMPAIGNS = Gauge(
    "cephly_active_campaigns",
    "Number of currently active campaigns",
    ["merchant_id"]
)

QUEUE_SIZE = Gauge(
    "cephly_queue_size",
    "Current Celery queue size",
    ["queue_name"]
)

# Application Info
APP_INFO = Info("cephly_app_info", "Application information")

# ============================================================================
# Thought Ingestion Metrics
# ============================================================================

# Note: These metrics are defined in thought_logger.py but re-exported here
# for centralized metric documentation and discovery

THOUGHT_INGESTION_TOTAL = Counter(
    "cephly_thought_ingestion_total",
    "Total thoughts queued for ingestion",
    ["agent_type", "merchant_id"]
)

THOUGHT_INGESTION_SUCCESS = Counter(
    "cephly_thought_ingestion_success_total",
    "Thoughts successfully written to database",
    ["agent_type"]
)

THOUGHT_INGESTION_FAILURES = Counter(
    "cephly_thought_ingestion_failures_total",
    "Thoughts that failed to be written",
    ["agent_type", "failure_reason"]
)

THOUGHT_INGESTION_DROPPED = Counter(
    "cephly_thought_ingestion_dropped_total",
    "Thoughts dropped due to queue overflow or circuit breaker",
    ["agent_type"]
)

THOUGHT_INGESTION_QUEUE_SIZE = Gauge(
    "cephly_thought_ingestion_queue_size",
    "Current size of the thought ingestion queue"
)

THOUGHT_INGESTION_LATENCY = Histogram(
    "cephly_thought_ingestion_latency_seconds",
    "Time from thought creation to successful DB write",
    ["agent_type"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
)

THOUGHT_BATCH_SIZE = Histogram(
    "cephly_thought_batch_size",
    "Number of thoughts written in a single batch",
    buckets=[1, 5, 10, 25, 50, 100, 250, 500]
)

CIRCUIT_BREAKER_STATE = Gauge(
    "cephly_thought_circuit_breaker_state",
    "Circuit breaker state (0=closed, 1=open, 2=half-open)",
    ["breaker_name"]
)

# ============================================================================
# Metric Functions
# ============================================================================

def init_app_info(version: str, environment: str):
    """Initialize application info metric."""
    APP_INFO.info({
        "version": version,
        "environment": environment,
    })


def track_campaign_execution(merchant_id: str, campaign_type: str, status: str = "success"):
    """Track a campaign execution."""
    CAMPAIGN_EXECUTIONS.labels(
        merchant_id=str(merchant_id),
        campaign_type=campaign_type,
        status=status
    ).inc()


def track_campaign_revenue(merchant_id: str, campaign_type: str, amount: float):
    """Track revenue generated from a campaign."""
    CAMPAIGN_REVENUE.labels(
        merchant_id=str(merchant_id),
        campaign_type=campaign_type
    ).inc(amount)


def track_agent_execution(agent_type: str, duration: float, status: str = "success"):
    """Track agent execution with timing."""
    AGENT_EXECUTIONS.labels(
        agent_type=agent_type,
        status=status
    ).inc()
    AGENT_EXECUTION_DURATION.labels(agent_type=agent_type).observe(duration)


def agent_timer(agent_type: str):
    """Decorator to time agent execution."""
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            start = time.time()
            try:
                result = await func(*args, **kwargs)
                track_agent_execution(agent_type, time.time() - start, "success")
                return result
            except Exception as e:
                track_agent_execution(agent_type, time.time() - start, "error")
                raise e

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            start = time.time()
            try:
                result = func(*args, **kwargs)
                track_agent_execution(agent_type, time.time() - start, "success")
                return result
            except Exception as e:
                track_agent_execution(agent_type, time.time() - start, "error")
                raise e

        return async_wrapper if hasattr(func, '__await__') else sync_wrapper
    return decorator


def track_llm_request(
    merchant_id: str,
    model: str,
    provider: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost: float = 0.0,
    latency: float = 0.0
):
    """Track LLM API usage."""
    LLM_REQUESTS.labels(
        merchant_id=str(merchant_id),
        model=model,
        provider=provider
    ).inc()

    if cost > 0:
        LLM_COST.labels(
            merchant_id=str(merchant_id),
            model=model,
            provider=provider
        ).inc(cost)

    if prompt_tokens > 0:
        LLM_TOKENS.labels(
            merchant_id=str(merchant_id),
            model=model,
            token_type="prompt"
        ).inc(prompt_tokens)

    if completion_tokens > 0:
        LLM_TOKENS.labels(
            merchant_id=str(merchant_id),
            model=model,
            token_type="completion"
        ).inc(completion_tokens)

    if latency > 0:
        LLM_LATENCY.labels(model=model).observe(latency)


def track_inventory_scan(merchant_id: str, scan_type: str = "full"):
    """Track inventory scan."""
    INVENTORY_SCANS.labels(
        merchant_id=str(merchant_id),
        scan_type=scan_type
    ).inc()


def track_inventory_cleared(merchant_id: str, items: int, value: float):
    """Track cleared inventory."""
    INVENTORY_ITEMS_CLEARED.labels(merchant_id=str(merchant_id)).inc(items)
    INVENTORY_VALUE_CLEARED.labels(merchant_id=str(merchant_id)).inc(value)


def track_reactivation_journey(merchant_id: str, stage: str):
    """Track customer reactivation journey progress."""
    REACTIVATION_JOURNEYS.labels(
        merchant_id=str(merchant_id),
        stage=stage
    ).inc()


def track_reactivation_success(merchant_id: str, channel: str):
    """Track successful customer reactivation."""
    REACTIVATION_SUCCESS.labels(
        merchant_id=str(merchant_id),
        channel=channel
    ).inc()


def set_active_campaigns(merchant_id: str, count: int):
    """Update active campaigns gauge."""
    ACTIVE_CAMPAIGNS.labels(merchant_id=str(merchant_id)).set(count)


def set_queue_size(queue_name: str, size: int):
    """Update queue size gauge."""
    QUEUE_SIZE.labels(queue_name=queue_name).set(size)


# ============================================================================
# Metric Export
# ============================================================================

def get_metrics_summary():
    """Get a summary of current metrics for health checks."""
    return {
        "campaigns_executed": sum(CAMPAIGN_EXECUTIONS._metrics.values()) if CAMPAIGN_EXECUTIONS._metrics else 0,
        "agents_executed": sum(AGENT_EXECUTIONS._metrics.values()) if AGENT_EXECUTIONS._metrics else 0,
        "llm_requests": sum(LLM_REQUESTS._metrics.values()) if LLM_REQUESTS._metrics else 0,
        "inventory_scans": sum(INVENTORY_SCANS._metrics.values()) if INVENTORY_SCANS._metrics else 0,
    }
