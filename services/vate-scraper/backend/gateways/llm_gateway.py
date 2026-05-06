from abc import ABC, abstractmethod
from typing import Dict, Optional, Union, Any

class LLMProvider(ABC):
    """
    Abstract Base Class for LLM Providers (e.g., Ollama, Anthropic).
    Enforces a standard interface for text generation and structured output.
    """

    @abstractmethod
    async def generate(
        self, 
        prompt: str, 
        system_prompt: Optional[str] = None,
        schema: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> Union[str, Dict[str, Any]]:
        """
        Generate text or structured data from the LLM.
        
        Args:
            prompt: Reduced user prompt
            system_prompt: Optional system instruction
            schema: Optional JSON schema for structured output
            **kwargs: Provider-specific parameters (e.g., temperature)
            
        Returns:
            String response or Dict if schema is provided
        """
        pass

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Return the name of the provider"""
        pass
