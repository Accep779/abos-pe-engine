"""
CSV Importer Service

Handles parsing and importing company data from CSV uploads.
Generates embeddings for each company after import.
"""

import csv
import io
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from models import Company, Bank
from services.embeddings import get_embedding_provider
from decimal import Decimal
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class CSVImportResult:
    """Result of CSV import operation."""
    def __init__(self):
        self.success_count = 0
        self.error_count = 0
        self.errors: List[Dict[str, str]] = []
        self.created_company_ids: List[str] = []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success_count": self.success_count,
            "error_count": self.error_count,
            "errors": self.errors,
            "created_company_ids": self.created_company_ids
        }


class CSVImporter:
    """Import companies from CSV files."""

    # Expected CSV columns (flexible mapping)
    COLUMN_MAPPINGS = {
        'name': ['name', 'company_name', 'company', 'organization', 'org_name'],
        'industry': ['industry', 'sector', 'category', 'business_type'],
        'revenue': ['revenue', 'annual_revenue', 'revenue_usd', 'sales'],
        'description': ['description', 'about', 'business_description', 'overview'],
        'location': ['location', 'city', 'state', 'country', 'headquarters'],
        'employees': ['employees', 'headcount', 'employee_count', 'staff'],
        'website': ['website', 'url', 'company_website'],
    }

    def __init__(self, db: AsyncSession, bank_id: str, uploaded_by: Optional[str] = None):
        self.db = db
        self.bank_id = bank_id
        self.uploaded_by = uploaded_by
        self.embedding_provider = get_embedding_provider()

    async def import_from_csv(
        self,
        file_content: bytes,
        filename: str = "upload.csv"
    ) -> CSVImportResult:
        """
        Import companies from CSV file content.

        Args:
            file_content: Raw bytes of CSV file
            filename: Original filename for logging

        Returns:
            CSVImportResult with success/error counts
        """
        result = CSVImportResult()

        try:
            # Parse CSV
            text_content = file_content.decode('utf-8')
            csv_file = io.StringIO(text_content)
            reader = csv.DictReader(csv_file)

            if not reader.fieldnames:
                result.error_count += 1
                result.errors.append({"row": "header", "error": "No columns found in CSV"})
                return result

            # Map columns
            column_map = self._map_columns(reader.fieldnames)
            logger.info(f"CSV column mapping: {column_map}")

            # Process each row
            for row_num, row in enumerate(reader, start=2):  # Start at 2 (1 is header)
                try:
                    company_id = await self._process_row(row, column_map)
                    if company_id:
                        result.success_count += 1
                        result.created_company_ids.append(company_id)
                except Exception as e:
                    result.error_count += 1
                    result.errors.append({
                        "row": row_num,
                        "error": str(e),
                        "data": {k: v for k, v in row.items() if v}
                    })
                    logger.warning(f"Failed to import row {row_num}: {e}")

            logger.info(f"CSV import complete: {result.success_count} success, {result.error_count} errors")
            return result

        except UnicodeDecodeError:
            result.error_count += 1
            result.errors.append({"row": "file", "error": "File must be UTF-8 encoded CSV"})
            return result
        except Exception as e:
            result.error_count += 1
            result.errors.append({"row": "file", "error": f"Failed to parse CSV: {str(e)}"})
            logger.error(f"CSV import failed: {e}")
            return result

    def _map_columns(self, fieldnames: List[str]) -> Dict[str, Optional[str]]:
        """Map CSV columns to expected fields."""
        column_map = {}
        fieldnames_lower = [f.lower().strip().replace(' ', '_') for f in fieldnames]

        for target_field, possible_names in self.COLUMN_MAPPINGS.items():
            for i, field in enumerate(fieldnames_lower):
                if field in possible_names:
                    column_map[target_field] = fieldnames[i]  # Use original case
                    break
            else:
                column_map[target_field] = None  # Not found

        return column_map

    async def _process_row(
        self,
        row: Dict[str, str],
        column_map: Dict[str, Optional[str]]
    ) -> Optional[str]:
        """Process a single CSV row and create company."""

        # Get company name (required)
        name_col = column_map.get('name')
        company_name = row.get(name_col, '').strip() if name_col else None

        if not company_name:
            raise ValueError("Company name is required")

        # Check if company already exists
        existing = await self.db.execute(
            select(Company).where(
                Company.name == company_name,
                Company.bank_id == self.bank_id
            )
        )
        if existing.scalar_one_or_none():
            raise ValueError(f"Company '{company_name}' already exists")

        # Parse revenue
        revenue = self._parse_revenue(row.get(column_map.get('revenue'), ''))

        # Build profile data
        profile_data = {
            "industry": row.get(column_map.get('industry'), 'Unknown'),
            "description": row.get(column_map.get('description'), ''),
            "location": row.get(column_map.get('location'), ''),
            "employees": row.get(column_map.get('employees'), ''),
            "website": row.get(column_map.get('website'), ''),
            "source": "csv_upload"
        }

        # Remove empty values
        profile_data = {k: v for k, v in profile_data.items() if v}

        # Generate client_id
        import uuid
        client_id = f"comp_{uuid.uuid4().hex[:12]}"

        # Create company
        company = Company(
            client_id=client_id,
            bank_id=self.bank_id,
            name=company_name,
            role='SELLER',  # Default to seller for uploads
            revenue=Decimal(str(revenue)) if revenue else None,
            profile_data=profile_data,
            uploaded_by=self.uploaded_by,
            status='INDEXING'  # Will be updated after embedding
        )

        self.db.add(company)
        await self.db.flush()  # Get ID without committing

        # Generate embedding
        try:
            embedding_text = self._company_to_embedding_text(company_name, profile_data)
            embedding = await self.embedding_provider.embed_query(embedding_text)

            # Update company with embedding
            from pgvector.sqlalchemy import Vector
            company.embedding = embedding
            company.status = 'INDEXED'
            company.indexed_at = datetime.utcnow()

            await self.db.flush()
            logger.info(f"Created company {client_id} with embedding for '{company_name}'")

        except Exception as e:
            logger.warning(f"Failed to generate embedding for {client_id}: {e}")
            company.status = 'ERROR'
            await self.db.flush()
            # Still return the ID - company exists but no embedding

        return client_id

    def _parse_revenue(self, revenue_str: str) -> Optional[float]:
        """Parse revenue string to float."""
        if not revenue_str:
            return None

        # Remove common formatting
        cleaned = revenue_str.replace('$', '').replace(',', '').replace(' ', '')

        # Handle M/B suffixes
        multiplier = 1
        if cleaned.endswith('M') or cleaned.endswith('m'):
            multiplier = 1_000_000
            cleaned = cleaned[:-1]
        elif cleaned.endswith('B') or cleaned.endswith('b'):
            multiplier = 1_000_000_000
            cleaned = cleaned[:-1]
        elif cleaned.endswith('K') or cleaned.endswith('k'):
            multiplier = 1_000
            cleaned = cleaned[:-1]

        try:
            return float(cleaned) * multiplier
        except ValueError:
            return None

    def _company_to_embedding_text(self, name: str, profile: Dict[str, str]) -> str:
        """Convert company data to text for embedding generation."""
        parts = [
            f"Company: {name}",
            f"Industry: {profile.get('industry', '')}",
            f"Description: {profile.get('description', '')}",
            f"Location: {profile.get('location', '')}",
            f"Employees: {profile.get('employees', '')}",
        ]
        return " ".join(filter(None, parts))


async def import_companies_from_csv(
    db: AsyncSession,
    file_content: bytes,
    bank_id: str,
    uploaded_by: Optional[str] = None,
    filename: str = "upload.csv"
) -> CSVImportResult:
    """
    Convenience function to import companies from CSV.

    Args:
        db: Database session
        file_content: Raw CSV bytes
        bank_id: Bank ID to associate companies with
        uploaded_by: User ID who uploaded
        filename: Original filename

    Returns:
        CSVImportResult with import statistics
    """
    importer = CSVImporter(db, bank_id, uploaded_by)
    result = await importer.import_from_csv(file_content, filename)
    await db.commit()
    return result
