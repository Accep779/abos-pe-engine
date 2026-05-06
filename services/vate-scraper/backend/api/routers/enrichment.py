"""
External Enrichment Router - API endpoints for external data integration
Phase 3: OffDeal Competitive Response
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel

from database import get_async_db
from services.external_enricher import ExternalEnricher, calculate_match_confidence
from sqlalchemy import text

router = APIRouter(prefix="/enrich", tags=["External Enrichment"])


class EnrichmentRequest(BaseModel):
    """Request to enrich buyer universe."""
    industry: str
    min_revenue: Optional[float] = None
    max_results: int = 50


class CompanyResearchRequest(BaseModel):
    """Request to research a specific company."""
    company_name: str


class EnrichedCompany(BaseModel):
    """Enriched company data."""
    source: str
    company_name: str
    external_id: Optional[str] = None
    description: Optional[str] = None
    revenue_range: Optional[str] = None
    industries: Optional[List[str]] = None
    confidence: float
    merged_sources: Optional[List[str]] = None


class AcquisitionSignal(BaseModel):
    """Acquisition signal from news or filings."""
    source: str
    company_name: str
    signal_type: str
    title: Optional[str] = None
    description: Optional[str] = None
    url: Optional[str] = None
    published_at: Optional[str] = None
    relevance_score: float
    confidence: float


class CompanyResearch(BaseModel):
    """Complete research result for a company."""
    company_name: str
    sources_checked: List[str]
    investment_thesis: str
    target_industries: str
    confidence: float
    signals_count: int


@router.post("/universe", response_model=List[EnrichedCompany])
async def enrich_buyer_universe(
    request: EnrichmentRequest,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Expand buyer universe with external data sources.
    
    Queries:
    1. NewsAPI for acquisition signals
    2. OpenCorporates for company registrations
    3. Crunchbase for detailed company data (if API key configured)
    
    Results are deduplicated and sorted by confidence.
    """
    enricher = ExternalEnricher(db)
    
    results = await enricher.enrich_buyer_universe(
        industry=request.industry,
        min_revenue=request.min_revenue,
        max_results=request.max_results
    )
    
    return [
        EnrichedCompany(
            source=r.get("source", "unknown"),
            company_name=r.get("company_name", ""),
            external_id=r.get("external_id"),
            description=r.get("description"),
            revenue_range=r.get("revenue_range"),
            industries=r.get("categories") if isinstance(r.get("categories"), list) else None,
            confidence=r.get("confidence", 0.5),
            merged_sources=r.get("_merged_sources")
        )
        for r in results
    ]


@router.post("/research", response_model=CompanyResearch)
async def research_company(
    request: CompanyResearchRequest,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Complete research on a single company.
    
    This is the primary method called by BuyerEnricher to replace
    the simulated web research with real external data.
    """
    enricher = ExternalEnricher(db)
    
    research = await enricher.research_company(request.company_name)
    
    return CompanyResearch(
        company_name=research.get("company_name", request.company_name),
        sources_checked=research.get("sources_checked", []),
        investment_thesis=research.get("investment_thesis", ""),
        target_industries=research.get("target_industries", ""),
        confidence=research.get("confidence", 0.0),
        signals_count=len(research.get("signals", []))
    )


@router.get("/signals/{company_name}", response_model=List[AcquisitionSignal])
async def get_acquisition_signals(
    company_name: str,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Get acquisition signals for a company from all sources.
    
    Returns news mentions, filing changes, and other M&A indicators.
    """
    enricher = ExternalEnricher(db)
    
    signals = await enricher.get_acquisition_signals(company_name)
    
    return [
        AcquisitionSignal(
            source=s.get("source", "unknown"),
            company_name=s.get("company_name", company_name),
            signal_type=s.get("signal_type", "unknown"),
            title=s.get("title"),
            description=s.get("description"),
            url=s.get("url"),
            published_at=s.get("published_at"),
            relevance_score=s.get("relevance_score", 0.5),
            confidence=s.get("confidence", 0.4)
        )
        for s in signals
    ]


@router.get("/sources")
async def get_data_sources(
    db: AsyncSession = Depends(get_async_db)
):
    """Get configured external data sources and their status."""
    result = await db.execute(text("""
        SELECT source_name, source_type, rate_limit_per_minute, 
               confidence_weight, is_active
        FROM external_buyer_sources
        ORDER BY confidence_weight DESC
    """))
    
    sources = []
    for row in result.fetchall():
        sources.append({
            "name": row[0],
            "type": row[1],
            "rate_limit": row[2],
            "confidence_weight": float(row[3]) if row[3] else 0.5,
            "is_active": row[4]
        })
    
    return {
        "sources": sources,
        "confidence_weights": {
            "bank_native": 1.0,
            "external_api": 0.7,
            "scraped": 0.4
        }
    }


@router.post("/calculate-confidence")
async def calculate_blended_confidence(
    internal_score: float = Query(..., ge=0.0, le=1.0),
    external_score: float = Query(..., ge=0.0, le=1.0),
    source_type: str = Query(..., description="bank_native, external_api, or scraped")
):
    """
    Calculate blended confidence score for a match.
    
    Uses the confidence weighting algorithm from SPEC:
    - Bank-native: 1.0x weight
    - External API: 0.7x weight
    - Scraped: 0.4x weight
    """
    blended = calculate_match_confidence(internal_score, external_score, source_type)
    
    return {
        "internal_score": internal_score,
        "external_score": external_score,
        "source_type": source_type,
        "blended_confidence": round(blended, 4)
    }


@router.get("/cache/stats")
async def get_cache_stats(
    db: AsyncSession = Depends(get_async_db)
):
    """Get external data cache statistics."""
    result = await db.execute(text("""
        SELECT 
            COUNT(*) as total_cached,
            COUNT(CASE WHEN expires_at > NOW() THEN 1 END) as valid_cached,
            AVG(confidence_score) as avg_confidence,
            MAX(last_updated) as last_update
        FROM external_company_cache
    """))
    
    row = result.fetchone()
    
    return {
        "total_cached": row[0] or 0,
        "valid_cached": row[1] or 0,
        "avg_confidence": float(row[2]) if row[2] else 0,
        "last_update": row[3].isoformat() if row[3] else None,
        "cache_ttl_hours": 24
    }
