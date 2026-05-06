"""
LLM Client Factory - Creates LLM clients based on configuration.
Phase 3: LLM Provider Abstraction

Provides factory functions and fallback logic for LLM client creation.
"""

import os
from typing import Optional, Tuple
from dataclasses import dataclass
import logging

from .protocol import LLMClient, LLMProvider, LLMError, LLMRateLimitError, LLMUnavailableError
from .adapters import AnthropicAdapter, OpenAIAdapter, OllamaAdapter

logger = logging.getLogger(__name__)


@dataclass
class LLMConfig:
    """Configuration for LLM client."""
    provider: LLMProvider
    model: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    max_tokens: int = 4096
    temperature: float = 0.0
    fallback_provider: Optional[LLMProvider] = None
    fallback_model: Optional[str] = None


class LLMClientFactory:
    """
    Factory for creating LLM clients.

    Supports per-tenant configuration and automatic fallback.
    """

    # Default models per provider
    DEFAULT_MODELS = {
        LLMProvider.ANTHROPIC: "claude-3-5-sonnet-20241022",
        LLMProvider.OPENAI: "gpt-4o",
        LLMProvider.OLLAMA: "llama3",
    }

    # Fallback order when primary fails
    FALLBACK_ORDER = {
        LLMProvider.ANTHROPIC: [LLMProvider.OPENAI, LLMProvider.OLLAMA],
        LLMProvider.OPENAI: [LLMProvider.ANTHROPIC, LLMProvider.OLLAMA],
        LLMProvider.OLLAMA: [LLMProvider.OPENAI, LLMProvider.ANTHROPIC],
    }

    @classmethod
    def create(cls, config: LLMConfig) -> LLMClient:
        """
        Create an LLM client based on configuration.

        Args:
            config: LLM configuration

        Returns:
            LLMClient instance

        Raises:
            ValueError: If required configuration is missing
        """
        provider = config.provider
        model = config.model or cls.DEFAULT_MODELS.get(provider)

        if provider == LLMProvider.ANTHROPIC:
            return AnthropicAdapter(
                api_key=config.api_key,
                default_model=model
            )
        elif provider == LLMProvider.OPENAI:
            return OpenAIAdapter(
                api_key=config.api_key,
                default_model=model
            )
        elif provider == LLMProvider.OLLAMA:
            return OllamaAdapter(
                base_url=config.base_url,
                default_model=model
            )
        else:
            raise ValueError(f"Unknown LLM provider: {provider}")

    @classmethod
    def create_with_fallback(
        cls,
        primary_config: LLMConfig,
        fallback_configs: Optional[list[LLMConfig]] = None
    ) -> "FallbackLLMClient":
        """
        Create an LLM client with automatic fallback on failure.

        Args:
            primary_config: Primary LLM configuration
            fallback_configs: Optional list of fallback configurations

        Returns:
            FallbackLLMClient that tries primary first, then fallbacks
        """
        primary_client = cls.create(primary_config)

        # Generate fallback clients if not provided
        if fallback_configs is None:
            fallback_configs = cls._get_default_fallback_configs(primary_config.provider)

        fallback_clients = [cls.create(cfg) for cfg in fallback_configs]

        return FallbackLLMClient(
            primary_client=primary_client,
            fallback_clients=fallback_clients
        )

    @classmethod
    def _get_default_fallback_configs(cls, primary_provider: LLMProvider) -> list[LLMConfig]:
        """Get default fallback configurations based on primary provider."""
        fallback_order = cls.FALLBACK_ORDER.get(primary_provider, [])
        configs = []

        for provider in fallback_order:
            if provider == LLMProvider.ANTHROPIC:
                api_key = os.getenv("ANTHROPIC_API_KEY")
                if api_key:
                    configs.append(LLMConfig(provider=provider, api_key=api_key))
            elif provider == LLMProvider.OPENAI:
                api_key = os.getenv("OPENAI_API_KEY")
                if api_key:
                    configs.append(LLMConfig(provider=provider, api_key=api_key))
            elif provider == LLMProvider.OLLAMA:
                # Ollama doesn't require API key, just needs server running
                configs.append(LLMConfig(provider=provider))

        return configs


class FallbackLLMClient(LLMClient):
    """
    LLM Client wrapper that falls back to alternative providers on failure.

    Primary client is tried first. If it fails with a retriable error
    (rate limit, timeout, unavailable), the next fallback client is tried.
    """

    def __init__(
        self,
        primary_client: LLMClient,
        fallback_clients: list[LLMClient]
    ):
        self._primary = primary_client
        self._fallbacks = fallback_clients
        self._all_clients = [primary_client] + fallback_clients

    @property
    def provider(self) -> LLMProvider:
        return self._primary.provider

    @property
    def default_model(self) -> str:
        return self._primary.default_model

    async def complete(
        self,
        messages: list,
        system: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0,
        model: Optional[str] = None,
        **kwargs
    ):
        """Try primary client, then fallbacks on failure."""
        last_error = None

        for i, client in enumerate(self._all_clients):
            try:
                logger.debug(f"Trying LLM client {i}: {client.provider.value}")
                return await client.complete(
                    messages=messages,
                    system=system,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    model=model,
                    **kwargs
                )
            except (LLMRateLimitError, LLMTimeoutError, LLMUnavailableError) as e:
                last_error = e
                logger.warning(
                    f"LLM client {client.provider.value} failed: {e}. "
                    f"Trying next fallback..."
                )
                continue
            except LLMError as e:
                # Non-retriable error, don't try fallbacks
                raise

        # All clients failed
        raise last_error or LLMError(
            "All LLM providers failed",
            provider=self._primary.provider
        )

    async def complete_json(
        self,
        messages: list,
        system: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0,
        model: Optional[str] = None,
        **kwargs
    ):
        """Try primary client, then fallbacks on failure."""
        last_error = None

        for i, client in enumerate(self._all_clients):
            try:
                logger.debug(f"Trying LLM client {i}: {client.provider.value}")
                return await client.complete_json(
                    messages=messages,
                    system=system,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    model=model,
                    **kwargs
                )
            except (LLMRateLimitError, LLMTimeoutError, LLMUnavailableError) as e:
                last_error = e
                logger.warning(
                    f"LLM client {client.provider.value} failed: {e}. "
                    f"Trying next fallback..."
                )
                continue
            except LLMError as e:
                raise

        raise last_error or LLMError(
            "All LLM providers failed",
            provider=self._primary.provider
        )

    def supports_streaming(self) -> bool:
        return self._primary.supports_streaming()

    def supports_function_calling(self) -> bool:
        return self._primary.supports_function_calling()


# ============================================================================
# Convenience Functions
# ============================================================================

def get_llm_client(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    use_fallback: bool = True
) -> LLMClient:
    """
    Get an LLM client based on environment or parameters.

    This is the main entry point for getting an LLM client.

    Args:
        provider: Provider name ("anthropic", "openai", "ollama").
                  Defaults to PRIMARY_LLM_PROVIDER env var, then "openai".
        model: Model name. Defaults to provider's default model.
        api_key: API key for the provider. Defaults to env var.
        base_url: Base URL (for Ollama). Defaults to OLLAMA_URL env var.
        use_fallback: If True, create fallback client for rate limits.

    Returns:
        LLMClient instance (possibly with fallback)

    Example:
        client = get_llm_client(provider="anthropic")
        response = await client.complete([
            LLMMessage(role="user", content="Hello!")
        ])
    """
    # Determine provider
    provider_str = provider or os.getenv("PRIMARY_LLM_PROVIDER", "openai")
    provider_enum = LLMProvider(provider_str.lower())

    # Build configuration
    config = LLMConfig(
        provider=provider_enum,
        model=model,
        api_key=api_key,
        base_url=base_url
    )

    # Set API keys from env if not provided
    if config.provider == LLMProvider.ANTHROPIC and not config.api_key:
        config.api_key = os.getenv("ANTHROPIC_API_KEY")
    elif config.provider == LLMProvider.OPENAI and not config.api_key:
        config.api_key = os.getenv("OPENAI_API_KEY")

    if use_fallback:
        return LLMClientFactory.create_with_fallback(config)
    else:
        return LLMClientFactory.create(config)


def get_llm_client_for_tenant(
    tenant_config: dict,
    use_fallback: bool = True
) -> LLMClient:
    """
    Get an LLM client configured for a specific tenant.

    This allows per-tenant LLM configuration (e.g., different providers
    or models for different tenants).

    Args:
        tenant_config: Tenant configuration dict containing:
            - llm_provider: Primary provider
            - llm_model: Model name
            - llm_api_key: Optional API key override
            - llm_fallback_provider: Optional fallback provider
            - llm_fallback_model: Optional fallback model
        use_fallback: If True, create fallback client for rate limits.

    Returns:
        LLMClient instance configured for the tenant

    Example:
        tenant = await tenant_service.get_by_id(tenant_id)
        client = get_llm_client_for_tenant(tenant.configuration)
        response = await client.complete(messages)
    """
    provider_str = tenant_config.get("llm_provider", os.getenv("PRIMARY_LLM_PROVIDER", "openai"))
    model = tenant_config.get("llm_model")
    api_key = tenant_config.get("llm_api_key")
    fallback_provider = tenant_config.get("llm_fallback_provider")
    fallback_model = tenant_config.get("llm_fallback_model")

    primary_config = LLMConfig(
        provider=LLMProvider(provider_str.lower()),
        model=model,
        api_key=api_key
    )

    fallback_configs = []
    if fallback_provider and use_fallback:
        fallback_configs.append(LLMConfig(
            provider=LLMProvider(fallback_provider.lower()),
            model=fallback_model
        ))

    if use_fallback:
        return LLMClientFactory.create_with_fallback(primary_config, fallback_configs or None)
    else:
        return LLMClientFactory.create(primary_config)