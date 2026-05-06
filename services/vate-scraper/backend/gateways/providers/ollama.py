import httpx
import json
from typing import Dict, Optional, Union, Any
from config import settings
from services.subsystem_logger import get_logger
from gateways.llm_gateway import LLMProvider
from circuitbreaker import circuit
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

logger = get_logger("gateways.ollama")

class OllamaProvider(LLMProvider):
    """
    Ollama LLM Provider implementation.
    Primary provider for VATE (Local/Cost-effective).
    Includes Circuit Breaker and Retry logic for resilience.
    """
    
    def __init__(self):
        self.base_url = settings.OLLAMA_URL
        self.model = settings.OLLAMA_MODEL
        self.client = httpx.AsyncClient(timeout=120.0)

    @property
    def provider_name(self) -> str:
        return "ollama"

    @circuit(failure_threshold=5, recovery_timeout=60, name="ollama_circuit")
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
        reraise=True
    )
    async def generate(
        self, 
        prompt: str, 
        system_prompt: Optional[str] = None,
        schema: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> Union[str, Dict[str, Any]]:
        
        url = f"{self.base_url}/api/generate"
        
        # Construct payload
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": kwargs
        }
        
        if system_prompt:
            payload["system"] = system_prompt
            
        if schema:
            payload["format"] = "json"
            # Note: Ollama JSON mode is best effort or requires specific prompting; 
            # ensure the prompt includes instructions to return JSON.

        try:
            response = await self.client.post(url, json=payload)
            response.raise_for_status()
            
            data = response.json()
            raw_response = data.get("response", "")
            
            if schema:
                try:
                    return json.loads(raw_response)
                except json.JSONDecodeError:
                    logger.error(f"Failed to decode JSON from Ollama: {raw_response[:200]}")
                    raise ValueError("Ollama failed to return valid JSON")
            
            return raw_response

        except httpx.RequestError as e:
            logger.error(f"Ollama connection error: {e}")
            raise
        except httpx.HTTPStatusError as e:
            logger.error(f"Ollama HTTP error: {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Ollama unexpected error: {e}")
            raise
