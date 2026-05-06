import logging
import re
import httpx
from bs4 import BeautifulSoup
from datetime import datetime
from typing import Dict, Any, List, Optional
from config import settings

logger = logging.getLogger(__name__)

class CompanyScraperService:
    """
    Scrapes company websites to extract business context and signals.
    Ported and adapted from Cephly's StoreScraperService.
    """
    
    def __init__(self):
        self.client = httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=True,
            headers={"User-Agent": "VateBot/1.0 (Banking Intelligence)"}
        )

    async def scrape_company(self, url: str) -> Dict[str, Any]:
        """Scrapes company homepage for metadata and business signals."""
        logger.info(f"🔍 Scaping company: {url}")
        
        try:
            if not url.startswith(('http://', 'https://')):
                url = f"https://{url}"
                
            response = await self.client.get(url)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            return {
                "title": self._get_title(soup),
                "description": self._get_meta(soup, "description"),
                "scraped_at": datetime.utcnow().isoformat(),
                "content_preview": self._extract_text(soup)[:2000]
            }
        except Exception as e:
            logger.error(f"Scrape failed for {url}: {e}")
            return {"error": str(e)}
        finally:
            await self.client.aclose()

    def _get_title(self, soup: BeautifulSoup) -> Optional[str]:
        tag = soup.find('title')
        return tag.get_text(strip=True) if tag else None

    def _get_meta(self, soup: BeautifulSoup, name: str) -> Optional[str]:
        tag = soup.find('meta', attrs={'name': name}) or soup.find('meta', attrs={'property': f'og:{name}'})
        return tag['content'] if tag and tag.get('content') else None

    def _extract_text(self, soup: BeautifulSoup) -> str:
        for s in soup(['script', 'style', 'nav', 'footer']):
            s.decompose()
        text = soup.get_text(separator=' ', strip=True)
        return re.sub(r'\s+', ' ', text).strip()
