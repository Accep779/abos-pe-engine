"""
Speed Analytics Schemas - Pydantic models for deal velocity tracking
Phase 2: OffDeal Competitive Response
"""
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from decimal import Decimal
from enum import Enum


class DealStage(str, Enum):
    """Standard deal stages for tracking"""
    CREATED = "created"
    PROFILING = "profiling"
    MATCHING = "matching"
    BUYER_OUTREACH = "buyer_outreach"
    NDA_PENDING = "nda_pending"
    NDA_SIGNED = "nda_signed"
    DUE_DILIGENCE = "due_diligence"
    OFFER_RECEIVED = "offer_received"
    NEGOTIATION = "negotiation"
    CLOSED = "closed"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class AlertChannel(str, Enum):
    IN_APP = "in_app_notification"
    EMAIL = "email"
    SMS = "sms"
    WEBHOOK = "webhook"


class StageTransition(BaseModel):
    """Records a deal stage transition"""
    deal_id: int
    from_stage: Optional[str] = None
    to_stage: str
    rm_id: str  # RM user ID or agent name
    metadata: Dict[str, Any] = Field(default_factory=dict)


class StageHistoryEntry(BaseModel):
    """Single stage history entry"""
    id: int
    deal_id: int
    stage: str
    entered_at: datetime
    exited_at: Optional[datetime] = None
    duration_seconds: Optional[int] = None
    rm_id: Optional[str] = None
    blocking_events: List[str] = Field(default_factory=list)


class DealVelocityMetrics(BaseModel):
    """Velocity metrics for a single deal"""
    deal_id: int
    total_days_elapsed: float
    time_to_first_offer_days: Optional[float] = None
    current_stage: str
    stages_completed: int
    bottlenecks: List[Dict[str, Any]] = Field(default_factory=list)
    is_at_risk: bool = False  # >35 days with no offer


class VelocityBenchmarks(BaseModel):
    """Aggregate velocity benchmarks"""
    avg_profiling_hours: float = 0.0
    avg_matching_hours: float = 0.0
    avg_outreach_hours: float = 0.0
    avg_nda_hours: float = 0.0
    avg_time_to_offer_days: float = 0.0
    bottleneck_count: int = 0
    period_days: int = 30


class BottleneckAlert(BaseModel):
    """Bottleneck alert notification"""
    deal_id: int
    stage: str
    duration_hours: float
    threshold_hours: int = 48
    alert_type: str = "bottleneck_detected"
    recipients: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class SpeedAlertRule(BaseModel):
    """Configuration for speed alerting"""
    rule_type: str  # 'bottleneck_detected', 'time_to_offer_at_risk'
    threshold_hours: int
    notify_roles: List[Dict[str, Any]]
    bank_id: Optional[str] = None
    is_active: bool = True


class OptimizationOpportunity(BaseModel):
    """AI-identified optimization opportunity"""
    blocking_event: str
    frequency: int
    avg_delay_hours: float
    recommendation: str
    estimated_savings_hours: float


class SpeedDashboardData(BaseModel):
    """Complete speed analytics dashboard data"""
    benchmarks: VelocityBenchmarks
    active_deals: List[DealVelocityMetrics] = Field(default_factory=list)
    bottlenecks: List[BottleneckAlert] = Field(default_factory=list)
    optimization_opportunities: List[OptimizationOpportunity] = Field(default_factory=list)
    target_days: int = 40  # OffDeal benchmark is 45, we target 40


# Default alerting rules per SPEC
DEFAULT_ALERT_RULES = [
    {
        "rule_type": "bottleneck_detected",
        "threshold_hours": 48,
        "notify_roles": [
            {"role": "relationship_manager", "channel": "in_app_notification", "delay_hours": 0},
            {"role": "deal_admin", "channel": "email", "delay_hours": 24}
        ]
    },
    {
        "rule_type": "time_to_offer_at_risk",
        "threshold_hours": 35 * 24,  # 35 days in hours
        "notify_roles": [
            {"role": "managing_director", "channel": "email", "delay_hours": 0, "include": "executive_summary_of_delays"}
        ]
    }
]
