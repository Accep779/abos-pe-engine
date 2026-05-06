from typing import Dict, Optional, Union, Any, List
from services.subsystem_logger import get_logger
from gateways.llm_gateway import LLMProvider
from gateways.providers.ollama import OllamaProvider
from gateways.providers.anthropic import AnthropicProvider
from circuitbreaker import CircuitBreakerError

logger = get_logger("gateways.manager")

class LLMManager:
    """
    Manages LLM providers with automatic failover logic.
    Primary: Ollama (Local)
    Fallback: Anthropic (Cloud)
    """
    
    def __init__(self):
        self.primary = OllamaProvider()
        # Initialize fallback lazily or immediately. 
        # Immediate allows checking config early, but might log warning if key missing.
        self.fallback = AnthropicProvider() 
    
    async def check_health(self) -> Dict[str, str]:
        """Check status of all providers"""
        status = {}
        
        # Primary Health (Ollama)
        primary_status = "unknown"
        if self.primary:
            # Check Circuit Breaker State
            # Accessing the circuit from the decorated method
            try:
                # circuitbreaker library attaches .circuit to the wrapper, but tenacity wraps it too.
                # Assuming 'ollama_circuit' usage.
                from circuitbreaker import CircuitBreakerMonitor
                cb = CircuitBreakerMonitor.get("ollama_circuit")
                if cb and cb.open:
                    primary_status = "degraded (circuit open)"
                else:
                    primary_status = "healthy"
            except Exception:
                # Fallback if monitor access fails
                primary_status = "configured"
        else:
            primary_status = "disabled"
            
        status["primary"] = primary_status
        
        # Fallback Health (Anthropic)
        fallback_status = "unknown"
        if self.fallback and getattr(self.fallback, "client", None):
            fallback_status = "ready"
        else:
            fallback_status = "disabled"
            
        status["fallback"] = fallback_status
        
        # Overall System Health
        if primary_status == "healthy":
            status["system"] = "healthy"
        elif primary_status.startswith("degraded") and fallback_status == "ready":
             status["system"] = "degraded (running on fallback)"
        else:
             status["system"] = "unhealthy"

        return status 
        
    async def generate(
        self, 
        prompt: str, 
        system_prompt: Optional[str] = None,
        schema: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> Union[str, Dict[str, Any]]:
        """
        Attempt generation with primary provider. 
        If it fails, retry with fallback provider.
        """
        
        # Attempt Primary
        try:
            return await self.primary.generate(prompt, system_prompt, schema, **kwargs)
        except CircuitBreakerError:
            logger.warning(f"Primary provider circuit is OPEN. Switching to fallback.")
        except Exception as e:
            logger.warning(f"Primary provider ({self.primary.provider_name}) failed: {e}. Switching to fallback.")
            
        # Attempt Fallback
        try:
            logger.info(f"Invoking fallback provider ({self.fallback.provider_name})")
            return await self.fallback.generate(prompt, system_prompt, schema, **kwargs)
        except Exception as e:
            logger.error(f"Fallback provider ({self.fallback.provider_name}) also failed: {e}. Critical Failure.")
            raise RuntimeError(f"All LLM providers failed. Last error: {e}")
