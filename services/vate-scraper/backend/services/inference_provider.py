import httpx
import logging
from typing import Optional, Dict, Any, List
from config import settings
import asyncio

logger = logging.getLogger(__name__)

class LLMProvider:
    async def generate(self, prompt: str, system_prompt: str = None) -> str:
        raise NotImplementedError

class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str, model: str):
        self.base_url = base_url
        self.model = model
        self.client = httpx.AsyncClient(timeout=60.0)

    async def generate(self, prompt: str, system_prompt: str = None) -> str:
        try:
            payload = {
                "model": self.model,
                "prompt": prompt,
                "stream": False
            }
            if system_prompt:
                payload["system"] = system_prompt
                
            response = await self.client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()
            return response.json()["response"]
        except Exception as e:
            logger.error(f"Ollama generation failed: {e}")
            raise

class OpenAIProvider(LLMProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model
        self.client = httpx.AsyncClient(
            base_url="https://api.openai.com/v1",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30.0
        )

    async def generate(self, prompt: str, system_prompt: str = None) -> str:
        try:
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})

            response = await self.client.post("/chat/completions", json={
                "model": self.model,
                "messages": messages
            })
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
        except Exception as e:
            logger.error(f"OpenAI generation failed: {e}")
            raise

class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model
        self.client = httpx.AsyncClient(
            base_url="https://api.anthropic.com/v1",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json"
            },
            timeout=30.0
        )

    async def generate(self, prompt: str, system_prompt: str = None) -> str:
        try:
            messages = [{"role": "user", "content": prompt}]
            payload = {
                "model": self.model,
                "messages": messages,
                "max_tokens": 1024
            }
            if system_prompt:
                payload["system"] = system_prompt

            response = await self.client.post("/messages", json=payload)
            response.raise_for_status()
            return response.json()["content"][0]["text"]
        except Exception as e:
            logger.error(f"Anthropic generation failed: {e}")
            raise

class MultiProviderService:
    def __init__(self):
        self.providers = []
        
        # 1. Ollama (Primary)
        if settings.OLLAMA_URL:
             # Default model 'llama3' or similar. Assuming config has it or defaulting.
             model = getattr(settings, "OLLAMA_MODEL", "llama3")
             self.providers.append(OllamaProvider(settings.OLLAMA_URL, model))
        
        # 2. Anthropic (Fallback 1)
        if hasattr(settings, "ANTHROPIC_API_KEY") and settings.ANTHROPIC_API_KEY:
            model = getattr(settings, "ANTHROPIC_MODEL", "claude-3-sonnet-20240229")
            self.providers.append(AnthropicProvider(settings.ANTHROPIC_API_KEY, model))

        # 3. OpenAI (Fallback 2)
        if hasattr(settings, "OPENAI_API_KEY") and settings.OPENAI_API_KEY:
            model = getattr(settings, "OPENAI_MODEL", "gpt-4-turbo-preview")
            self.providers.append(OpenAIProvider(settings.OPENAI_API_KEY, model))
            
        if not self.providers:
            logger.warning("No LLM Providers configured!")

    async def generate(self, prompt: str, system_prompt: str = None) -> str:
        errors = []
        for provider in self.providers:
            try:
                # logger.info(f"Trying provider: {provider.__class__.__name__}")
                return await provider.generate(prompt, system_prompt)
            except Exception as e:
                errors.append(f"{provider.__class__.__name__}: {str(e)}")
                continue
        
        raise Exception(f"All LLM providers failed: {', '.join(errors)}")
