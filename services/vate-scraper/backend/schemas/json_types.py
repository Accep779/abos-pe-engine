from typing import List, Optional, Literal, Dict, Any
from pydantic import BaseModel, Field

class ProfileData(BaseModel):
    """Schema for Company.profile_data (JSONB)"""
    summary: Optional[str] = Field(None, description="AI-generated executive summary")
    products: Optional[List[str]] = Field(default_factory=list, description="List of key products/services")
    industry_tags: Optional[List[str]] = Field(default_factory=list, description="Industry classification tags")
    key_metrics: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Extracted financial or operational metrics")
    
    # Allow extra fields for backward compatibility or flexible enrichment
    class Config:
        extra = "allow"

class RMActionMetadata(BaseModel):
    """Schema for RMAction.metadata_json (JSONB)"""
    notes: Optional[str] = None
    reason: Optional[str] = None
    contact_method: Optional[Literal["email", "phone", "meeting"]] = None
    outcome: Optional[str] = None

class AIPreferenceValue(BaseModel):
    """Schema for AIPreference.preference_value (JSONB)"""
    score_adjustment: float = Field(..., description="Value to add/subtract from match score")
    reasoning: Optional[str] = Field(None, description="Why this adjustment exists")
    applies_to_sectors: Optional[List[str]] = None
    
    class Config:
        extra = "allow"
