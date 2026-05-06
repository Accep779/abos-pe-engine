#!/usr/bin/env python3
"""
RAG Service for Sales Agent

Provides retrieval-augmented generation capabilities by searching past transcripts
for relevant context to help the agent in current conversations.
"""
import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text

from models.call import CallTranscript

logger = logging.getLogger(__name__)

class RAGService:
    """Service for retrieving relevant context from past call transcripts."""

    def __init__(self, db: AsyncSession, organization_id: str):
        self.db = db
        self.organization_id = organization_id

    async def get_relevant_context(
        self, 
        query: str, 
        limit: int = 3,
        min_rank: float = 0.1
    ) -> List[Dict[str, Any]]:
        """
        Search past transcripts for relevant context using PostgreSQL full-text search.
        
        Args:
            query: The search query (usually recent user transcript)
            limit: Maximum number of segments to return
            min_rank: Minimum similarity rank (0.0 to 1.0)
            
        Returns:
            List of relevant transcript segments with metadata.
        """
        if not query or len(query.strip()) < 5:
            return []

        # use plainto_tsquery for natural language search
        # ts_rank calculates relevance
        sql = text("""
            SELECT 
                ct.id, 
                ct.call_id, 
                ct.speaker, 
                ct.text, 
                ct.timestamp,
                ts_rank(ct.search_vector, plainto_tsquery('english', :query)) as rank
            FROM call_transcripts ct
            WHERE 
                ct.organization_id = :org_id AND
                ct.search_vector @@ plainto_tsquery('english', :query) AND
                ts_rank(ct.search_vector, plainto_tsquery('english', :query)) > :min_rank
            ORDER BY rank DESC
            LIMIT :limit
        """)

        try:
            result = await self.db.execute(
                sql, 
                {"org_id": self.organization_id, "query": query, "min_rank": min_rank, "limit": limit}
            )
            rows = result.fetchall()

            context = []
            for row in rows:
                context.append({
                    "id": row.id,
                    "call_id": row.call_id,
                    "speaker": row.speaker,
                    "text": row.text,
                    "timestamp": row.timestamp.isoformat() if row.timestamp else None,
                    "rank": float(row.rank)
                })

            return context
        except Exception as e:
            logger.error(f"RAG search failed: {e}")
            return []

    def format_context_for_prompt(self, context_items: List[Dict[str, Any]]) -> str:
        """Format retrieved context items into a string for the system prompt."""
        if not context_items:
            return ""

        prompt_addition = "\n\n### Relevant Context from Past Successful Calls:\n"
        for item in context_items:
            speaker = "AI" if item["speaker"] == "agent" else "Lead"
            prompt_addition += f"- [{speaker}]: {item['text']}\n"
        
        prompt_addition += "\nUse this context to guide your responses if relevant. Do not mention that you are using past call data unless asked.\n"
        return prompt_addition
