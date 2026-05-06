from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
from database import get_db
from models import Company, ExternalBuyer, DealOpportunity
from pydantic import BaseModel
import base64
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/companies", tags=["Companies"])

class PaginationMeta(BaseModel):
    next_cursor: Optional[str] = None

class CompanyRead(BaseModel):
    client_id: str
    name: str | None
    role: str
    revenue: float | None
    status: str
    industry: Optional[str] = "Technology" # Default for MVP if missing in JSON
    match_count: int = 0 # Placeholder for now, or join count later
    last_updated: str | None = None

    class Config:
        from_attributes = True

class CompanyListResponse(BaseModel):
    items: List[CompanyRead]
    meta: PaginationMeta

# ... (ExternalBuyerRead definition remains) ...

def encode_cursor(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode()

def decode_cursor(cursor: str) -> str:
    try:
        return base64.urlsafe_b64decode(cursor.encode()).decode()
    except:
        return ""

@router.get("/", response_model=CompanyListResponse)
async def list_companies(
    cursor: Optional[str] = None, 
    limit: int = Query(20, le=100), 
    db: AsyncSession = Depends(get_db)
):
    """List internal portfolio companies with cursor-based pagination"""
    query = select(Company).order_by(Company.client_id).limit(limit + 1)
    
    if cursor:
        last_id = decode_cursor(cursor)
        if last_id:
            query = query.where(Company.client_id > last_id)
            
    result = await db.execute(query)
    companies = result.scalars().all()
    
    next_cursor = None
    if len(companies) > limit:
        next_cursor = encode_cursor(companies[limit-1].client_id)
        companies = companies[:limit]
    
    # Transform to Pydantic model with extra fields
    items = []
    for c in companies:
        items.append(CompanyRead(
            client_id=c.client_id,
            name=c.name,
            role=c.role,
            revenue=float(c.revenue) if c.revenue else 0.0,
            status=c.status,
            industry=c.profile_data.get("industry") if c.profile_data else "Unknown",
            match_count=5, # Mock count for demo "Ferrari" feel
            last_updated=c.created_at.strftime("%Y-%m-%d") if c.created_at else "Just now"
        ))

    return {
        "items": items,
        "meta": {"next_cursor": next_cursor}
    }

@router.get("/{client_id}", response_model=CompanyRead)
async def get_company(client_id: str, db: AsyncSession = Depends(get_db)):
    """Get a single company profile"""
    result = await db.execute(select(Company).where(Company.client_id == client_id))
    company = result.scalar_one_or_none()
    
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
        
    return CompanyRead(
        client_id=company.client_id,
        name=company.name,
        role=company.role,
        revenue=float(company.revenue) if company.revenue else 0.0,
        status=company.status,
        industry=company.profile_data.get("industry") if company.profile_data else "Unknown",
        match_count=5, 
        last_updated=company.created_at.strftime("%Y-%m-%d") if company.created_at else "Just now"
    )

class MatchRequest(BaseModel):
    client_id: str

@router.post("/{client_id}/matches", status_code=201)
async def generate_matches(client_id: str, db: AsyncSession = Depends(get_db)):
    """
    Trigger AI Matching for a company.
    Uses vector similarity (pgvector) to find semantically matching buyers.
    """
    from services.matcher import get_matcher

    # Verify company exists
    result = await db.execute(select(Company).where(Company.client_id == client_id))
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    try:
        # Perform AI matching using vector similarity
        matcher = get_matcher()
        matches = await matcher.find_matching_buyers(client_id, limit=10, min_score=0.6)

        # Create DealOpportunity records for top matches
        deal_ids = await matcher.create_deal_opportunities(
            seller_id=client_id,
            matches=matches,
            autopilot=False
        )

        return {
            "status": "success",
            "message": f"AI matching complete. Found {len(matches)} potential buyers.",
            "match_count": len(matches),
            "deals_created": len(deal_ids),
            "deal_ids": deal_ids,
            "top_matches": [
                {
                    "buyer_name": m["buyer_name"],
                    "match_score": m["match_score"],
                    "buyer_type": m["buyer_type"]
                }
                for m in matches[:5]
            ]
        }

    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"AI matching failed: {e}")
        raise HTTPException(status_code=500, detail=f"AI matching failed: {str(e)}")

class MatchResponse(BaseModel):
    id: int
    buyer_name: str
    buyer_type: str
    match_score: int
    rationale_summary: str

@router.get("/{client_id}/matches", response_model=List[MatchResponse])
async def get_company_matches(client_id: str, db: AsyncSession = Depends(get_db)):
    """Get AI-identified matches for a company from DealOpportunity records."""

    # Verify company exists
    result = await db.execute(select(Company).where(Company.client_id == client_id))
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    # Query actual deal opportunities from database
    deals_result = await db.execute(
        select(DealOpportunity, Company)
        .join(Company, Company.client_id == DealOpportunity.buyer_id)
        .where(DealOpportunity.seller_id == client_id)
        .order_by(DealOpportunity.match_score.desc())
        .limit(20)
    )

    matches = []
    for deal, buyer in deals_result:
        buyer_type = buyer.profile_data.get("buyer_type", "Strategic") if buyer.profile_data else "Strategic"

        matches.append(MatchResponse(
            id=deal.id,
            buyer_name=buyer.name or "Unknown",
            buyer_type=buyer_type,
            match_score=int(deal.match_score * 100),
            rationale_summary=deal.rationale or f"AI-matched based on semantic profile alignment ({deal.match_score * 100:.0f}% score)"
        ))

    # If no matches found, suggest running matching first
    if not matches:
        return []

    return matches

@router.get("/{client_id}/valuation")
async def estimate_company_valuation(client_id: str, db: AsyncSession = Depends(get_db)):
    """
    Estimate company valuation based on industry multiples and comparable exits.
    Returns value range, metrics, and recent comparable transactions.
    """
    from services.valuation_engine import ValuationEngine
    
    engine = ValuationEngine()
    try:
        return await engine.estimate_valuation(client_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{client_id}/comps")
async def get_market_comparables(
    client_id: str,
    months: int = Query(12, ge=1, le=36),
    limit: int = Query(5, ge=1, le=10),
    db: AsyncSession = Depends(get_db)
):
    """
    Fetch comparable business exits in the same sector and revenue band.
    Provides market context for deal valuation and deal memos.
    """
    from services.comps_engine import CompsEngine

    engine = CompsEngine()
    try:
        return await engine.get_market_comps(client_id, months_back=months, max_results=limit)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class CSVUploadResponse(BaseModel):
    success_count: int
    error_count: int
    errors: List[dict]
    created_company_ids: List[str]
    message: str


@router.post("/upload", response_model=CSVUploadResponse)
async def upload_companies_csv(
    file: UploadFile = File(...),
    bank_id: str = Form("default_bank"),
    uploaded_by: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db)
):
    """
    Upload companies from CSV file.

    Expected CSV columns (flexible):
    - name (required): Company name
    - industry/sector: Business sector
    - revenue/annual_revenue: Annual revenue (supports $1.5M, 1500000, etc.)
    - description: Business description
    - location/headquarters: Company location
    - employees/headcount: Employee count
    - website: Company website

    Process:
    1. Parse CSV and validate data
    2. Create Company records with role='SELLER'
    3. Generate AI embeddings for semantic matching
    4. Return import results with success/error counts

    After upload, call POST /companies/{id}/matches to find buyers.
    """
    from services.csv_importer import import_companies_from_csv

    # Validate file type
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="File must be a CSV")

    try:
        # Read file content
        content = await file.read()

        if len(content) == 0:
            raise HTTPException(status_code=400, detail="File is empty")

        if len(content) > 10 * 1024 * 1024:  # 10MB limit
            raise HTTPException(status_code=400, detail="File too large (max 10MB)")

        # Import companies
        result = await import_companies_from_csv(
            db=db,
            file_content=content,
            bank_id=bank_id,
            uploaded_by=uploaded_by,
            filename=file.filename
        )

        # Generate message
        if result.success_count > 0:
            message = f"Successfully imported {result.success_count} companies"
            if result.error_count > 0:
                message += f" ({result.error_count} errors)"
        else:
            message = f"Import failed: {result.error_count} errors"

        return CSVUploadResponse(
            success_count=result.success_count,
            error_count=result.error_count,
            errors=result.errors,
            created_company_ids=result.created_company_ids,
            message=message
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"CSV upload failed: {e}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")
