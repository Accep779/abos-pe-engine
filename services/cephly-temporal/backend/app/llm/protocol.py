"""
LLM Protocol - Provider-agnostic interface for LLM providers.
Phase 3: LLM Provider Abstraction

Defines the interface that all LLM adapters must implement.
"""

from dataclasses import dataclass
from typing import Protocol, List, Optional, Dict, Any, runtime_checkable
from enum import Enum


class LLMProvider(str, Enum):
    """Supported LLM providers."""
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    OLLAMA = "ollama"


@dataclass
class LLMUsage:
    """Token usage information."""
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass
class LLMMessage:
    """A message in the conversation."""
    role: str  # "system", "user", "assistant"
    content: str

    def to_dict(self) -> Dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass
class LLMResponse:
    """Response from an LLM completion."""
    content: str
    model: str
    usage: LLMUsage
    stop_reason: str  # "end_turn", "max_tokens", "stop_sequence"
    provider: LLMProvider

    def to_dict(self) -> Dict[str, Any]:
        return {
            "content": self.content,
            "model": self.model,
            "usage": {
                "prompt_tokens": self.usage.prompt_tokens,
                "completion_tokens": self.usage.completion_tokens,
                "total_tokens": self.usage.total_tokens,
            },
            "stop_reason": self.stop_reason,
            "provider": self.provider.value,
        }


@runtime_checkable
class LLMClient(Protocol):
    """
    Protocol for LLM clients.

    All LLM adapters must implement this interface to be used interchangeably.
    This allows the application to switch providers without changing code.
    """

    @property
    def provider(self) -> LLMProvider:
        """Return the provider type."""
        ...

    @property
    def default_model(self) -> str:
        """Return the default model for this provider."""
        ...

    async def complete(
        self,
        messages: List[LLMMessage],
        system: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0,
        model: Optional[str] = None,
        **kwargs: Any
    ) -> LLMResponse:
        """
        Generate a completion from the LLM.

        Args:
            messages: List of conversation messages
            system: Optional system prompt
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature (0.0 = deterministic)
            model: Model to use (defaults to provider's default)
            **kwargs: Provider-specific options

        Returns:
            LLMResponse with generated content and metadata

        Raises:
            LLMError: If the API call fails
        """
        ...

    async def complete_json(
        self,
        messages: List[LLMMessage],
        system: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0,
        model: Optional[str] = None,
        **kwargs: Any
    ) -> Dict[str, Any]:
        """
        Generate a completion and parse as JSON.

        This method handles JSON extraction from markdown code blocks
        and validates the result is valid JSON.

        Args:
            Same as complete()

        Returns:
            Parsed JSON dictionary

        Raises:
            LLMError: If the API call fails
            JSONDecodeError: If the response cannot be parsed as JSON
        """
        ...

    def supports_streaming(self) -> bool:
        """Return True if this provider supports streaming."""
        ...

    def supports_function_calling(self) -> bool:
        """Return True if this provider supports function calling."""
        ...


class LLMError(Exception):
    """Base exception for LLM errors."""

    def __init__(self, message: str, provider: LLMProvider, original_error: Optional[Exception] = None):
        super().__init__(message)
        self.provider = provider
        self.original_error = original_error


class LLMRateLimitError(LLMError):
    """Rate limit exceeded."""
    pass


class LLMTimeoutError(LLMError):
    """Request timed out."""
    pass


class LLMContentFilterError(LLMError):
    """Content filter triggered."""
    pass


class LLMUnavailableError(LLMError):
    """Provider is temporarily unavailable."""
    pass