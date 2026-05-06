"""
Shared Deal contract models for the aBOS PE Engine.

These Pydantic schemas are the canonical API contracts passed between:
  - vate-scraper (producer) → cephly-temporal (consumer) via /api/deals/intake
  - command-center (consumer) ← cephly-temporal (producer) via /api/deals

IMPORTANT: These are Pydantic schemas ONLY (HTTP payload contracts).
SQLAlchemy ORM models remain service-local due to service-specific
database extensions (pgvector, JSONB, etc.).
"""

from enum import Enum
from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class DealStatus(str, Enum):
    """Canonical deal pipeline status values."""
    RADAR = "Radar"
    LOI_SENT = "LOI Sent"
    DUE_DILIGENCE = "Due Diligence"
    NDA_SIGNED = "NDA Signed"
    APPROVED = "Approved"
    APPROVED_AUTONOMOUS = "Approved (Autonomous)"
    ACQUIRED = "Acquired"
    FAILED_FINANCIAL = "Failed (Financial Risk)"
    FAILED_LEGAL = "Failed (Legal Risk)"
    FAILED = "Failed"


class DealIntakePayload(BaseModel):
    """
    Contract for deals submitted by the Vate Radar to Cephly Temporal.
    
    Used by:
      - vate-scraper/backend: when POSTing to /api/deals/intake
      - cephly-temporal/backend: when receiving at /api/deals/intake
    """
    name: str = Field(..., description="Business name", min_length=1, max_length=255)
    valuation: str = Field(..., description="Seller's asking price (e.g., '$2.5M')", max_length=50)
    seller_motivation: str = Field(
        default="Medium",
        description="Owner's urgency to sell",
        examples=["Low", "Medium", "High"]
    )
    seller_phone: Optional[str] = Field(None, description="Owner's contact phone number")
    location: Optional[str] = Field(None, description="Business location")
    source_url: Optional[str] = Field(None, description="Original listing URL")

    class Config:
        json_schema_extra = {
            "example": {
                "name": "Smith HVAC & Plumbing",
                "valuation": "$2.1M",
                "seller_motivation": "High",
                "seller_phone": "+1 (555) 123-4567",
                "location": "Dallas, TX",
                "source_url": "https://www.bizbuysell.com/hvac-deals/123"
            }
        }


class DealAuditResult(BaseModel):
    """
    Structured output from a specialist agent audit (Financial or Legal).
    Stored in the Deal ORM model's financial_audit / legal_audit JSON fields.
    """
    risk_score: int = Field(..., ge=0, le=100, description="0=no risk, 100=max risk")
    recommendation: str = Field(..., description="PROCEED, CAUTION, or REJECT")
    summary: str = Field(..., description="One-paragraph human-readable summary")
    details: Optional[Dict[str, Any]] = Field(
        default=None, 
        description="Raw agent reasoning and key findings"
    )
    cross_ex_notes: Optional[str] = Field(
        default=None,
        description="Legal agent's cross-examination of financial findings"
    )


class DealResponse(BaseModel):
    """Serialized deal returned by the Cephly REST API to the Command Center."""
    id: str
    name: str
    status: DealStatus
    valuation: Optional[str] = None
    seller_motivation: Optional[str] = None
    seller_phone: Optional[str] = None
    location: Optional[str] = None
    source_url: Optional[str] = None
    financial_audit: Optional[DealAuditResult] = None
    legal_audit: Optional[DealAuditResult] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
