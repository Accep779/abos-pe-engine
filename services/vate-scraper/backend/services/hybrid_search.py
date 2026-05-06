from typing import List, Dict, Any, Optional
from sqlalchemy import text
from database import engine
from services.embeddings import get_embedding_provider, EmbeddingProvider
import logging

logger = logging.getLogger(__name__)

class HybridSearchManager:
    """
    Implements hybrid search (Vector + Keyword) for company matching.
    Inspired by OpenClaw's MemoryIndexManager.
    """
    
    def __init__(self, provider: Optional[EmbeddingProvider] = None):
        self.provider = provider or get_embedding_provider()

    async def search_companies(
        self, 
        query: str, 
        role: str = "BUYER", 
        limit: int = 10,
        vector_weight: float = 0.7,
        keyword_weight: float = 0.3
    ) -> List[Dict[str, Any]]:
        """
        Perform hybrid search across companies.
        Combines pgvector similarity with PostgreSQL full-text search.
        """
        # 1. Get vector embedding
        query_vector = await self.provider.embed_query(query)
        
        # 2. Execute Hybrid Query
        # We use Reciprocal Rank Fusion (RRF) or weighted combination.
        # Here we demonstrate a weighted combination of normalized scores.
        sql = text("""
            WITH vector_search AS (
                SELECT 
                    client_id,
                    1 - (embedding <=> :vector) as vector_score
                FROM companies
                WHERE role = :role
                ORDER BY embedding <=> :vector
                LIMIT :limit * 2
            ),
            keyword_search AS (
                SELECT 
                    client_id,
                    ts_rank_cd(to_tsvector('english', 
                        COALESCE(name, '') || ' ' || 
                        COALESCE((profile_data->>'narrative'), '') || ' ' || 
                        COALESCE((profile_data->'business_context'->>'industry'), '')
                    ), plainto_tsquery('english', :query)) as keyword_score
                FROM companies
                WHERE role = :role
                AND to_tsvector('english', 
                    COALESCE(name, '') || ' ' || 
                    COALESCE((profile_data->>'narrative'), '') || ' ' || 
                    COALESCE((profile_data->'business_context'->>'industry'), '')
                ) @@ plainto_tsquery('english', :query)
                LIMIT :limit * 2
            )
            SELECT 
                c.client_id,
                c.name,
                c.profile_data,
                c.revenue,
                c.cash_available,
                COALESCE(v.vector_score, 0) as vector_score,
                COALESCE(k.keyword_score, 0) as keyword_score,
                (COALESCE(v.vector_score, 0) * :v_weight + COALESCE(k.keyword_score, 0) * :k_weight) as combined_score
            FROM companies c
            LEFT JOIN vector_search v ON c.client_id = v.client_id
            LEFT JOIN keyword_search k ON c.client_id = k.client_id
            WHERE (v.client_id IS NOT NULL OR k.client_id IS NOT NULL)
            ORDER BY combined_score DESC
            LIMIT :limit
        """)
        
        async with engine.connect() as conn:
            result = await conn.execute(sql, {
                "vector": str(query_vector),
                "query": query,
                "role": role,
                "limit": limit,
                "v_weight": vector_weight,
                "k_weight": keyword_weight
            })
            
            matches = []
            for row in result.mappings():
                matches.append(dict(row))
                
            return matches
