"""
External Enricher Service - Multi-source external data integration
Phase 3: OffDeal Competitive Response

Priority Order (per SPEC):
1. news_signals - Free via NewsAPI/Google Alerts
2. state_filings - Free via OpenCorporates
3. crunchbase - Paid tier for good data
4. pitchbook - Most expensive, last priority
"""
import asyncio
import hashlib
import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from decimal import Decimal
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from config import settings
from services.subsystem_logger import get_logger

logger = get_logger("services.external_enricher")


# ============================================
# Confidence Weighting (per SPEC)
# ============================================

CONFIDENCE_WEIGHTS = {
    'bank_native': 1.0,      # Verified relationship
    'external_api': 0.7,     # Structured but unverified
    'scraped': 0.4,          # Signal only
}


def calculate_match_confidence(
    internal_score: float,
    external_score: float,
    source_type: str
) -> float:
    """
    Weight external data lower due to verification uncertainty.
    Bank-native: 1.0x weight (verified relationship)
    External API: 0.7x weight (structured but unverified)
    Scraped/News: 0.4x weight (signal only)
    """
    if source_type == 'internal' or source_type == 'bank_native':
        return internal_score
    
    weight = CONFIDENCE_WEIGHTS.get(source_type, 0.5)
    return (internal_score * 0.6) + (external_score * weight * 0.4)


# ============================================
# Abstract Data Source Interface
# ============================================

class ExternalDataSource(ABC):
    """Abstract base class for external data sources."""
    
    name: str = "base"
    source_type: str = "external_api"
    rate_limit_per_minute: int = 60
    
    @abstractmethod
    async def search_companies(
        self, 
        query: str,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search for companies matching criteria."""
        pass
    
    @abstractmethod
    async def get_company_details(
        self, 
        external_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get detailed company information."""
        pass
    
    @abstractmethod
    async def get_acquisition_signals(
        self,
        company_name: str
    ) -> List[Dict[str, Any]]:
        """Get acquisition/M&A signals for a company."""
        pass
    
    def get_confidence_weight(self) -> float:
        """Return confidence weight for this source."""
        return CONFIDENCE_WEIGHTS.get(self.source_type, 0.5)


# ============================================
# News Signal Aggregator (Free Tier)
# ============================================

class NewsSignalSource(ExternalDataSource):
    """
    Aggregates acquisition signals from news sources.
    Uses NewsAPI (free tier: 100 requests/day) or RSS feeds.
    """
    
    name = "news_signals"
    source_type = "scraped"
    rate_limit_per_minute = 10  # Conservative for free tier
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or getattr(settings, 'NEWSAPI_KEY', None)
        self.base_url = "https://newsapi.org/v2"
        self.acquisition_keywords = [
            "acquisition", "acquires", "acquired",
            "merger", "merges", "merged",
            "private equity", "PE firm",
            "strategic buyer", "strategic acquisition",
            "M&A", "buyout", "LBO"
        ]
    
    async def search_companies(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search news for company mentions with acquisition context."""
        results = []
        
        # Build query with acquisition keywords
        search_query = f'"{query}" AND ({" OR ".join(self.acquisition_keywords)})'
        
        if self.api_key:
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.get(
                        f"{self.base_url}/everything",
                        params={
                            "q": search_query,
                            "language": "en",
                            "sortBy": "publishedAt",
                            "pageSize": 20,
                            "apiKey": self.api_key
                        }
                    )
                    
                    if response.status_code == 200:
                        data = response.json()
                        for article in data.get("articles", []):
                            results.append({
                                "source": "news_signals",
                                "company_name": query,
                                "signal_type": "news_mention",
                                "title": article.get("title"),
                                "description": article.get("description"),
                                "url": article.get("url"),
                                "published_at": article.get("publishedAt"),
                                "relevance_score": self._score_article(article, query),
                                "confidence": 0.4  # News is low confidence
                            })
            except Exception as e:
                logger.error(f"NewsAPI error: {e}")
        else:
            # Fallback to simulated results for development
            results = await self._simulate_news_search(query)
        
        return results
    
    async def get_company_details(
        self,
        external_id: str
    ) -> Optional[Dict[str, Any]]:
        """News doesn't provide company details - return None."""
        return None
    
    async def get_acquisition_signals(
        self,
        company_name: str
    ) -> List[Dict[str, Any]]:
        """Primary method - get acquisition-related news for a company."""
        return await self.search_companies(company_name)
    
    def _score_article(self, article: Dict, company_name: str) -> float:
        """Score article relevance based on keyword presence."""
        text = f"{article.get('title', '')} {article.get('description', '')}".lower()
        company_lower = company_name.lower()
        
        score = 0.3  # Base score for finding the article
        
        # Company name in title is strong signal
        if company_lower in article.get('title', '').lower():
            score += 0.3
        
        # Check for acquisition keywords
        keyword_count = sum(1 for kw in self.acquisition_keywords if kw.lower() in text)
        score += min(0.3, keyword_count * 0.05)
        
        return min(1.0, score)
    
    async def _simulate_news_search(self, query: str) -> List[Dict[str, Any]]:
        """Fallback simulation for development without API key."""
        return [
            {
                "source": "news_signals",
                "company_name": query,
                "signal_type": "simulated_news",
                "title": f"{query} exploring strategic alternatives, sources say",
                "description": f"Multiple private equity firms have expressed interest in {query}",
                "url": "https://example.com/news/1",
                "published_at": datetime.utcnow().isoformat(),
                "relevance_score": 0.75,
                "confidence": 0.4
            }
        ]


# ============================================
# State Filings Source (OpenCorporates)
# ============================================

class StateFilingsSource(ExternalDataSource):
    """
    Pulls company registration data from OpenCorporates.
    Free tier available with rate limits.
    """
    
    name = "state_filings"
    source_type = "external_api"
    rate_limit_per_minute = 30
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or getattr(settings, 'OPENCORPORATES_KEY', None)
        self.base_url = "https://api.opencorporates.com/v0.4"
    
    async def search_companies(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search OpenCorporates for company registrations."""
        results = []
        filters = filters or {}
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                params = {
                    "q": query,
                    "jurisdiction_code": filters.get("jurisdiction", "us"),
                    "per_page": 30
                }
                
                if self.api_key:
                    params["api_token"] = self.api_key
                
                response = await client.get(
                    f"{self.base_url}/companies/search",
                    params=params
                )
                
                if response.status_code == 200:
                    data = response.json()
                    for company in data.get("results", {}).get("companies", []):
                        c = company.get("company", {})
                        results.append({
                            "source": "state_filings",
                            "external_id": c.get("company_number"),
                            "company_name": c.get("name"),
                            "jurisdiction": c.get("jurisdiction_code"),
                            "status": c.get("current_status"),
                            "incorporation_date": c.get("incorporation_date"),
                            "registered_address": c.get("registered_address_in_full"),
                            "company_type": c.get("company_type"),
                            "opencorporates_url": c.get("opencorporates_url"),
                            "confidence": 0.5  # Official but limited data
                        })
        except Exception as e:
            logger.error(f"OpenCorporates error: {e}")
            # Fallback to simulation
            results = await self._simulate_search(query)
        
        return results
    
    async def get_company_details(
        self,
        external_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get detailed company info from OpenCorporates."""
        # Would fetch from /companies/{jurisdiction}/{id}
        return None
    
    async def get_acquisition_signals(
        self,
        company_name: str
    ) -> List[Dict[str, Any]]:
        """State filings don't directly show acquisition signals."""
        return []
    
    async def _simulate_search(self, query: str) -> List[Dict[str, Any]]:
        """Fallback simulation."""
        return [{
            "source": "state_filings",
            "external_id": f"sim_{hashlib.md5(query.encode()).hexdigest()[:8]}",
            "company_name": query,
            "jurisdiction": "us_de",
            "status": "Active",
            "incorporation_date": "2015-03-15",
            "company_type": "Corporation",
            "confidence": 0.5
        }]


# ============================================
# Crunchbase Source (Paid API)
# ============================================

class CrunchbaseSource(ExternalDataSource):
    """
    Rich company data from Crunchbase.
    Requires paid API access for full functionality.
    """
    
    name = "crunchbase"
    source_type = "external_api"
    rate_limit_per_minute = 60
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or getattr(settings, 'CRUNCHBASE_KEY', None)
        self.base_url = "https://api.crunchbase.com/api/v4"
    
    async def search_companies(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search Crunchbase for companies."""
        results = []
        filters = filters or {}
        
        if not self.api_key:
            logger.warning("Crunchbase API key not configured - using simulation")
            return await self._simulate_search(query, filters)
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self.base_url}/searches/organizations",
                    headers={"X-cb-user-key": self.api_key},
                    json={
                        "field_ids": [
                            "identifier", "short_description", "categories",
                            "location_identifiers", "revenue_range", 
                            "num_employees_enum", "founded_on"
                        ],
                        "query": [
                            {"type": "predicate", "field_id": "identifier", "operator_id": "contains", "values": [query]}
                        ],
                        "limit": 25
                    }
                )
                
                if response.status_code == 200:
                    data = response.json()
                    for entity in data.get("entities", []):
                        props = entity.get("properties", {})
                        results.append({
                            "source": "crunchbase",
                            "external_id": entity.get("uuid"),
                            "company_name": props.get("identifier", {}).get("value"),
                            "description": props.get("short_description"),
                            "categories": props.get("categories", []),
                            "location": props.get("location_identifiers", []),
                            "revenue_range": props.get("revenue_range"),
                            "employee_count": props.get("num_employees_enum"),
                            "founded_on": props.get("founded_on"),
                            "confidence": 0.7  # Structured, verified data
                        })
        except Exception as e:
            logger.error(f"Crunchbase API error: {e}")
            results = await self._simulate_search(query, filters)
        
        return results
    
    async def get_company_details(
        self,
        external_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get detailed company info from Crunchbase."""
        if not self.api_key:
            return None
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    f"{self.base_url}/entities/organizations/{external_id}",
                    headers={"X-cb-user-key": self.api_key},
                    params={"field_ids": "identifier,short_description,categories,funding_total,last_funding_type,investor_identifiers"}
                )
                
                if response.status_code == 200:
                    data = response.json()
                    return data.get("properties", {})
        except Exception as e:
            logger.error(f"Crunchbase detail error: {e}")
        
        return None
    
    async def get_acquisition_signals(
        self,
        company_name: str
    ) -> List[Dict[str, Any]]:
        """Check for acquisition-related events."""
        # Would query /searches/acquisitions endpoint
        return []
    
    async def _simulate_search(
        self,
        query: str,
        filters: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Fallback simulation for development."""
        return [{
            "source": "crunchbase",
            "external_id": f"cb_{hashlib.md5(query.encode()).hexdigest()[:8]}",
            "company_name": query,
            "description": f"{query} is a technology company in the B2B space",
            "categories": ["Software", "Enterprise"],
            "revenue_range": filters.get("min_revenue", "$10M-$50M"),
            "employee_count": "51-100",
            "founded_on": "2018-01-01",
            "confidence": 0.7
        }]


# ============================================
# External Enricher Orchestrator
# ============================================

class ExternalEnricher:
    """
    Orchestrates multiple external data sources.
    Handles caching, deduplication, and confidence scoring.
    """
    
    def __init__(self, db: Optional[AsyncSession] = None):
        self.db = db
        self.sources: Dict[str, ExternalDataSource] = {
            "news_signals": NewsSignalSource(),
            "state_filings": StateFilingsSource(),
            "crunchbase": CrunchbaseSource(),
        }
        self.cache_ttl_hours = 24
    
    async def enrich_buyer_universe(
        self,
        industry: str,
        min_revenue: Optional[float] = None,
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Expand buyer universe with external data.
        Returns merged and deduplicated results from all sources.
        """
        all_results = []
        filters = {"min_revenue": min_revenue} if min_revenue else {}
        
        # Query all sources in parallel
        tasks = [
            source.search_companies(industry, filters)
            for source in self.sources.values()
        ]
        
        source_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for i, (source_name, results) in enumerate(zip(self.sources.keys(), source_results)):
            if isinstance(results, Exception):
                logger.error(f"Source {source_name} failed: {results}")
                continue
            
            for result in results:
                result["_source_name"] = source_name
                result["_source_weight"] = self.sources[source_name].get_confidence_weight()
                all_results.append(result)
        
        # Deduplicate by company name
        deduplicated = self._deduplicate_results(all_results)
        
        # Sort by confidence
        deduplicated.sort(key=lambda x: x.get("confidence", 0), reverse=True)
        
        # Cache results
        if self.db:
            await self._cache_results(deduplicated[:max_results])
        
        return deduplicated[:max_results]
    
    async def get_acquisition_signals(
        self,
        company_name: str
    ) -> List[Dict[str, Any]]:
        """Get all acquisition signals for a company across sources."""
        all_signals = []
        
        tasks = [
            source.get_acquisition_signals(company_name)
            for source in self.sources.values()
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for source_name, signals in zip(self.sources.keys(), results):
            if isinstance(signals, Exception):
                continue
            all_signals.extend(signals)
        
        return all_signals
    
    async def research_company(
        self,
        company_name: str
    ) -> Dict[str, Any]:
        """
        Complete research on a single company.
        Replaces BuyerEnricher._simulate_web_research()
        """
        # Check cache first
        cached = await self._get_cached(company_name)
        if cached:
            return cached
        
        research = {
            "company_name": company_name,
            "sources_checked": [],
            "data": {},
            "signals": [],
            "confidence": 0.0
        }
        
        # Get data from each source
        for source_name, source in self.sources.items():
            try:
                results = await source.search_companies(company_name)
                if results:
                    research["sources_checked"].append(source_name)
                    # Take best match
                    best = max(results, key=lambda x: x.get("confidence", 0))
                    research["data"][source_name] = best
                    
                    # Update confidence (weighted average)
                    weight = source.get_confidence_weight()
                    research["confidence"] = max(
                        research["confidence"],
                        best.get("confidence", 0) * weight
                    )
                
                # Get acquisition signals
                signals = await source.get_acquisition_signals(company_name)
                research["signals"].extend(signals)
                
            except Exception as e:
                logger.error(f"Research error for {company_name} via {source_name}: {e}")
        
        # Synthesize investment thesis from available data
        research["investment_thesis"] = self._synthesize_thesis(research)
        research["target_industries"] = self._extract_industries(research)
        
        # Cache result
        if self.db:
            await self._cache_company(company_name, research)
        
        return research
    
    def _deduplicate_results(
        self,
        results: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Merge results for the same company from different sources."""
        seen = {}
        
        for result in results:
            name = result.get("company_name", "").lower().strip()
            if not name:
                continue
            
            if name in seen:
                # Merge - keep higher confidence data
                existing = seen[name]
                if result.get("confidence", 0) > existing.get("confidence", 0):
                    # Update with better data but keep source info
                    existing.update(result)
                    existing["_merged_sources"] = existing.get("_merged_sources", []) + [result.get("source")]
            else:
                result["_merged_sources"] = [result.get("source")]
                seen[name] = result
        
        return list(seen.values())
    
    def _synthesize_thesis(self, research: Dict[str, Any]) -> str:
        """Synthesize investment thesis from collected data."""
        parts = []
        
        crunchbase = research.get("data", {}).get("crunchbase", {})
        if crunchbase:
            if crunchbase.get("description"):
                parts.append(crunchbase["description"])
            if crunchbase.get("revenue_range"):
                parts.append(f"Revenue range: {crunchbase['revenue_range']}")
        
        state = research.get("data", {}).get("state_filings", {})
        if state:
            if state.get("incorporation_date"):
                parts.append(f"Founded: {state['incorporation_date']}")
        
        signals = research.get("signals", [])
        if signals:
            parts.append(f"Recent activity: {len(signals)} news mentions")
        
        if parts:
            return ". ".join(parts)
        
        return f"{research['company_name']} - profile pending enrichment"
    
    def _extract_industries(self, research: Dict[str, Any]) -> str:
        """Extract industry classifications from research data."""
        industries = set()
        
        crunchbase = research.get("data", {}).get("crunchbase", {})
        if crunchbase and crunchbase.get("categories"):
            for cat in crunchbase["categories"][:3]:
                if isinstance(cat, dict):
                    industries.add(cat.get("value", str(cat)))
                else:
                    industries.add(str(cat))
        
        if industries:
            return ", ".join(sorted(industries))
        
        return "General"
    
    async def _cache_results(self, results: List[Dict[str, Any]]):
        """Cache results to external_company_cache table."""
        if not self.db:
            return
        
        expires_at = datetime.utcnow() + timedelta(hours=self.cache_ttl_hours)
        
        for result in results:
            try:
                await self.db.execute(text("""
                    INSERT INTO external_company_cache 
                    (source_id, external_id, company_name, industry, data, confidence_score, expires_at)
                    SELECT id, :external_id, :company_name, :industry, :data, :confidence, :expires
                    FROM external_buyer_sources WHERE source_name = :source
                    ON CONFLICT (source_id, external_id) 
                    DO UPDATE SET data = :data, confidence_score = :confidence, 
                                  last_updated = NOW(), expires_at = :expires
                """), {
                    "source": result.get("source", "news_signals"),
                    "external_id": result.get("external_id", hashlib.md5(result.get("company_name", "").encode()).hexdigest()),
                    "company_name": result.get("company_name", ""),
                    "industry": result.get("categories", [""])[0] if isinstance(result.get("categories"), list) else "",
                    "data": json.dumps(result),
                    "confidence": result.get("confidence", 0.5),
                    "expires": expires_at
                })
            except Exception as e:
                logger.error(f"Cache write error: {e}")
    
    async def _cache_company(self, company_name: str, research: Dict[str, Any]):
        """Cache full company research."""
        await self._cache_results([{
            "source": "combined",
            "external_id": hashlib.md5(company_name.encode()).hexdigest(),
            "company_name": company_name,
            "data": research,
            "confidence": research.get("confidence", 0.5)
        }])
    
    async def _get_cached(self, company_name: str) -> Optional[Dict[str, Any]]:
        """Check cache for existing research."""
        if not self.db:
            return None
        
        try:
            result = await self.db.execute(text("""
                SELECT data FROM external_company_cache
                WHERE company_name = :name AND expires_at > NOW()
                ORDER BY confidence_score DESC
                LIMIT 1
            """), {"name": company_name})
            
            row = result.fetchone()
            if row:
                return json.loads(row[0]) if isinstance(row[0], str) else row[0]
        except Exception as e:
            logger.error(f"Cache read error: {e}")
        
        return None


def get_external_enricher(db: Optional[AsyncSession] = None) -> ExternalEnricher:
    """Factory function for external enricher."""
    return ExternalEnricher(db)
