import os
import json
import abc
from typing import List, Dict, Any, Optional
import logging

from app.llm import LLMClient, LLMMessage, get_llm_client, get_llm_client_for_tenant

class BaseSpecialistAgent(abc.ABC):
    """
    Abstract Base Class for Specialized VATE Agents.
    Focuses on 'Brief-and-Pull' architecture where the Hub sends a Targeted Brief
    and the Spoke Specialist pulls necessary data using discovery tools.
    """

    def __init__(self, agent_name: str, system_prompt: str, llm_client: Optional[LLMClient] = None):
        self.agent_name = agent_name
        self.system_prompt = system_prompt
        self.logger = logging.getLogger(f"app.agents.{agent_name}")
        self._llm_client = llm_client

    async def execute_brief(self, brief: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes a targeted brief from the Hub.
        """
        self.logger.info(f"Executing brief: {brief.get('objective', 'No objective')}")

        # 1. Initialize Context with Brief
        context = {
            "objective": brief.get("objective"),
            "target_id": brief.get("target_id"),
            "search_keys": brief.get("search_keys", []),
            "tenant_config": brief.get("tenant_config"),  # For per-tenant LLM config
        }

        # 2. Reasoning Loop (Interactive Discovery)
        # In a real implementation, this would involve LLM tool-calling loops
        # To decide WHICH discovery tools to pull and WHAT data to process.
        result = await self._run_reasoning_loop(context)

        return result

    @abc.abstractmethod
    async def _run_reasoning_loop(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Specific agent reasoning logic.
        """
        pass

    def _get_llm_client(self, tenant_config: Optional[Dict[str, Any]] = None) -> LLMClient:
        """
        Returns the appropriate LLM client.

        Priority:
        1. Injected client (from constructor)
        2. Per-tenant configuration (if tenant_config provided)
        3. Global configuration (from environment)

        Returns:
            LLMClient instance (may have fallback configured)

        Raises:
            ValueError: If no LLM provider is configured
        """
        # 1. Use injected client if available
        if self._llm_client:
            return self._llm_client

        # 2. Use per-tenant configuration if provided
        if tenant_config:
            return get_llm_client_for_tenant(tenant_config, use_fallback=True)

        # 3. Fall back to global configuration
        return get_llm_client(use_fallback=True)

    async def _call_llm(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        tenant_config: Optional[Dict[str, Any]] = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        model: Optional[str] = None
    ) -> str:
        """
        Convenience method to call the LLM with a simple prompt.

        Args:
            prompt: User prompt
            system_prompt: Optional system prompt (defaults to agent's system_prompt)
            tenant_config: Optional tenant configuration for per-tenant LLM
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature
            model: Optional model override

        Returns:
            Generated text content

        Raises:
            LLMError: If all LLM providers fail
        """
        client = self._get_llm_client(tenant_config)

        messages = [LLMMessage(role="user", content=prompt)]
        system = system_prompt or self.system_prompt

        response = await client.complete(
            messages=messages,
            system=system,
            max_tokens=max_tokens,
            temperature=temperature,
            model=model
        )

        return response.content

    async def _call_llm_json(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        tenant_config: Optional[Dict[str, Any]] = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        model: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Convenience method to call the LLM and parse JSON response.

        Args:
            Same as _call_llm

        Returns:
            Parsed JSON dictionary

        Raises:
            LLMError: If all LLM providers fail
            JSONDecodeError: If response cannot be parsed as JSON
        """
        client = self._get_llm_client(tenant_config)

        messages = [LLMMessage(role="user", content=prompt)]
        system = system_prompt or self.system_prompt

        response = await client.complete_json(
            messages=messages,
            system=system,
            max_tokens=max_tokens,
            temperature=temperature,
            model=model
        )

        return response
