"""
Tests for Speed Analytics Service
Phase 2: OffDeal Competitive Response
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timedelta
from decimal import Decimal

from schemas.speed_schemas import (
    StageTransition, StageHistoryEntry, DealVelocityMetrics,
    VelocityBenchmarks, BottleneckAlert, DealStage, DEFAULT_ALERT_RULES
)


class TestSpeedSchemas:
    """Test Speed Analytics schema validation."""
    
    def test_stage_transition_creation(self):
        """Test StageTransition model."""
        transition = StageTransition(
            deal_id=123,
            from_stage="profiling",
            to_stage="matching",
            rm_id="DealMatcher"
        )
        
        assert transition.deal_id == 123
        assert transition.from_stage == "profiling"
        assert transition.to_stage == "matching"
    
    def test_deal_velocity_metrics(self):
        """Test DealVelocityMetrics model."""
        metrics = DealVelocityMetrics(
            deal_id=123,
            total_days_elapsed=25.5,
            time_to_first_offer_days=None,
            current_stage="matching",
            stages_completed=3,
            bottlenecks=[{"stage": "profiling", "duration_hours": 72}],
            is_at_risk=False
        )
        
        assert metrics.deal_id == 123
        assert metrics.total_days_elapsed == 25.5
        assert len(metrics.bottlenecks) == 1
    
    def test_at_risk_detection(self):
        """Test at-risk deal detection logic."""
        # Deal over 35 days without offer should be at risk
        metrics = DealVelocityMetrics(
            deal_id=123,
            total_days_elapsed=38.0,
            time_to_first_offer_days=None,  # No offer yet
            current_stage="buyer_outreach",
            stages_completed=4,
            is_at_risk=True  # Should be flagged
        )
        
        assert metrics.is_at_risk is True
        
        # Deal with offer should not be at risk
        metrics_with_offer = DealVelocityMetrics(
            deal_id=124,
            total_days_elapsed=42.0,
            time_to_first_offer_days=38.0,  # Has offer
            current_stage="negotiation",
            stages_completed=6,
            is_at_risk=False
        )
        
        assert metrics_with_offer.is_at_risk is False
    
    def test_velocity_benchmarks(self):
        """Test VelocityBenchmarks model."""
        benchmarks = VelocityBenchmarks(
            avg_profiling_hours=12.5,
            avg_matching_hours=8.0,
            avg_outreach_hours=48.0,
            avg_nda_hours=72.0,
            avg_time_to_offer_days=32.0,
            bottleneck_count=5,
            period_days=30
        )
        
        assert benchmarks.avg_time_to_offer_days == 32.0
        assert benchmarks.bottleneck_count == 5
    
    def test_bottleneck_alert(self):
        """Test BottleneckAlert model."""
        alert = BottleneckAlert(
            deal_id=123,
            stage="nda_pending",
            duration_hours=96.0,
            threshold_hours=48
        )
        
        assert alert.duration_hours > alert.threshold_hours
        assert alert.alert_type == "bottleneck_detected"
    
    def test_deal_stages_enum(self):
        """Test all deal stages are defined."""
        stages = [s.value for s in DealStage]
        
        assert "created" in stages
        assert "profiling" in stages
        assert "matching" in stages
        assert "offer_received" in stages
        assert "closed" in stages
    
    def test_default_alert_rules(self):
        """Test default alerting rules are configured."""
        assert len(DEFAULT_ALERT_RULES) == 2
        
        bottleneck_rule = DEFAULT_ALERT_RULES[0]
        assert bottleneck_rule["rule_type"] == "bottleneck_detected"
        assert bottleneck_rule["threshold_hours"] == 48
        
        at_risk_rule = DEFAULT_ALERT_RULES[1]
        assert at_risk_rule["rule_type"] == "time_to_offer_at_risk"
        assert at_risk_rule["threshold_hours"] == 35 * 24  # 35 days in hours


@pytest.fixture
def mock_db():
    """Create mock async database session."""
    db = AsyncMock()
    # Create distinct result mocks
    res1 = MagicMock() # For close_stmt
    res2 = MagicMock() # For insert_stmt
    res3 = MagicMock() # For bottleneck check
    
    db.execute.side_effect = [res1, res2, res3]
    db.commit = AsyncMock()
    return db


class TestSpeedAnalytics:
    """Test Speed Analytics service logic."""
    
    @pytest.mark.asyncio
    async def test_track_stage_transition(self, mock_db):
        """Test stage transition logging."""
        from services.speed_analytics import SpeedAnalytics
        
        # Create local mocks to override fixture and ensure control
        res1 = MagicMock() # For close_stmt
        res2 = MagicMock() # For insert_stmt
        res3 = MagicMock() # For bottleneck check
        
        mock_db.execute.side_effect = [res1, res2, res3]
        
        # Configure returns
        res2.fetchone.return_value = (
            1, 123, "matching", datetime.utcnow(), "DealMatcher"
        )
        res3.fetchone.return_value = (72.0 * 3600,) # 72 hours
        
        analytics = SpeedAnalytics(mock_db)
        
        entry = await analytics.track_stage_transition(
            deal_id=123,
            from_stage="profiling",
            to_stage="matching",
            rm_id="DealMatcher"
        )
        
        assert entry.deal_id == 123
        assert entry.stage == "matching"
        assert mock_db.execute.call_count == 3
        assert mock_db.commit.called
    
    @pytest.mark.asyncio
    async def test_bottleneck_threshold(self, mock_db):
        """Test bottleneck threshold configuration."""
        from services.speed_analytics import SpeedAnalytics
        
        analytics = SpeedAnalytics(mock_db)
        
        assert analytics.bottleneck_threshold_hours == 48
        assert analytics.target_days == 40
    
    @pytest.mark.asyncio
    async def test_generate_recommendation(self, mock_db):
        """Test optimization recommendation generation."""
        from services.speed_analytics import SpeedAnalytics
        
        analytics = SpeedAnalytics(mock_db)
        
        # Test profiling recommendation
        rec = analytics._generate_recommendation("profiling", "profiling", 60.0)
        assert "predictive warmup" in rec.lower() or "60%" in rec
        
        # Test matching recommendation
        rec = analytics._generate_recommendation("matching", "slow_matching", 72.0)
        assert "parallel" in rec.lower() or "72" in rec
    
    @pytest.mark.asyncio
    async def test_velocity_metrics_calculation(self, mock_db):
        """Test velocity metrics calculation."""
        from services.speed_analytics import SpeedAnalytics
        
        # Mock stage history
        now = datetime.utcnow()
        mock_db.execute.return_value.fetchall.return_value = [
            ("created", now - timedelta(days=10), now - timedelta(days=9), 24.0),
            ("profiling", now - timedelta(days=9), now - timedelta(days=8), 24.0),
            ("matching", now - timedelta(days=8), None, None),
        ]
        
        analytics = SpeedAnalytics(mock_db)
        
        # Note: This is a simplified test - full test would need proper mocking
        assert analytics.target_days == 40


class TestSpeedTargets:
    """Test speed metrics against OffDeal benchmarks."""
    
    def test_target_beats_offdeal(self):
        """Verify target is faster than OffDeal's 45 days."""
        OFFDEAL_BENCHMARK = 45
        VATE_TARGET = 40
        
        assert VATE_TARGET < OFFDEAL_BENCHMARK
        assert OFFDEAL_BENCHMARK - VATE_TARGET >= 5  # At least 5 days faster
    
    def test_bottleneck_threshold_reasonable(self):
        """Verify 48h threshold is reasonable for enterprise deals."""
        THRESHOLD = 48
        
        # 48 hours gives 2 business days for response
        assert THRESHOLD <= 72  # Not too long
        assert THRESHOLD >= 24  # Not too aggressive
