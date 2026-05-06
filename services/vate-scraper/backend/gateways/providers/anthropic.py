import json
from typing import Dict, Optional, Union, Any
from anthropic import AsyncAnthropic
from config import settings
from services.subsystem_logger import get_logger
from gateways.llm_gateway import LLMProvider

logger = get_logger("gateways.anthropic")

class AnthropicProvider(LLMProvider):
    """
    Anthropic implementation (Claude 3.5 Sonnet).
    Fallback provider for specialized logic or failover.
    """
    
    def __init__(self):
        if not settings.ANTHROPIC_API_KEY:
            logger.warning("Anthropic API Key not found. Provider will likely fail if called.")
            
        self.client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        self.model = settings.ANTHROPIC_MODEL

    @property
    def provider_name(self) -> str:
        return "anthropic"

    async def generate(
        self, 
        prompt: str, 
        system_prompt: Optional[str] = None,
        schema: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> Union[str, Dict[str, Any]]:
        
        try:
            messages = [{"role": "user", "content": prompt}]
            
            # Prepare arguments
            api_kwargs = {
                "model": self.model,
                "messages": messages,
                "max_tokens": kwargs.get("max_tokens", 4096),
                "temperature": kwargs.get("temperature", 0.7),
            }
            
            if system_prompt:
                api_kwargs["system"] = system_prompt

            response = await self.client.messages.create(**api_kwargs)
            content = response.content[0].text
            
            if schema:
                # With Claude 3, we often rely on prompt engineering for JSON, 
                # or tool use if we were strictly using tool-use APIs.
                # For direct completion fallback:
                try:
                    # Clean markdown code blocks if present
                    if "```json" in content:
                        content = content.split("```json")[1].split("```")[0].strip()
                    elif "```" in content:
                         content = content.split("```")[1].split("```")[0].strip()
                        
                    return json.loads(content)
                except json.JSONDecodeError:
                    logger.error(f"Failed to decode JSON from Anthropic: {content[:200]}")
                    raise ValueError("Anthropic failed to return valid JSON")
            
            return content

        except Exception as e:
            logger.error(f"Anthropic error: {e}")
            raise
