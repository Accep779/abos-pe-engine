"""
LLM Adapters for aBOS PE Engine.
Implements the shared LLMClient protocol.
"""

import os
import json
from typing import List, Dict, Any, Optional
from shared.py.audit_agents.types import LLMClient, LLMResponse, Message

try:
    import anthropic
    import openai
    from openai import AsyncOpenAI
    from anthropic import AsyncAnthropic
except ImportError:
    # These might be missing in some environments, we wrap them
    pass

class OpenAIAdapter(LLMClient):
    """Adapter for OpenAI API (and Ollama via OpenAI compatibility)."""
    def __init__(self, api_key: str, base_url: Optional[str] = None):
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    async def complete(
        self,
        messages: List[Message],
        system: Optional[str] = None,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        openai_messages = []
        if system:
            openai_messages.append({"role": "system", "content": system})
        
        for m in messages:
            # Map dataclass/dict to OpenAI's dict format
            role = m.role if hasattr(m, "role") else m["role"]
            content = m.content if hasattr(m, "content") else m["content"]
            openai_messages.append({"role": role, "content": content})

        response = await self.client.chat.completions.create(
            model="gpt-4o",  # Default, can be overridden by caller if needed
            messages=openai_messages,
            max_tokens=max_tokens,
            temperature=0,
        )
        
        content = response.choices[0].message.content or ""
        
        return LLMResponse(
            content=content,
            model=response.model,
            usage={
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens
            }
        )

class AnthropicAdapter(LLMClient):
    """Adapter for Anthropic Claude API."""
    def __init__(self, api_key: str):
        self.client = AsyncAnthropic(api_key=api_key)

    async def complete(
        self,
        messages: List[Message],
        system: Optional[str] = None,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        user_messages = []
        for m in messages:
            role = m.role if hasattr(m, "role") else m["role"]
            content = m.content if hasattr(m, "content") else m["content"]
            user_messages.append({"role": role, "content": content})

        response = await self.client.messages.create(
            model="claude-3-5-sonnet-20241022",
            max_tokens=max_tokens,
            system=system if system else "",
            messages=user_messages
        )
        
        return LLMResponse(
            content=response.content[0].text,
            model=response.model,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens
            }
        )

class OpenClawLLMAdapter(LLMClient):
    """
    Adapter that routes through the OpenClaw Gateway.
    """
    def __init__(self, gateway_url: str, api_key: str, tenant_id: str):
        import httpx
        self.client = httpx.AsyncClient(
            base_url=gateway_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "X-Tenant-ID": tenant_id
            },
            timeout=60.0
        )

    async def complete(
        self,
        messages: List[Message],
        system: Optional[str] = None,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        # Convert dataclasses to dicts for JSON serialization
        serialized_messages = []
        for m in messages:
            role = m.role if hasattr(m, "role") else m["role"]
            content = m.content if hasattr(m, "content") else m["content"]
            serialized_messages.append({"role": role, "content": content})

        payload = {
            "messages": serialized_messages,
            "system": system,
            "max_tokens": max_tokens
        }
        response = await self.client.post("/api/internal/llm/complete", json=payload)
        response.raise_for_status()
        data = response.json()
        
        return LLMResponse(
            content=data["content"],
            model=data.get("model", "gateway"),
            usage=data.get("usage", {})
        )