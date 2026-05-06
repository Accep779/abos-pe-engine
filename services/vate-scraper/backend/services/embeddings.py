import asyncio
import httpx
from typing import List, Protocol, Optional, Union
from pydantic import BaseModel
from config import settings
import logging

logger = logging.getLogger(__name__)

class EmbeddingProvider(Protocol):
    async def embed_query(self, text: str) -> List[float]:
        ...
        
    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        ...

class OllamaProvider:
    def __init__(self, url: str = settings.OLLAMA_URL, model: str = settings.OLLAMA_EMBED_MODEL):
        self.url = url
        self.model = model
        self.client = httpx.AsyncClient(timeout=120.0)
        self.semaphore = asyncio.Semaphore(5) # Max 5 parallel requests to local Ollama

    async def embed_query(self, text: str, retries: int = 3) -> List[float]:
        for attempt in range(retries):
            try:
                async with self.semaphore:
                    response = await self.client.post(
                        f"{self.url}/api/embeddings",
                        json={"model": self.model, "prompt": text}
                    )
                    response.raise_for_status()
                    return response.json()["embedding"]
            except Exception as e:
                if attempt == retries - 1:
                    logger.error(f"Ollama embedding failed after {retries} attempts: {e}")
                    raise
                await asyncio.sleep(1 * (attempt + 1))

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Parallel batching for Ollama using asyncio.gather and semaphore"""
        tasks = [self.embed_query(text) for text in texts]
        return await asyncio.gather(*tasks)

class OpenAIProvider:
    def __init__(self, api_key: str, model: str = "text-embedding-3-small"):
        self.api_key = api_key
        self.model = model
        self.client = httpx.AsyncClient(
            base_url="https://api.openai.com/v1",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=60.0
        )

    async def embed_query(self, text: str) -> List[float]:
        response = await self.client.post(
            "/embeddings",
            json={"model": self.model, "input": text}
        )
        response.raise_for_status()
        return response.json()["data"][0]["embedding"]

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        response = await self.client.post(
            "/embeddings",
            json={"model": self.model, "input": texts}
        )
        response.raise_for_status()
        return [item["embedding"] for item in response.json()["data"]]

class GeminiProvider:
    def __init__(self, api_key: str, model: str = "models/text-embedding-004"):
        self.api_key = api_key
        self.model = model
        self.client = httpx.AsyncClient(timeout=60.0)

    async def embed_query(self, text: str) -> List[float]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:embedContent?key={self.api_key}"
        response = await self.client.post(
            url,
            json={"content": {"parts": [{"text": text}]}}
        )
        response.raise_for_status()
        return response.json()["embedding"]["values"]

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:batchEmbedContents?key={self.api_key}"
        requests = [{"model": f"models/{self.model}", "content": {"parts": [{"text": t}]}} for t in texts]
        response = await self.client.post(
            url,
            json={"requests": requests}
        )
        response.raise_for_status()
        return [item["values"] for item in response.json()["embeddings"]]


class FailoverEmbeddingProvider:
    """Wrapper that tries primary provider first, then falls back to secondary"""
    def __init__(self, primary: EmbeddingProvider, secondaries: List[EmbeddingProvider]):
        self.primary = primary
        self.secondaries = secondaries

    async def embed_query(self, text: str) -> List[float]:
        try:
            return await self.primary.embed_query(text)
        except Exception as e:
            logger.warning(f"Primary embedding provider failed: {e}. Trying failovers...")
            for provider in self.secondaries:
                try:
                    return await provider.embed_query(text)
                except Exception as ex:
                    logger.warning(f"Failover provider failed: {ex}")
            raise RuntimeError("All embedding providers failed")

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        try:
            return await self.primary.embed_batch(texts)
        except Exception as e:
            logger.warning(f"Primary embedding provider failed batch: {e}. Trying failovers...")
            for provider in self.secondaries:
                try:
                    return await provider.embed_batch(texts)
                except Exception as ex:
                    logger.warning(f"Failover provider failed batch: {ex}")
            raise RuntimeError("All embedding providers failed batch")

def get_embedding_provider() -> EmbeddingProvider:
    """Factory to get preferred embedding provider from settings with failover"""
    
    # 1. Initialize Ollama (Primary/Local)
    primary = OllamaProvider()
    
    secondaries = []
    
    # 2. Initialize Fallbacks if keys exist
    if getattr(settings, "OPENAI_API_KEY", None):
        try:
            secondaries.append(OpenAIProvider(settings.OPENAI_API_KEY, getattr(settings, "OPENAI_EMBED_MODEL", "text-embedding-3-small")))
        except Exception as e:
            logger.warning(f"Failed to init OpenAI provider: {e}")
            
    if getattr(settings, "GEMINI_API_KEY", None):
        try:
            secondaries.append(GeminiProvider(settings.GEMINI_API_KEY, getattr(settings, "GEMINI_EMBED_MODEL", "text-embedding-004")))
        except Exception as e:
            logger.warning(f"Failed to init Gemini provider: {e}")
            
    # Return failover wrapper
    return FailoverEmbeddingProvider(primary, secondaries)

