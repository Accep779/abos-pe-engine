import pytest
import json
from unittest.mock import MagicMock, AsyncMock
from decimal import Decimal
from sqlalchemy import select
from intelligence.matcher import DealMatcher
from services.failure_reflector import FailureReflector
from models import AIPreference, DealOpportunity, Company

@pytest.mark.asyncio
async def test_rejection_to_preference_flow(test_db):
    """Verify that a rejected deal creates an AIPreference adjustment"""
    reflector = FailureReflector(db=test_db)
    
    # Mock deal and context
    deal = MagicMock(spec=DealOpportunity)
    deal.id = 999
    deal.seller_id = "S_1"
    deal.buyer_id = "B_1"
    
    rejection_reason = "The buyer industry is too far from our focus."
    rm_id = "RM_ALICE"
    
    # Mock LLM response for learning extraction
    reflector.client = AsyncMock()
    reflector.client.post.return_value = MagicMock(
        json=lambda: {"response": json.dumps({
            "category": "INDUSTRY_MISMATCH",
            "penalty": -25,
            "pref_key": "cross_industry_penalty",
            "reasoning": "RM prefers high industry alignment"
        })}
    )
    
    await reflector.learn_from_rejection(deal, rejection_reason, rm_id)
    
    # Verify preference creation
    stmt = select(AIPreference).filter(AIPreference.rm_id == rm_id)
    result = await test_db.execute(stmt)
    prefs = result.scalars().all()
    
    assert len(prefs) == 1
    assert prefs[0].preference_key == "cross_industry_penalty"
    val = json.loads(prefs[0].preference_value)
    assert val["penalty"] == -25

@pytest.mark.asyncio
async def test_matcher_applies_learned_preferences(test_db):
    """Verify that DealMatcher correctly applies learned preferences to scoring"""
    matcher = DealMatcher(db=test_db)
    rm_id = "RM_BOB"
    
    # Inject a preference manually
    pref = AIPreference(
        rm_id=rm_id,
        preference_type="match_scoring",
        preference_key="cross_industry_penalty",
        preference_value=json.dumps({"penalty": -30, "reason": "RM hates cross-industry deals"}),
        active=True
    )
    test_db.add(pref)
    await test_db.commit()
    
    # Mock context for scoring
    # In a real test we'd have companies, but here we test the adjustment logic
    base_score = 80.0
    buyer_row = {"client_id": "B_TEST", "name": "Buyer Test"}
    
    # Load prefs
    active_prefs = await matcher._load_preferences(rm_id)
    assert len(active_prefs) == 1
    
    # Apply prefs
    adjusted_score, adjustments = matcher._apply_preferences(base_score, buyer_row, active_prefs)
    
    assert adjusted_score == 50.0  # 80 - 30
    assert len(adjustments) == 1
    assert adjustments[0]["key"] == "cross_industry_penalty"
