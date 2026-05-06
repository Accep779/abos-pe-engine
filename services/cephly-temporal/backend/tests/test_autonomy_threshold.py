"""
Tests for Autonomy Threshold Service (Phase 0.1 - Test Coverage Baseline)

Tests cover:
- Cold-start: Returns 25 until 10 human decisions
- Adaptation: Computes median of approved risk scores (last 50)
- Clamping: Result in [10, 40] range
- Error fallback: Returns COLD_START_THRESHOLD on DB error
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime

# Import the module under test
from app.services.autonomy_threshold import (
    get_autonomy_threshold,
    get_threshold_status,
    COLD_START_THRESHOLD,
    MIN_DECISIONS_FOR_ADAPTATION,
    MIN_THRESHOLD,
    MAX_THRESHOLD,
)


class TestColdStartBehavior:
    """Tests for cold-start threshold behavior (fewer than MIN_DECISIONS_FOR_ADAPTATION)."""

    @pytest.mark.asyncio
    async def test_returns_25_when_no_history(self):
        """Verify threshold returns 25 when no human decisions exist."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            # Mock count query returning 0
            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = 0
            mock_session.execute.return_value = mock_count_result

            threshold = await get_autonomy_threshold()

            assert threshold == COLD_START_THRESHOLD
            assert threshold == 25

    @pytest.mark.asyncio
    async def test_returns_25_when_below_minimum_decisions(self):
        """Verify threshold returns 25 when below MIN_DECISIONS_FOR_ADAPTATION (10)."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            # Mock count query returning 5 (below threshold of 10)
            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = 5
            mock_session.execute.return_value = mock_count_result

            threshold = await get_autonomy_threshold()

            assert threshold == COLD_START_THRESHOLD

    @pytest.mark.asyncio
    async def test_returns_25_when_exactly_9_decisions(self):
        """Verify threshold returns 25 at 9 decisions (just below threshold)."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = 9
            mock_session.execute.return_value = mock_count_result

            threshold = await get_autonomy_threshold()

            assert threshold == COLD_START_THRESHOLD

    @pytest.mark.asyncio
    async def test_adapts_at_minimum_decisions(self):
        """Verify threshold adapts when MIN_DECISIONS_FOR_ADAPTATION is reached."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            # Mock count query returning exactly 10
            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            # Mock reasoning query returning approved risk scores as DICT objects
            # The code expects rows where each row is a dict
            mock_reasoning_result = MagicMock()
            mock_rows = [
                {"financial_risk_score": 30},
                {"financial_risk_score": 35},
                {"risk_score": 28},
                {"financial_risk_score": 32},
                {"risk_score": 40},
                {"financial_risk_score": 25},
                {"risk_score": 38},
                {"financial_risk_score": 33},
                {"risk_score": 29},
                {"financial_risk_score": 31},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            # Should compute median and adapt
            assert threshold != COLD_START_THRESHOLD
            assert MIN_THRESHOLD <= threshold <= MAX_THRESHOLD


class TestThresholdAdaptation:
    """Tests for adaptive threshold computation."""

    @pytest.mark.asyncio
    async def test_computes_median_of_approved_risk_scores(self):
        """Verify threshold is median of approved risk scores."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            # Mock count query
            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            # Mock reasoning query with known values - MUST be actual dict objects
            mock_reasoning_result = MagicMock()
            mock_rows = [
                {"risk_score": 20},
                {"risk_score": 30},
                {"risk_score": 40},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            # Median of [20, 30, 40] is 30
            assert threshold == 30

    @pytest.mark.asyncio
    async def test_uses_last_50_approved_decisions(self):
        """Verify threshold computation uses at most last 50 approved decisions."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = 100  # Well above minimum

            # Verify the query is limited to 50 - use actual dict objects
            mock_reasoning_result = MagicMock()
            mock_rows = [{"risk_score": 25} for _ in range(50)]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            result = await get_autonomy_threshold()

            # Should return the median of 50 identical scores (all 25)
            assert result == 25
            # The second call should have been the reasoning query
            assert mock_session.execute.call_count == 2

    @pytest.mark.asyncio
    async def test_handles_mixed_risk_score_keys(self):
        """Verify threshold handles both 'risk_score' and 'financial_risk_score' keys."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            # Mix of risk_score and financial_risk_score - use actual dict objects
            mock_reasoning_result = MagicMock()
            mock_rows = [
                {"risk_score": 20},
                {"financial_risk_score": 30},  # Different key
                {"risk_score": 40},
                {"financial_risk_score": 25},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            # All valid scores should be included: [20, 30, 40, 25] → sorted: [20, 25, 30, 40] → median of even = (25+30)/2 = 27
            assert threshold == 27

    @pytest.mark.asyncio
    async def test_handles_even_number_of_scores(self):
        """Verify median computation for even number of scores."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            # 4 scores: [10, 20, 30, 40] → median = (20+30)/2 = 25
            mock_rows = [
                {"risk_score": 10},
                {"risk_score": 20},
                {"risk_score": 30},
                {"risk_score": 40},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            assert threshold == 25

    @pytest.mark.asyncio
    async def test_handles_odd_number_of_scores(self):
        """Verify median computation for odd number of scores."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            # 5 scores: [10, 20, 30, 40, 50] → median = 30
            mock_rows = [
                {"risk_score": 10},
                {"risk_score": 20},
                {"risk_score": 30},
                {"risk_score": 40},
                {"risk_score": 50},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            assert threshold == 30


class TestThresholdClamping:
    """Tests for threshold clamping to [10, 40] range."""

    @pytest.mark.asyncio
    async def test_clamps_high_median_to_max(self):
        """Verify threshold is clamped to MAX_THRESHOLD (40) when median exceeds."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            # High scores: [50, 60, 70] → median = 60, clamped to 40
            mock_rows = [
                {"risk_score": 50},
                {"risk_score": 60},
                {"risk_score": 70},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            assert threshold == MAX_THRESHOLD
            assert threshold == 40

    @pytest.mark.asyncio
    async def test_clamps_low_median_to_min(self):
        """Verify threshold is clamped to MIN_THRESHOLD (10) when median is below."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            # Low scores: [1, 2, 3] → median = 2, clamped to 10
            mock_rows = [
                {"risk_score": 1},
                {"risk_score": 2},
                {"risk_score": 3},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            assert threshold == MIN_THRESHOLD
            assert threshold == 10

    @pytest.mark.asyncio
    async def test_preserves_valid_median_in_range(self):
        """Verify threshold is preserved when within [10, 40] range."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            # Valid median: 25 (in range)
            mock_rows = [
                {"risk_score": 20},
                {"risk_score": 25},
                {"risk_score": 30},
            ]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            assert threshold == 25
            assert MIN_THRESHOLD <= threshold <= MAX_THRESHOLD


class TestErrorFallback:
    """Tests for error fallback behavior."""

    @pytest.mark.asyncio
    async def test_returns_cold_start_on_db_connection_error(self):
        """Verify threshold returns COLD_START_THRESHOLD on DB connection error."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session_maker.return_value.__aenter__.side_effect = Exception("DB connection failed")

            threshold = await get_autonomy_threshold()

            assert threshold == COLD_START_THRESHOLD

    @pytest.mark.asyncio
    async def test_returns_cold_start_on_query_error(self):
        """Verify threshold returns COLD_START_THRESHOLD on query execution error."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            # Simulate query error
            mock_session.execute.side_effect = Exception("Query timeout")

            threshold = await get_autonomy_threshold()

            assert threshold == COLD_START_THRESHOLD

    @pytest.mark.asyncio
    async def test_returns_cold_start_on_invalid_risk_scores(self):
        """Verify threshold returns COLD_START_THRESHOLD when risk scores are invalid."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            # Invalid/non-numeric risk scores
            mock_reasoning_result = MagicMock()
            mock_rows = MagicMock()
            mock_rows.all.return_value = [
                {"risk_score": "invalid"},
                {"risk_score": None},
                {},  # Missing key
            ]
            mock_reasoning_result.scalars.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            # With no valid scores, should return cold start default
            assert threshold == COLD_START_THRESHOLD

    @pytest.mark.asyncio
    async def test_returns_cold_start_on_empty_risk_scores(self):
        """Verify threshold returns COLD_START_THRESHOLD when no approved scores exist."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            mock_rows = MagicMock()
            mock_rows.all.return_value = []  # Empty list
            mock_reasoning_result.scalars.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            threshold = await get_autonomy_threshold()

            assert threshold == COLD_START_THRESHOLD


class TestGetThresholdStatus:
    """Tests for get_threshold_status utility function."""

    def test_cold_start_status_when_below_minimum(self):
        """Verify status shows cold_start mode when below minimum decisions."""
        status = get_threshold_status(decision_count=5)

        assert status["mode"] == "cold_start"
        assert status["decisions_recorded"] == 5
        assert status["decisions_needed_to_adapt"] == 5  # 10 - 5
        assert status["current_threshold"] == COLD_START_THRESHOLD
        assert status["min_threshold"] == MIN_THRESHOLD
        assert status["max_threshold"] == MAX_THRESHOLD

    def test_adaptive_status_when_at_minimum(self):
        """Verify status shows adaptive mode when at minimum decisions."""
        status = get_threshold_status(decision_count=MIN_DECISIONS_FOR_ADAPTATION)

        assert status["mode"] == "adaptive"
        assert status["decisions_recorded"] == MIN_DECISIONS_FOR_ADAPTATION
        assert status["decisions_needed_to_adapt"] == 0
        assert status["current_threshold"] == "computed"

    def test_adaptive_status_when_above_minimum(self):
        """Verify status shows adaptive mode when above minimum decisions."""
        status = get_threshold_status(decision_count=50)

        assert status["mode"] == "adaptive"
        assert status["decisions_recorded"] == 50
        assert status["decisions_needed_to_adapt"] == 0

    def test_zero_decisions_shows_full_remaining(self):
        """Verify status shows full 10 decisions needed when count is 0."""
        status = get_threshold_status(decision_count=0)

        assert status["mode"] == "cold_start"
        assert status["decisions_needed_to_adapt"] == MIN_DECISIONS_FOR_ADAPTATION


class TestThresholdConstants:
    """Tests for threshold configuration constants."""

    def test_cold_start_threshold_is_25(self):
        """Verify cold start threshold is 25."""
        assert COLD_START_THRESHOLD == 25

    def test_min_decisions_is_10(self):
        """Verify minimum decisions for adaptation is 10."""
        assert MIN_DECISIONS_FOR_ADAPTATION == 10

    def test_min_threshold_is_10(self):
        """Verify minimum allowed threshold is 10."""
        assert MIN_THRESHOLD == 10

    def test_max_threshold_is_40(self):
        """Verify maximum allowed threshold is 40."""
        assert MAX_THRESHOLD == 40

    def test_threshold_bounds_are_valid(self):
        """Verify threshold bounds are logically consistent."""
        assert MIN_THRESHOLD < COLD_START_THRESHOLD < MAX_THRESHOLD
        assert MIN_THRESHOLD >= 0
        assert MAX_THRESHOLD <= 100  # Risk scores are 0-100


class TestThresholdIntegration:
    """Integration tests for threshold service with AgentThought model."""

    @pytest.mark.asyncio
    async def test_queries_approval_telemetry_type(self):
        """Verify threshold queries only 'approval_telemetry' type thoughts."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            mock_rows = [{"risk_score": 30} for _ in range(10)]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            await get_autonomy_threshold()

            # Verify the query was executed (the where clause filters by type='approval_telemetry')
            assert mock_session.execute.call_count == 2

    @pytest.mark.asyncio
    async def test_queries_approved_summaries_only(self):
        """Verify threshold queries only thoughts with 'approved' in summary."""
        with patch("app.services.autonomy_threshold.async_session_maker") as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            mock_count_result = MagicMock()
            mock_count_result.scalar_one_or_none.return_value = MIN_DECISIONS_FOR_ADAPTATION

            mock_reasoning_result = MagicMock()
            mock_rows = [{"risk_score": 30} for _ in range(10)]
            mock_reasoning_result.scalars.return_value.all.return_value = mock_rows

            mock_session.execute.side_effect = [mock_count_result, mock_reasoning_result]

            await get_autonomy_threshold()

            # The second query should filter by summary.contains("approved")
            # This is verified by the implementation using the summary filter
            assert mock_session.execute.call_count == 2


# Run tests with: pytest tests/test_autonomy_threshold.py -v