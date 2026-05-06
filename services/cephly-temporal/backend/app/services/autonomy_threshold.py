"""
Adaptive Autonomy Threshold Service (Refactored)

Determines the risk score threshold below which the system can autonomously
approve a deal without requiring human review.
Now delegates to the shared ThresholdService primitive.
"""

import logging
from typing import Dict, Any, Optional
import uuid

from shared.py.autonomy_threshold.threshold import ThresholdService
from shared.py.autonomy_threshold.types import ThresholdConfig
from .telemetry_store import AgentThoughtTelemetryStore

logger = logging.getLogger(__name__)

# Configuration aligned with shared defaults but easily overridable
DEFAULT_CONFIG = ThresholdConfig(
    cold_start_value=25.0,
    min_decisions_before_adapting=10,
    min_clamp=10.0,
    max_clamp=40.0
)

async def get_autonomy_threshold(tenant_id: str = None) -> float:
    """
    Returns the current autonomous approval threshold for a specific tenant.
    Delegates to the shared ThresholdService primitive.
    """
    # Use a default tenant ID if not provided (for system-wide or single-tenant setups)
    t_id = tenant_id or "system-wide"
    
    try:
        store = AgentThoughtTelemetryStore()
        service = ThresholdService(store, DEFAULT_CONFIG)
        
        explanation = await service.get_threshold(t_id)
        
        logger.info(
            f"[ThresholdAdvisor] Current threshold for {t_id}: {explanation.threshold} "
            f"(Source: {explanation.source}, Confidence: {explanation.confidence})"
        )
        
        return explanation.threshold

    except Exception as e:
        logger.warning(
            f"[ThresholdAdvisor] Error computing threshold for {t_id}: {e}. "
            f"Falling back to cold-start default: {DEFAULT_CONFIG.cold_start_value}"
        )
        return DEFAULT_CONFIG.cold_start_value

async def record_human_decision(tenant_id: str, risk_score: float, approved: bool) -> None:
    """
    Records a human decision to inform future threshold adaptations.
    """
    try:
        store = AgentThoughtTelemetryStore()
        service = ThresholdService(store, DEFAULT_CONFIG)
        await service.record_decision(tenant_id, risk_score, approved)
    except Exception as e:
        logger.error(f"[ThresholdAdvisor] Failed to record decision: {e}")

async def get_threshold_explanation(tenant_id: str) -> Dict[str, Any]:
    """
    Returns a detailed explanation of the current threshold.
    Replaces get_threshold_status for better observability.
    """
    t_id = tenant_id or "system-wide"
    store = AgentThoughtTelemetryStore()
    service = ThresholdService(store, DEFAULT_CONFIG)
    
    explanation = await service.get_threshold(t_id)
    
    return {
        "threshold": explanation.threshold,
        "source": explanation.source,
        "mode": "adaptive" if explanation.source == "computed" else "cold_start",
        "decisions_recorded": explanation.decision_count,
        "decisions_needed_to_adapt": explanation.decisions_needed_to_adapt,
        "confidence": explanation.confidence,
        "min_threshold": DEFAULT_CONFIG.min_clamp,
        "max_threshold": DEFAULT_CONFIG.max_clamp,
    }
