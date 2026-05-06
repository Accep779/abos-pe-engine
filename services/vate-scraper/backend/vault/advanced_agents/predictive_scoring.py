"""
[INTENDED FEATURE]: Classified as "Disconnected" in Dead Code Triage. NOT currently integrated.
Predictive Deal Scoring Model

Uses historical deal data to predict success probability.
Replaces rule-based heuristics with data-driven predictions.

Features:
- Predict deal close probability
- Time-to-close estimation
- At-risk deal detection (better than rule-based)
- Buyer engagement prediction
"""

from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
from dataclasses import dataclass
from sqlalchemy import select, func, and_, case
from sqlalchemy.ext.asyncio import AsyncSession
from database import async_session_maker
from models import DealOpportunity, DealStageHistory, Company, ExternalBuyer
import numpy as np
import logging

logger = logging.getLogger(__name__)


@dataclass
class DealPrediction:
    """Prediction result for a deal."""
    deal_id: int
    close_probability: float  # 0-1
    estimated_days_to_close: int
    risk_level: str  # low, medium, high, critical
    risk_factors: List[str]
    recommendations: List[str]
    confidence: float  # Model confidence in this prediction
    generated_at: datetime


class PredictiveDealScorer:
    """
    ML-based deal scoring using historical patterns.
    No external ML libraries - uses statistical analysis of historical data.
    """

    def __init__(self):
        self._historical_stats: Optional[Dict] = None
        self._last_stats_update: Optional[datetime] = None

    async def _ensure_stats(self):
        """Load historical statistics (cached)."""
        if self._historical_stats is None or \
           self._last_stats_update is None or \
           (datetime.utcnow() - self._last_stats_update).hours > 1:
            self._historical_stats = await self._calculate_historical_stats()
            self._last_stats_update = datetime.utcnow()

    async def _calculate_historical_stats(self) -> Dict:
        """Calculate statistics from historical deal data."""
        async with async_session_maker() as db:
            # Overall conversion rates by stage
            stage_stats = await self._calculate_stage_stats(db)

            # Average time in each stage
            stage_durations = await self._calculate_stage_durations(db)

            # Match score correlation with success
            score_correlation = await self._calculate_score_correlation(db)

            # Buyer type success rates
            buyer_stats = await self._calculate_buyer_stats(db)

            return {
                "stage_stats": stage_stats,
                "stage_durations": stage_durations,
                "score_correlation": score_correlation,
                "buyer_stats": buyer_stats,
                "calculated_at": datetime.utcnow().isoformat()
            }

    async def _calculate_stage_stats(self, db: AsyncSession) -> Dict:
        """Calculate success rates for deals at each stage."""
        result = await db.execute(
            select(
                DealOpportunity.stage,
                func.count(DealOpportunity.id).label("count"),
                func.sum(case((DealOpportunity.stage == "CLOSED", 1), else_=0)).label("closed")
            ).group_by(DealOpportunity.stage)
        )

        stats = {}
        for row in result:
            stage = row.stage
            total = row.count
            closed = row.closed or 0
            stats[stage] = {
                "total": total,
                "closed": closed,
                "conversion_rate": closed / total if total > 0 else 0
            }

        return stats

    async def _calculate_stage_durations(self, db: AsyncSession) -> Dict:
        """Calculate average duration in each stage."""
        result = await db.execute(
            select(
                DealStageHistory.stage,
                func.avg(DealStageHistory.duration_seconds).label("avg_duration")
            ).where(
                DealStageHistory.duration_seconds.isnot(None)
            ).group_by(DealStageHistory.stage)
        )

        return {
            row.stage: {
                "avg_seconds": float(row.avg_duration) if row.avg_duration else 0,
                "avg_days": float(row.avg_duration) / 86400 if row.avg_duration else 0
            }
            for row in result
        }

    async def _calculate_score_correlation(self, db: AsyncSession) -> Dict:
        """Calculate correlation between match score and success."""
        # Get all closed deals with their scores
        result = await db.execute(
            select(
                DealOpportunity.match_score,
                DealOpportunity.stage
            ).where(
                DealOpportunity.stage.in_(["CLOSED", "CLOSED_WON", "DEAD", "REJECTED"])
            )
        )

        scores_by_outcome = {"success": [], "failure": []}

        for row in result:
            score = float(row.match_score) if row.match_score else 0
            if row.stage in ["CLOSED", "CLOSED_WON"]:
                scores_by_outcome["success"].append(score)
            else:
                scores_by_outcome["failure"].append(score)

        # Calculate average scores
        avg_success = np.mean(scores_by_outcome["success"]) if scores_by_outcome["success"] else 0.7
        avg_failure = np.mean(scores_by_outcome["failure"]) if scores_by_outcome["failure"] else 0.5

        return {
            "avg_score_success": avg_success,
            "avg_score_failure": avg_failure,
            "score_threshold": (avg_success + avg_failure) / 2
        }

    async def _calculate_buyer_stats(self, db: AsyncSession) -> Dict:
        """Calculate success rates by buyer type."""
        # Join with companies to get buyer info
        result = await db.execute(
            select(
                Company.profile_data["buyer_type"].as_string(),
                func.count(DealOpportunity.id).label("count"),
                func.sum(case((DealOpportunity.stage == "CLOSED", 1), else_=0)).label("closed")
            ).join(
                Company, Company.client_id == DealOpportunity.buyer_id
            ).group_by(
                Company.profile_data["buyer_type"]
            )
        )

        stats = {}
        for row in result:
            buyer_type = row[0] or "UNKNOWN"
            total = row[1]
            closed = row[2] or 0
            stats[buyer_type] = {
                "total": total,
                "conversion_rate": closed / total if total > 0 else 0.3
            }

        return stats

    async def predict_deal_outcome(self, deal_id: int) -> Optional[DealPrediction]:
        """
        Predict outcome for a specific deal using historical patterns.
        """
        await self._ensure_stats()
        stats = self._historical_stats

        async with async_session_maker() as db:
            # Get deal data
            result = await db.execute(
                select(DealOpportunity, Company).join(
                    Company, Company.client_id == DealOpportunity.buyer_id
                ).where(DealOpportunity.id == deal_id)
            )
            row = result.first()

            if not row:
                return None

            deal, buyer = row

            # Calculate features
            features = await self._extract_features(deal, buyer, db)

            # Make prediction
            prediction = self._calculate_prediction(deal, features, stats)

            return prediction

    async def _extract_features(
        self,
        deal: DealOpportunity,
        buyer: Company,
        db: AsyncSession
    ) -> Dict[str, float]:
        """Extract features from deal for prediction."""
        features = {
            "match_score": float(deal.match_score) if deal.match_score else 0.5,
            "confidence_score": float(deal.confidence_score) if deal.confidence_score else 0.5,
            "days_in_current_stage": 0,
            "total_deal_days": 0,
            "num_stage_transitions": 0,
            "autopilot_enabled": 1.0 if deal.autopilot_enabled else 0.0,
        }

        # Get stage history
        history_result = await db.execute(
            select(DealStageHistory).where(
                DealStageHistory.deal_id == deal.id
            ).order_by(DealStageHistory.entered_at)
        )
        history = history_result.scalars().all()

        if history:
            features["num_stage_transitions"] = len(history)

            # Days in current stage
            current_stage_record = [h for h in history if h.exited_at is None]
            if current_stage_record:
                days_in_stage = (datetime.utcnow() - current_stage_record[0].entered_at).days
                features["days_in_current_stage"] = days_in_stage

            # Total deal age
            first_entry = history[0].entered_at
            features["total_deal_days"] = (datetime.utcnow() - first_entry).days

        # Velocity features
        if len(history) >= 2:
            durations = [h.duration_seconds for h in history if h.duration_seconds]
            if durations:
                features["avg_stage_duration"] = np.mean(durations) / 86400
                features["stage_duration_variance"] = np.var(durations) / (86400 ** 2)

        return features

    def _calculate_prediction(
        self,
        deal: DealOpportunity,
        features: Dict[str, float],
        stats: Dict
    ) -> DealPrediction:
        """Calculate prediction based on features and historical stats."""
        # Start with base probability from match score
        base_prob = features["match_score"]

        # Adjust based on stage
        stage = deal.stage
        stage_stats = stats.get("stage_stats", {}).get(stage, {})
        stage_conversion = stage_stats.get("conversion_rate", 0.5)

        # Blend match score with stage conversion rate
        prob = 0.6 * base_prob + 0.4 * stage_conversion

        # Adjust for velocity
        if features.get("days_in_current_stage", 0) > 7:
            # Deal is stuck - reduce probability
            prob *= 0.9

        if features.get("num_stage_transitions", 0) > 5:
            # Too many transitions might indicate issues
            prob *= 0.95

        # Adjust for autopilot
        if features.get("autopilot_enabled") == 1.0:
            prob *= 1.05  # Slight boost for autopilot

        # Clamp to 0-1
        prob = max(0.0, min(1.0, prob))

        # Calculate estimated days to close
        stage_durations = stats.get("stage_durations", {})
        remaining_stages = self._get_remaining_stages(stage)

        estimated_days = 0
        for remaining_stage in remaining_stages:
            avg_days = stage_durations.get(remaining_stage, {}).get("avg_days", 5)
            estimated_days += avg_days

        # Adjust based on current velocity
        if features.get("avg_stage_duration"):
            estimated_days *= features["avg_stage_duration"] / 5  # Normalize to expected

        # Determine risk level
        risk_factors = []
        recommendations = []

        if prob < 0.3:
            risk_level = "critical"
            risk_factors.append("Low match score")
            recommendations.append("Consider rematching with different criteria")
        elif prob < 0.5:
            risk_level = "high"
            risk_factors.append("Below-average conversion probability")
            recommendations.append("Enable autopilot or assign senior RM")
        elif prob < 0.7:
            risk_level = "medium"
            if features.get("days_in_current_stage", 0) > 7:
                risk_factors.append("Deal stuck in current stage")
                recommendations.append("Escalate or enable buyer outreach")
        else:
            risk_level = "low"
            recommendations.append("Monitor for completion")

        if features.get("days_in_current_stage", 0) > 14:
            risk_factors.append("Stagnant for >14 days")
            recommendations.append("Manual intervention recommended")

        # Model confidence based on data quality
        confidence = 0.7
        if features.get("num_stage_transitions", 0) > 0:
            confidence += 0.1
        if features.get("match_score", 0) > 0.7:
            confidence += 0.1

        return DealPrediction(
            deal_id=deal.id,
            close_probability=round(prob, 2),
            estimated_days_to_close=int(estimated_days),
            risk_level=risk_level,
            risk_factors=risk_factors,
            recommendations=recommendations,
            confidence=round(confidence, 2),
            generated_at=datetime.utcnow()
        )

    def _get_remaining_stages(self, current_stage: str) -> List[str]:
        """Get list of stages remaining from current position."""
        stage_order = [
            "PENDING_REVIEW",
            "APPROVED",
            "CONTACTED",
            "QUALIFIED",
            "NEGOTIATION",
            "DUE_DILIGENCE",
            "CLOSED"
        ]

        try:
            current_idx = stage_order.index(current_stage)
            return stage_order[current_idx + 1:]
        except ValueError:
            return []

    async def predict_portfolio_outcomes(self) -> Dict[str, Any]:
        """Predict outcomes for all active deals."""
        async with async_session_maker() as db:
            result = await db.execute(
                select(DealOpportunity).where(
                    DealOpportunity.stage.notin_(["CLOSED", "REJECTED", "DEAD"])
                )
            )
            deals = result.scalars().all()

            predictions = []
            for deal in deals:
                pred = await self.predict_deal_outcome(deal.id)
                if pred:
                    predictions.append(pred)

            # Aggregate statistics
            if not predictions:
                return {"predictions": [], "summary": {}}

            avg_probability = np.mean([p.close_probability for p in predictions])
            avg_days = np.mean([p.estimated_days_to_close for p in predictions])

            risk_distribution = {"low": 0, "medium": 0, "high": 0, "critical": 0}
            for p in predictions:
                risk_distribution[p.risk_level] = risk_distribution.get(p.risk_level, 0) + 1

            return {
                "predictions": [
                    {
                        "deal_id": p.deal_id,
                        "close_probability": p.close_probability,
                        "estimated_days": p.estimated_days_to_close,
                        "risk_level": p.risk_level,
                        "risk_factors": p.risk_factors
                    }
                    for p in predictions
                ],
                "summary": {
                    "total_active_deals": len(predictions),
                    "avg_close_probability": round(avg_probability, 2),
                    "avg_days_to_close": int(avg_days),
                    "risk_distribution": risk_distribution,
                    "high_risk_deals": risk_distribution.get("high", 0) + risk_distribution.get("critical", 0)
                }
            }

    async def get_at_risk_deals(self, threshold_days: int = 7) -> List[Dict]:
        """Get deals at risk of stalling using predictive model."""
        portfolio = await self.predict_portfolio_outcomes()

        at_risk = []
        for pred in portfolio.get("predictions", []):
            if pred["risk_level"] in ["high", "critical"]:
                at_risk.append(pred)
            elif pred["estimated_days"] > threshold_days * 2:
                at_risk.append(pred)

        return sorted(at_risk, key=lambda x: x["close_probability"])


# Singleton
_scorer: Optional[PredictiveDealScorer] = None


def get_predictive_scorer() -> PredictiveDealScorer:
    """Get the predictive scorer singleton."""
    global _scorer
    if _scorer is None:
        _scorer = PredictiveDealScorer()
    return _scorer
