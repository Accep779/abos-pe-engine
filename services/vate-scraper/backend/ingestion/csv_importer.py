import pandas as pd
from pathlib import Path
from typing import List, Dict, Tuple
import hashlib
from datetime import datetime
from pydantic import BaseModel, ConfigDict
from sqlalchemy import create_engine
import logging
from config import settings

logger = logging.getLogger(__name__)

class NormalizedTransaction(BaseModel):
    client_id: str
    date: datetime
    amount: float
    description: str
    balance: float
    counterparty: str | None = None
    
    model_config = ConfigDict(arbitrary_types_allowed=True)

class CSVIngestionEngine:
    """
    Robust CSV parser that handles messy bank exports (Temenos, Flexcube, Generic)
    Adapted from the VATE Production-Ready Implementation Plan.
    """
    
    SUPPORTED_FORMATS = {
        'temenos': {
            'client_id': 'CUSTOMER.ID',
            'date': 'VALUE.DATE',
            'amount': 'AMOUNT.LCY',
            'description': 'NARRATIVE',
            'balance': 'WORKING.BALANCE'
        },
        'flexcube': {
            'client_id': 'ACID',
            'date': 'TRAN_DATE',
            'amount': 'TRAN_AMT',
            'description': 'TRAN_PARTICULARS',
            'balance': 'CLR_BAL_AMT'
        },
        'generic': {
            'client_id': 'client_id',
            'date': 'transaction_date',
            'amount': 'amount',
            'description': 'description',
            'balance': 'balance'
        }
    }
    
    def __init__(self, upload_dir: Path = Path(settings.UPLOAD_DIR)):
        self.upload_dir = upload_dir
        self.upload_dir.mkdir(parents=True, exist_ok=True)
    
    def detect_format(self, df: pd.DataFrame) -> str:
        """Auto-detect CBS format from column names"""
        columns = set(df.columns)
        for format_name, mapping in self.SUPPORTED_FORMATS.items():
            if all(col in columns for col in mapping.values()):
                return format_name
        
        # Fuzzy match
        for format_name, mapping in self.SUPPORTED_FORMATS.items():
            matches = sum(1 for col in mapping.values() if col.lower() in str(columns).lower())
            if matches >= 3:
                return format_name
        
        raise ValueError(f"Unknown format. Columns found: {list(columns)[:10]}")
    
    def normalize_dataframe(self, df: pd.DataFrame, format_type: str) -> pd.DataFrame:
        """Convert CBS-specific columns to standard format"""
        mapping = self.SUPPORTED_FORMATS[format_type]
        rename_map = {v: k for k, v in mapping.items()}
        df = df.rename(columns=rename_map)
        
        # Parse dates
        df['date'] = pd.to_datetime(df['date'], errors='coerce')
        
        # Clean amounts
        for col in ['amount', 'balance']:
            df[col] = df[col].astype(str).str.replace(r'[^\d.-]', '', regex=True)
            df[col] = pd.to_numeric(df[col], errors='coerce')
        
        df['description'] = df['description'].fillna('').str.strip().str[:500]
        return df
    
    def validate_and_clean(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, dict]:
        """Quality checks with detailed reporting"""
        initial_count = len(df)
        issues = []
        
        df = df.drop_duplicates(subset=['client_id', 'date', 'amount'])
        if len(df) < initial_count:
            issues.append(f"Removed {initial_count - len(df)} duplicate transactions")
        
        df['is_suspicious'] = False
        
        # Data quality flags
        neg_bal = df['balance'] < -1000000
        df.loc[neg_bal, 'is_suspicious'] = True
        if neg_bal.sum() > 0:
            issues.append(f"Flagged {neg_bal.sum()} extreme negative balances")
            
        huge_amt = df['amount'].abs() > 100000000
        df.loc[huge_amt, 'is_suspicious'] = True
        
        # Drop rows missing critical data
        df = df.dropna(subset=['date', 'amount', 'client_id'])
        
        quality_report = {
            'initial': initial_count,
            'final': len(df),
            'issues': issues
        }
        return df, quality_report

    def process_file(self, filepath: Path, bank_id: str) -> dict:
        """Main entry point for file processing"""
        try:
            df = pd.read_csv(filepath, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(filepath, encoding='latin-1')
            
        format_type = self.detect_format(df)
        df = self.normalize_dataframe(df, format_type)
        df, quality = self.validate_and_clean(df)
        
        self._bulk_insert(df, bank_id)
        
        # Archive
        archive_dir = self.upload_dir / "archive" / bank_id
        archive_dir.mkdir(parents=True, exist_ok=True)
        archive_path = archive_dir / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{filepath.name}"
        filepath.rename(archive_path)
        
        return {
            'status': 'success',
            'format': format_type,
            'quality': quality,
            'archived': str(archive_path)
        }

    def _bulk_insert(self, df: pd.DataFrame, bank_id: str):
        """Efficient bulk insert using SQLAlchemy to_sql"""
        # Note: In a real async app, we'd use a sync engine for pandas bulk insert 
        # or a specialized async copy command.
        sync_db_url = settings.DATABASE_URL.replace("+asyncpg", "")
        engine = create_engine(sync_db_url)
        
        df['bank_id'] = bank_id
        df['ingested_at'] = datetime.utcnow()
        
        df.to_sql(
            'transactions_raw',
            engine,
            if_exists='append',
            index=False,
            method='multi',
            chunksize=10000
        )
