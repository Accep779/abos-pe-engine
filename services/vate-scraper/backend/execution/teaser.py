from playwright.async_api import async_playwright, Browser, Playwright
from jinja2 import Environment, FileSystemLoader
from pathlib import Path
import asyncio
from datetime import datetime
from config import settings
from services.subsystem_logger import get_logger

logger = get_logger("execution.teaser")

class TeaserGenerator:
    """
    Professional PDF generation using HTML templates and Playwright.
    Optimized with browser session pooling and persistent instances.
    """
    
    _playwright: Optional[Playwright] = None
    _browser: Optional[Browser] = None
    _lock = asyncio.Lock()
    
    def __init__(self):
        template_dir = Path(__file__).parent.parent / "templates"
        self.template_env = Environment(
            loader=FileSystemLoader(str(template_dir))
        )
    
    async def _get_browser(self) -> Browser:
        """Get or create singleton browser instance"""
        async with self._lock:
            if not self._playwright:
                self._playwright = await async_playwright().start()
            if not self._browser:
                logger.info("🚀 Launching persistent Chromium instance for PDF generation")
                self._browser = await self._playwright.chromium.launch(headless=True)
            return self._browser

    async def generate(self, deal_data: dict) -> bytes:
        """Generate PDF for a deal opportunity using pooled browser"""
        
        # 1. Render HTML from Jinja2
        template = self.template_env.get_template('deal_teaser.html')
        html = template.render(
            **deal_data,
            generated_date=datetime.now().strftime('%B %d, %Y')
        )
        
        # 2. Convert to PDF via pooled browser
        try:
            browser = await self._get_browser()
            # Use a fresh context/page for each request to isolate sessions
            context = await browser.new_context()
            page = await context.new_page()
            
            await page.set_content(html, wait_until='networkidle')
            
            pdf_bytes = await page.pdf(
                format='A4',
                print_background=True,
                margin={'top': '15mm', 'bottom': '15mm', 'left': '15mm', 'right': '15mm'}
            )
            
            await context.close()
            return pdf_bytes
            
        except Exception as e:
            logger.error(f"❌ PDF Generation failed: {e}")
            raise

    async def shutdown(self):
        """Cleanly close browser on app shutdown"""
        async with self._lock:
            if self._browser:
                await self._browser.close()
                self._browser = None
            if self._playwright:
                await self._playwright.stop()
                self._playwright = None
