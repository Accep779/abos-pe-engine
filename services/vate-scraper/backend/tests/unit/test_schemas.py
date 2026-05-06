from schemas.json_types import ProfileData, RMActionMetadata, AIPreferenceValue
import pytest
from pydantic import ValidationError

def test_profile_data_valid():
    """Test valid ProfileData instantiation"""
    data = {
        "summary": "Executive summary",
        "products": ["Product A", "Product B"],
        "industry_tags": ["Tech", "Finance"],
        "key_metrics": {"revenue": 1000000}
    }
    profile = ProfileData(**data)
    assert profile.summary == "Executive summary"
    assert len(profile.products) == 2
    assert profile.key_metrics["revenue"] == 1000000

def test_profile_data_extra_fields():
    """Test ProfileData allows extra fields"""
    data = {"summary": "Summary", "random_field": "allowed"}
    profile = ProfileData(**data)
    assert profile.summary == "Summary"
    assert getattr(profile, "random_field") == "allowed"

def test_rm_action_metadata():
    """Test RMActionMetadata validation"""
    # Valid
    valid = {"notes": "Approved", "outcome": "Approved", "contact_method": "email"}
    metadata = RMActionMetadata(**valid)
    assert metadata.contact_method == "email"

    # Invalid contact method
    with pytest.raises(ValidationError):
        RMActionMetadata(contact_method="smoke_signal")

def test_ai_preference_value():
    """Test AIPreferenceValue required fields"""
    with pytest.raises(ValidationError):
        AIPreferenceValue(reasoning="Missing required score")
        
    valid = AIPreferenceValue(score_adjustment=0.5, reasoning="Good fit")
    assert valid.score_adjustment == 0.5
