"""
BizBuySell Stealth Radar — Autonomous Business Listing Extraction.
Uses Playwright with BrightData residential proxies to extract M&A targets
from business-for-sale marketplaces and feed them into the Cephly PE pipeline.
"""

from fastapi import APIRouter
from playwright.async_api import async_playwright
import asyncio
import logging
import os
import httpx
import re
from sqlalchemy import select

router = APIRouter(prefix="/v1/scrape", tags=["radar"])
logger = logging.getLogger(__name__)

# Proxy configuration for residential IP rotation
PROXY_URL = os.getenv(
    "BRIGHTDATA_PROXY_URL", 
    "http://brd-customer-xxxx:password@zproxy.lum-superproxy.io:22225"
)

CEPHLY_INTAKE_URL = os.getenv(
    "CEPHLY_INTAKE_URL",
    "http://cephly-temporal:8000/api/deals/intake"
)

# Target verticals to scrape
TARGET_URLS = [
    "https://www.bizbuysell.com/hvac-businesses-for-sale/",
    "https://www.bizbuysell.com/plumbing-businesses-for-sale/",
    "https://www.bizbuysell.com/electrical-businesses-for-sale/",
]

MAX_PAGES = int(os.getenv("SCRAPER_MAX_PAGES", "3"))


async def extract_listings_from_page(page) -> list[dict]:
    """
    Extracts structured listing data from a BizBuySell search results page.
    Returns a list of deal dicts ready for Cephly ingestion.
    """
    listings = []
    
    try:
        # BizBuySell listing cards are typically in a container with class "listing"
        # We use multiple selector strategies for resilience
        cards = await page.query_selector_all(".listing, .search-result, [class*='listing']")
        
        if not cards:
            # Fallback: try broader selectors
            cards = await page.query_selector_all("div[data-listing-id], .BusinessForSale")
            
        logger.info(f"Found {len(cards)} listing cards on page")
        
        for card in cards:
            try:
                # Extract business name
                name_el = await card.query_selector(
                    "h2 a, h3 a, .title a, .listing-title, [class*='title'] a"
                )
                name = await name_el.inner_text() if name_el else None
                
                if not name:
                    continue
                
                name = name.strip()
                
                # Extract asking price
                price_el = await card.query_selector(
                    ".price, .asking-price, [class*='price'], .listingDetailPrice"
                )
                price_text = await price_el.inner_text() if price_el else "Not Disclosed"
                price_text = price_text.strip()
                
                # Extract location
                location_el = await card.query_selector(
                    ".location, .city, [class*='location'], .listingLocation"
                )
                location = await location_el.inner_text() if location_el else "Unknown"
                location = location.strip()
                
                # Extract listing URL
                link = await name_el.get_attribute("href") if name_el else None
                if link and not link.startswith("http"):
                    link = f"https://www.bizbuysell.com{link}"
                
                # Determine seller motivation from context clues
                full_text = await card.inner_text()
                full_text_lower = full_text.lower()
                
                motivation = "Medium"
                high_motivation_signals = [
                    "motivated", "must sell", "retiring", "health", 
                    "relocating", "price reduced", "urgent", "below market"
                ]
                low_motivation_signals = [
                    "growing", "expanding", "profitable", "premium"
                ]
                
                if any(signal in full_text_lower for signal in high_motivation_signals):
                    motivation = "High"
                elif any(signal in full_text_lower for signal in low_motivation_signals):
                    motivation = "Low"
                
                # Try to extract a phone number from the card text (best-effort)
                # BizBuySell sometimes exposes contact numbers on listing cards
                phone_match = re.search(
                    r"\(?\d{3}\)?[\s\-\.]\d{3}[\s\-\.]\d{4}",
                    full_text
                )
                seller_phone = phone_match.group(0).strip() if phone_match else None

                listings.append({
                    "name": name[:255],  # Cap to DB column limit
                    "valuation": price_text[:50],
                    "seller_motivation": motivation,
                    "source_url": link,
                    "location": location[:100],
                    "seller_phone": seller_phone,  # None if not found on card
                })
                
            except Exception as e:
                logger.warning(f"Failed to parse listing card: {e}")
                continue
        
    except Exception as e:
        logger.error(f"Failed to extract listings from page: {e}")
    
    return listings


async def stealth_scrape_vertical(url: str) -> list[dict]:
    """
    Scrapes a single BizBuySell vertical (e.g., HVAC) across multiple pages.
    Returns all extracted listings as dicts.
    """
    all_listings = []
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            proxy={"server": PROXY_URL} if "xxxx" not in PROXY_URL else None
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080}
        )
        page = await context.new_page()
        
        try:
            for page_num in range(1, MAX_PAGES + 1):
                page_url = f"{url}{page_num}/" if page_num > 1 else url
                logger.info(f"Scraping page {page_num}: {page_url}")
                
                try:
                    await page.goto(page_url, timeout=60000, wait_until="domcontentloaded")
                    await page.wait_for_timeout(2000)  # Anti-bot delay
                    
                    listings = await extract_listings_from_page(page)
                    
                    if not listings:
                        logger.info(f"No listings found on page {page_num}. Stopping pagination.")
                        break
                    
                    all_listings.extend(listings)
                    logger.info(f"Extracted {len(listings)} listings from page {page_num}")
                    
                    # Respectful delay between pages
                    await asyncio.sleep(2 + (page_num * 0.5))
                    
                except Exception as e:
                    logger.error(f"Failed to scrape page {page_num}: {e}")
                    continue
                    
        except Exception as e:
            logger.error(f"Scraper fatal error for {url}: {e}")
        finally:
            await browser.close()
    
    return all_listings


async def ingest_to_radar(listings: list[dict]) -> dict:
    """
    Saves extracted listings to the local DealOpportunity table for RM review.
    This acts as the 'Gatekeeper' stage before Cephly intake.
    """
    from services.matcher import get_matcher
    from database import async_session_maker
    from models import Company
    import uuid

    matcher = get_matcher()
    ingested = 0
    skipped = 0
    failed = 0

    async with async_session_maker() as db:
        for listing in listings:
            try:
                # 1. Create or get the 'Seller' company record
                # We use the name as a weak unique identifier for radar leads
                stmt = select(Company).where(Company.name == listing["name"])
                res = await db.execute(stmt)
                existing = res.scalars().first()

                if existing:
                    skipped += 1
                    continue

                client_id = f"RADAR-{uuid.uuid4().hex[:8]}"
                new_company = Company(
                    client_id=client_id,
                    bank_id="RADAR_SOURCE", # Placeholder
                    name=listing["name"],
                    role="SELLER",
                    revenue=0, # Unknown initially
                    profile_data={
                        "industry": listing.get("location", "Unknown"), # We'll treat location as context for now
                        "source_url": listing.get("source_url"),
                        "radar_motivation": listing.get("seller_motivation"),
                        "location": listing.get("location")
                    },
                    status="PROCESSING"
                )
                db.add(new_company)
                await db.flush()

                # 2. Use Matcher to create DealOpportunities + AI Recommendations
                # This will place them in the PENDING_REVIEW queue
                # We match this seller against 'External' or 'Portfolio' buyers
                # For simplicity in this gatekeeper demo, we create a match record
                matches = [{
                    "buyer_id": "FIRM_BUYER_DEFAUT", # Placeholder for the user's firm
                    "buyer_name": "Investment Portfolio",
                    "match_score": 75.0 if listing["seller_motivation"] == "High" else 60.0,
                    "rationale": f"Extracted via Radar from {listing['source_url']}. Motivation is {listing['seller_motivation']}.",
                    "source": "radar"
                }]
                
                await matcher.create_deal_opportunities(client_id, matches)
                
                ingested += 1
                logger.info(f"Radar lead saved to Inbox: {listing['name']}")

            except Exception as e:
                failed += 1
                logger.error(f"Failed to save radar lead {listing.get('name')}: {e}")

        await db.commit()
    
    return {"ingested": ingested, "skipped": skipped, "failed": failed}


@router.post("/radar")
async def trigger_radar():
    """
    Launches a stealth scraping sweep across all target business verticals.
    Runs as a background task to instantly release the HTTP connection.
    """
    async def full_sweep():
        logger.info(f"=== RADAR SWEEP INITIATED ({len(TARGET_URLS)} verticals) ===")
        
        total_listings = []
        for url in TARGET_URLS:
            vertical_name = url.split("/")[-2].replace("-businesses-for-sale", "").upper()
            logger.info(f"Sweeping vertical: {vertical_name}")
            
            listings = await stealth_scrape_vertical(url)
            total_listings.extend(listings)
            logger.info(f"{vertical_name}: {len(listings)} targets extracted")
        
        logger.info(f"Total raw extractions: {len(total_listings)}")
        
        # Ingest all to the local Radar Inbox (Gatekeeper)
        result = await ingest_to_radar(total_listings)
        logger.info(
            f"=== RADAR SWEEP COMPLETE === "
            f"Saved to Inbox: {result['ingested']} | "
            f"Skipped: {result['skipped']} | "
            f"Failed: {result['failed']}"
        )
    
    asyncio.create_task(full_sweep())
    return {
        "status": "Radar Sweep Initiated", 
        "verticals": len(TARGET_URLS),
        "max_pages_per_vertical": MAX_PAGES,
        "network": "Distributed Proxy Array"
    }
