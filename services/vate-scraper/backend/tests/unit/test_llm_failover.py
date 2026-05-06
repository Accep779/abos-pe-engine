import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from services.embeddings import FailoverEmbeddingProvider, EmbeddingProvider

class MockProvider:
    def __init__(self, name, should_fail=False):
        self.name = name
        self.should_fail = should_fail
        
    async def embed_query(self, text):
        if self.should_fail:
            raise ValueError(f"{self.name} failed")
        return [0.1, 0.2, 0.3]

    async def embed_batch(self, texts):
        if self.should_fail:
            raise ValueError(f"{self.name} failed")
        return [[0.1, 0.2], [0.3, 0.4]]

@pytest.mark.asyncio
async def test_failover_success_primary():
    """Test using primary provider when it works"""
    primary = MockProvider("primary", should_fail=False)
    secondary = MockProvider("secondary", should_fail=False)
    
    provider = FailoverEmbeddingProvider(primary, [secondary])
    result = await provider.embed_query("test")
    
    assert result == [0.1, 0.2, 0.3]

@pytest.mark.asyncio
async def test_failover_trigger():
    """Test fallback to secondary when primary fails"""
    primary = MockProvider("primary", should_fail=True)
    secondary = MockProvider("secondary", should_fail=False)
    
    provider = FailoverEmbeddingProvider(primary, [secondary])
    result = await provider.embed_query("test")
    
    assert result == [0.1, 0.2, 0.3]

@pytest.mark.asyncio
async def test_failover_all_fail():
    """Test error raised when all providers fail"""
    primary = MockProvider("primary", should_fail=True)
    secondary = MockProvider("secondary", should_fail=True)
    
    provider = FailoverEmbeddingProvider(primary, [secondary])
    
    with pytest.raises(RuntimeError, match="All embedding providers failed"):
        await provider.embed_query("test")
