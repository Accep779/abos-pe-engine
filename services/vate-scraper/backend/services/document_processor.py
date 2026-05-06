import fitz  # PyMuPDF
import json
from typing import Dict, Any
from services.inference_provider import MultiProviderService

class DocumentProcessor:
    def __init__(self):
        self.llm = MultiProviderService()

    async def extract_company_profile(self, file_path: str) -> Dict[str, Any]:
        """
        Extracts company profile from a PDF file using PyMuPDF and LLM.
        """
        text_content = ""
        try:
            doc = fitz.open(file_path)
            for page in doc:
                text_content += page.get_text() + "\n"
        except Exception as e:
            print(f"❌ PDF Error: {e}")
            return {"error": "Failed to read PDF"}

        return await self._parse_text_with_llm(text_content)

    async def _parse_text_with_llm(self, text: str) -> Dict[str, Any]:
        """
        Uses LLM to structure the raw text.
        """
        # Limit text length for token limits (e.g. 4000 chars roughly)
        truncated_text = text[:8000]
        
        prompt = f"""
        Extract the following Company Profile details from the text below as JSON:
        - name: Company Name
        - industry: Primary Industry
        - revenue: Revenue range or specific number (e.g. "$5M - $10M")
        - description: One sentence description
        
        Output valid JSON only.
        
        Text:
        {truncated_text}
        """
        
        try:
            response_text = await self.llm.generate(prompt, system_prompt="You are a data extraction assistant. Output pure JSON.")
            # Clean formatting if needed (remove markdown code blocks)
            cleaned_json = response_text.replace("```json", "").replace("```", "").strip()
            return json.loads(cleaned_json)
        except Exception as e:
            print(f"❌ LLM Parsing Error: {e}")
            # Fallback
            return {
                "name": "Extracted Company (Error)",
                "description": "Failed to extract structure.",
                "raw_text_preview": text[:100]
            }
