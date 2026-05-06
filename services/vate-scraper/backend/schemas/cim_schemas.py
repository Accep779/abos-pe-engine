"""
CIM Schemas - Pydantic models for CIM generation
Phase 1: OffDeal Competitive Response
"""
from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from decimal import Decimal
from enum import Enum


class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    NEEDS_REVISION = "needs_revision"


class CIMSection(BaseModel):
    """Individual CIM section with content and metadata"""
    section_number: str = Field(..., description="Section number like '1.0', '1.1'")
    title: str
    content_markdown: str = ""
    data_sources: List[str] = Field(default_factory=list, description="Which agents/documents fed this")
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    generated_by: str = Field(default="", description="Agent name that generated this section")
    review_status: ReviewStatus = ReviewStatus.PENDING
    dependencies: List[str] = Field(default_factory=list, description="Other section numbers this depends on")
    generation_time_ms: int = 0


class CIMDocument(BaseModel):
    """Complete CIM package"""
    deal_id: int
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    sections: List[CIMSection] = Field(default_factory=list)
    total_pages: int = 0
    generation_time_seconds: int = 0
    avg_confidence: float = 0.0
    pptx_path: Optional[str] = None
    docx_path: Optional[str] = None
    xlsx_path: Optional[str] = None
    status: str = "pending"
    review_status: ReviewStatus = ReviewStatus.PENDING


class CIMGenerationRequest(BaseModel):
    """Request to generate a CIM for a deal"""
    deal_id: int
    sections_to_generate: Optional[List[str]] = None  # None = all sections
    regenerate_failed: bool = False
    triggered_by: Optional[str] = None


class CIMGenerationResponse(BaseModel):
    """Response from CIM generation"""
    cim_id: int
    deal_id: int
    status: str
    total_sections: int
    completed_sections: int
    pptx_path: Optional[str] = None
    docx_path: Optional[str] = None
    xlsx_path: Optional[str] = None
    generation_time_seconds: int
    error_message: Optional[str] = None


# Section definitions for CIM generation
CIM_SECTION_DEFINITIONS = [
    {"number": "1.0", "title": "Executive Summary", "dependencies": [], "agent": "CIMSummaryAgent"},
    {"number": "2.0", "title": "Company Overview", "dependencies": [], "agent": "CompanyProfiler"},
    {"number": "3.0", "title": "Market Analysis", "dependencies": ["2.0"], "agent": "MarketAnalysisAgent"},
    {"number": "4.0", "title": "Financial Performance", "dependencies": ["2.0"], "agent": "FinancialAnalysisAgent"},
    {"number": "5.0", "title": "Growth Opportunities", "dependencies": ["3.0", "4.0"], "agent": "GrowthOpportunityAgent"},
    {"number": "6.0", "title": "Management Team", "dependencies": [], "agent": "ManagementProfileAgent"},
    {"number": "7.0", "title": "Risk Factors", "dependencies": ["4.0", "5.0"], "agent": "RiskAnalysisAgent"},
    {"number": "8.0", "title": "Transaction Rationale", "dependencies": ["3.0", "5.0"], "agent": "TransactionRationaleAgent"},
    {"number": "9.0", "title": "Appendix", "dependencies": [], "agent": "AppendixAgent"},
    {"number": "10.0", "title": "Conclusion", "dependencies": ["1.0", "5.0", "7.0"], "agent": "CIMConclusionAgent"},
]


class FinancialModelSheet(BaseModel):
    """Individual sheet in the financial model"""
    name: str
    data: Dict[str, Any] = Field(default_factory=dict)
    formulas: Dict[str, str] = Field(default_factory=dict)  # Cell references to formulas


class FinancialModel(BaseModel):
    """Complete Excel financial model"""
    sheets: List[FinancialModelSheet] = Field(default_factory=list)
    comparable_companies: List[Dict[str, Any]] = Field(default_factory=list)
    valuation_summary: Dict[str, Any] = Field(default_factory=dict)


class ComparableCompany(BaseModel):
    """Comparable company for valuation analysis"""
    name: str
    industry: str
    revenue: Optional[float] = None
    ebitda: Optional[float] = None
    ev_revenue_multiple: Optional[float] = None
    ev_ebitda_multiple: Optional[float] = None
    pe_ratio: Optional[float] = None
    source: str = "internal"  # internal, external_api, scraped
    confidence_score: float = 1.0
