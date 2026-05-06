import pytest
from services.redact import redact_text
from services.subsystem_logger import get_logger
from services.embeddings import get_embedding_provider
import asyncio

# OpenClaw-style testing: Structured, clear, and focused on security/reliability

@pytest.mark.parametrize("input_text, expected_contain", [
    ("Search for sk-1234567890abcdef12345", "Search for sk-123…2345"),
    ("My secret is ghp_abcdefghijklmnopqrst", "My secret is ghp_ab…qrst"),
    ("Auth: Bearer 1234567890abcdef1234567", "Auth: Bearer 123456…4567"),
])
def test_redaction_patterns(input_text, expected_contain):
    """Test that sensitive tokens are correctly masked"""
    result = redact_text(input_text)
    assert expected_contain in result
    assert "sk-1234567890" not in result # Should be partially masked

def test_subsystem_logger_redaction():
    """Verify that logger automatically redacts messages"""
    logger = get_logger("test.system")
    # This test manually checks if the adapter works
    msg, _ = logger.process("Token: sk-1234567890abcdef12345", {})
    assert "sk-123…" in msg

@pytest.mark.asyncio
async def test_embedding_provider_fallback():
    """Verify that embedding provider factory returns a valid instance"""
    provider = get_embedding_provider()
    assert provider is not None
    # Assuming Ollama is the default fallback
    assert hasattr(provider, 'embed_query')

@pytest.mark.asyncio
async def test_ollama_batching_concurrency():
    """Verify that Ollama provider handles concurrent requests correctly"""
    from services.embeddings import OllamaProvider
    provider = OllamaProvider()
    
    # We don't actually call Ollama in unit test unless mocked, 
    # but we can check if the semaphore is initialized.
    assert hasattr(provider, 'semaphore')
    assert provider.semaphore._value == 5
