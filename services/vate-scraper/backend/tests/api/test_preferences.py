import pytest
from httpx import AsyncClient
from sqlalchemy import select
from models import AIPreference

@pytest.mark.asyncio
async def test_search_preferences(async_client: AsyncClient, test_db):
    """Verify searching for preferences by specific RM ID"""
    # Setup: Create dummy preferences
    pref1 = AIPreference(
        rm_id="RM_TEST_1",
        preference_type="match_scoring",
        preference_key="industry_penalty",
        preference_value={"penalty": 0.5},
        active=True,
        confidence=0.8,
        times_applied=5
    )
    pref2 = AIPreference(
        rm_id="RM_TEST_2", # Different RM
        preference_type="match_scoring",
        preference_key="cash_threshold",
        preference_value={"min": 1000},
        active=True,
        confidence=0.8,
        times_applied=5
    )
    test_db.add_all([pref1, pref2])
    await test_db.commit()
    
    # Test: Search for RM_TEST_1
    response = await async_client.post("/preferences/search", params={"rm_id": "RM_TEST_1"})
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["rm_id"] == "RM_TEST_1"
    assert data[0]["preference_key"] == "industry_penalty"

@pytest.mark.asyncio
async def test_update_preference(async_client: AsyncClient, test_db):
    """Verify updating a preference"""
    # Setup
    pref = AIPreference(
        rm_id="RM_UPDATE",
        preference_type="match_scoring",
        preference_key="test_key",
        preference_value={"val": 10},
        active=True,
        confidence=0.8,
        times_applied=0
    )
    test_db.add(pref)
    await test_db.commit()
    await test_db.refresh(pref)
    
    # Test: Update active status
    response = await async_client.patch(f"/preferences/{pref.id}", json={"active": False})
    assert response.status_code == 200
    assert response.json()["active"] is False
    
    # Verify DB state
    updated = await test_db.get(AIPreference, pref.id)
    assert updated.active is False

@pytest.mark.asyncio
async def test_delete_preference(async_client: AsyncClient, test_db):
    """Verify soft delete"""
    # Setup
    pref = AIPreference(
        rm_id="RM_DELETE",
        preference_type="match_scoring",
        preference_key="test_key",
        preference_value={"val": 10},
        active=True,
        confidence=0.8,
        times_applied=0
    )
    test_db.add(pref)
    await test_db.commit()
    await test_db.refresh(pref)
    
    # Test: Delete
    response = await async_client.delete(f"/preferences/{pref.id}")
    assert response.status_code == 200
    
    # Verify DB state (Soft deleted)
    updated = await test_db.get(AIPreference, pref.id)
    assert updated.active is False
