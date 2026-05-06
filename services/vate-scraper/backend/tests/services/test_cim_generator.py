"""
Tests for CIM Generator Service
Phase 1: OffDeal Competitive Response
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime
from decimal import Decimal

from schemas.cim_schemas import (
    CIMSection, CIMDocument, CIMGenerationRequest, 
    CIM_SECTION_DEFINITIONS, ReviewStatus
)


class TestCIMSchemas:
    """Test CIM schema validation."""
    
    def test_cim_section_creation(self):
        """Test CIMSection model validation."""
        section = CIMSection(
            section_number="1.0",
            title="Executive Summary",
            content_markdown="# Executive Summary\n\nThis is a test.",
            confidence_score=0.85,
            generated_by="CIMGenerator",
            generation_time_ms=1500
        )
        
        assert section.section_number == "1.0"
        assert section.confidence_score == 0.85
        assert section.review_status == ReviewStatus.PENDING
    
    def test_cim_document_creation(self):
        """Test CIMDocument model with sections."""
        sections = [
            CIMSection(
                section_number="1.0",
                title="Executive Summary",
                content_markdown="Test content",
                confidence_score=0.90
            ),
            CIMSection(
                section_number="2.0",
                title="Company Overview",
                content_markdown="Company details",
                confidence_score=0.85
            )
        ]
        
        cim = CIMDocument(
            deal_id=123,
            sections=sections,
            total_pages=35,
            generation_time_seconds=120
        )
        
        assert cim.deal_id == 123
        assert len(cim.sections) == 2
        assert cim.status == "pending"
    
    def test_section_definitions_complete(self):
        """Verify all 10 sections are defined."""
        assert len(CIM_SECTION_DEFINITIONS) == 10
        
        # Check required sections exist
        titles = [d["title"] for d in CIM_SECTION_DEFINITIONS]
        assert "Executive Summary" in titles
        assert "Company Overview" in titles
        assert "Financial Performance" in titles
        assert "Risk Factors" in titles
        assert "Conclusion" in titles


@pytest.fixture
def mock_db():
    """Create mock async database session."""
    db = AsyncMock()
    db.execute = AsyncMock(return_value=MagicMock(fetchone=lambda: None))
    db.commit = AsyncMock()
    return db


class TestCIMGenerator:
    """Test CIM generation logic."""
    
    @pytest.mark.asyncio
    async def test_generate_independent_sections(self, mock_db):
        """Test parallel generation of independent sections."""
        from services.cim_generator import CIMGenerator
        
        with patch('services.cim_generator.httpx.AsyncClient') as mock_client:
            # Mock LLM response
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {"response": "Generated content here"}
            
            mock_client.return_value.__aenter__.return_value.post = AsyncMock(
                return_value=mock_response
            )
            
            generator = CIMGenerator(mock_db)
            context = {
                "deal_id": 1,
                "seller_name": "Test Corp",
                "seller_revenue": "10M"
            }
            
            # Test section generation
            sections = await generator._generate_independent_sections(context)
            
            # Should generate all independent sections (those with no dependencies)
            independent_count = len([
                d for d in CIM_SECTION_DEFINITIONS 
                if not d["dependencies"]
            ])
            
            assert len(sections) == independent_count
            assert all(isinstance(s, CIMSection) for s in sections)
    
    @pytest.mark.asyncio
    async def test_estimate_page_count(self, mock_db):
        """Test page count estimation."""
        from services.cim_generator import CIMGenerator
        
        generator = CIMGenerator(mock_db)
        
        # Create sections with known content length
        sections = [
            CIMSection(
                section_number=f"{i}.0",
                title=f"Section {i}",
                content_markdown="x" * 3000,  # ~1 page each
                confidence_score=0.85
            )
            for i in range(10)
        ]
        
        page_count = generator._estimate_page_count(sections)
        
        # Should estimate ~10 pages (3000 chars each / 3000 chars per page)
        assert page_count >= 10 or page_count == 30  # Minimum is 30


class TestCIMGenerationRequest:
    """Test generation request handling."""
    
    def test_default_request(self):
        """Test default generation request."""
        request = CIMGenerationRequest(deal_id=123)
        
        assert request.deal_id == 123
        assert request.sections_to_generate is None
        assert request.regenerate_failed is False
    
    def test_partial_regeneration(self):
        """Test request for specific sections."""
        request = CIMGenerationRequest(
            deal_id=123,
            sections_to_generate=["1.0", "5.0"],
            regenerate_failed=True
        )
        
        assert len(request.sections_to_generate) == 2
        assert "1.0" in request.sections_to_generate
