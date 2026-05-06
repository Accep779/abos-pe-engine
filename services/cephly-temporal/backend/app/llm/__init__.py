"""
LLM Provider Abstraction Layer
Phase 3: LLM Provider Abstraction

This module provides a unified interface for LLM providers (Anthropic, OpenAI, Ollama).
"""

from .protocol import LLMClient, LLMResponse, LLMMessage, LLMUsage
from .adapters import AnthropicAdapter, OpenAIAdapter, OllamaAdapter
from .factory import LLMClientFactory, get_llm_client, get_llm_client_for_tenant

__all__ = [
    # Protocol
    "LLMClient",
    "LLMResponse",
    "LLMMessage",
    "LLMUsage",
    # Adapters
    "AnthropicAdapter",
    "OpenAIAdapter",
    "OllamaAdapter",
    # Factory
    "LLMClientFactory",
    "get_llm_client",
    "get_llm_client_for_tenant",
]