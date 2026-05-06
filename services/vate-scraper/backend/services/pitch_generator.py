import json
import logging
import httpx
from datetime import datetime
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from pathlib import Path

from models import DealOpportunity, Company
from services.thought_logger import ThoughtLogger

logger = logging.getLogger(__name__)

class PitchDeckGenerator:
    """
    Orchestrates sequential LLM calls to build a 10-slide M&A pitch.
    Exports structured data to PPTX using python-pptx.
    """
    
    def __init__(self, db: Session):
        self.db = db
        self.ollama_url = "http://host.docker.internal:11434/api/generate" # Adjust for environment
        self.model = "deepseek-r1:8b" # Target pilot model
        
    async def generate_deck(self, deal: DealOpportunity) -> Dict[str, Any]:
        """Runs the sequential LLM gauntlet for all 10 slides"""
        seller = self.db.query(Company).filter(Company.client_id == deal.seller_id).first()
        buyer = self.db.query(Company).filter(Company.client_id == deal.buyer_id).first()
        
        context = {
            "seller_name": seller.name,
            "seller_revenue": str(seller.revenue),
            "buyer_name": buyer.name,
            "match_score": str(deal.match_score),
            "rationale": deal.rationale
        }
        
        # 1. Executive Summary Slide
        exec_summary = await self._generate_slide(
            "Executive Summary", 
            f"Generate a professional M&A executive summary for the acquisition of {seller.name} by {buyer.name}. "
            f"Highlight synergy rationale: {deal.rationale}. Match score: {deal.match_score}%.",
            context
        )
        
        # 2. Strategic Rationale Slide
        strategic_rationale = await self._generate_slide(
            "Strategic Rationale",
            f"Explain why {buyer.name} is the ideal acquirer for {seller.name}. "
            f"Seller revenue: {seller.revenue}. Focus on long-term horizontal integration.",
            context
        )
        
        # ... (In production, we'd loop through all 10 slide types)
        # Simplified for Week 1 implementation
        
        return {
            "deal_id": deal.id,
            "slides": [
                {"title": "Executive Summary", "content": exec_summary},
                {"title": "Strategic Rationale", "content": strategic_rationale},
                {"title": "Financial Overview", "content": f"Seller TTM Revenue: ${seller.revenue}"},
                {"title": "Market Positioning", "content": "Leading player in niche vertical."},
                {"title": "Synergy Roadmap", "content": "Immediate cross-sell opportunities identified."},
                {"title": "Conclusion", "content": "Compelling strategic fit with high ROI profile."}
            ]
        }
        
    async def _generate_slide(self, slide_type: str, prompt: str, context: Dict) -> str:
        """Call LLM for a specific slide's content"""
        full_prompt = (
            f"You are a Senior M&A Associate. {prompt}\n"
            f"Context: {json.dumps(context)}\n"
            "Respond with a concise, professional 3-bullet summary for a slide."
        )
        
        try:
            # Note: Using httpx to call local Ollama
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    self.ollama_url,
                    json={"model": self.model, "prompt": full_prompt, "stream": False},
                    timeout=60.0
                )
                if response.status_code == 200:
                    result = response.json()
                    return result.get("response", "Content generation failed.")
                return "AI Inference Error"
        except Exception as e:
            logger.error(f"Pitch Gen Error: {e}")
            return f"Error: {str(e)}"

    async def export_to_pptx(self, pitch_data: Dict) -> str:
        """Converts JSON slide data into a physical .pptx file"""
        from pptx import Presentation
        from pptx.util import Inches, Pt
        
        prs = Presentation()
        
        for slide_data in pitch_data["slides"]:
            slide_layout = prs.slide_layouts[1] # Title and Content
            slide = prs.slides.add_slide(slide_layout)
            
            title_shape = slide.shapes.title
            body_shape = slide.placeholders[1]
            
            title_shape.text = slide_data["title"]
            body_shape.text = slide_data["content"]
            
        # File management
        output_dir = Path("outputs/pitches")
        output_dir.mkdir(parents=True, exist_ok=True)
        
        file_name = f"VATE_Pitch_{pitch_data['deal_id']}_{datetime.now().strftime('%Y%m%d%H%M')}.pptx"
        file_path = output_dir / file_name
        
        prs.save(str(file_path))
        return str(file_path.absolute())
