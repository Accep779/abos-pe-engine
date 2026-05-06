"""
Encryption Service - Encryption at rest for sensitive files
Production Readiness: Security Hardening

Uses Fernet symmetric encryption with key from environment variable.
"""
import os
import base64
import hashlib
from typing import Optional
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from services.subsystem_logger import get_logger
from config import settings

logger = get_logger("services.encryption")


class EncryptionService:
    """
    Provides encryption at rest for sensitive files (PDFs, exports).
    
    Key Management:
    - Key derived from ENCRYPTION_SECRET env var using PBKDF2
    - Salt is static but unique per deployment
    - In production, consider moving to AWS KMS or HashiCorp Vault
    """
    
    def __init__(self):
        self._fernet: Optional[Fernet] = None
        self._initialize()
    
    def _initialize(self):
        """Initialize encryption with environment-based key."""
        # Check both SECRET and KEY for compatibility
        secret = getattr(settings, 'ENCRYPTION_SECRET', None) or getattr(settings, 'ENCRYPTION_KEY', None)
        
        if not secret:
            logger.warning(
                "ENCRYPTION_SECRET not set. Encryption disabled. "
                "Set this env var for production deployment."
            )
            return
        
        try:
            # Derive a proper Fernet key from the secret
            salt = getattr(settings, 'ENCRYPTION_SALT', 'vate-production-salt-v1')
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt.encode(),
                iterations=100_000,
            )
            key = base64.urlsafe_b64encode(kdf.derive(str(secret).encode()))
            self._fernet = Fernet(key)
            logger.info("Encryption service initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize encryption: {e}")
    
    @property
    def is_enabled(self) -> bool:
        """Check if encryption is available."""
        return self._fernet is not None
    
    def encrypt_bytes(self, data: bytes) -> bytes:
        """Encrypt bytes using Fernet."""
        if not self._fernet:
            return data
        return self._fernet.encrypt(data)
    
    def decrypt_bytes(self, token: bytes) -> bytes:
        """Decrypt bytes using Fernet."""
        if not self._fernet:
            return token
        return self._fernet.decrypt(token)

    def encrypt_string(self, text: str) -> str:
        """Encrypt string returning base64 encoded string."""
        if not self._fernet:
            return text
        return self._fernet.encrypt(text.encode()).decode()

    def decrypt_string(self, token: str) -> str:
        """Decrypt string."""
        if not self._fernet:
            return token
        return self._fernet.decrypt(token.encode()).decode()
    
    def encrypt_file(self, input_path: str, output_path: Optional[str] = None) -> str:
        """Encrypt a file and save to disk."""
        if not self._fernet:
            return input_path
            
        if output_path is None:
            output_path = f"{input_path}.enc"
        
        with open(input_path, 'rb') as f:
            data = f.read()
        
        encrypted = self.encrypt_bytes(data)
        
        with open(output_path, 'wb') as f:
            f.write(encrypted)
        
        return output_path
    
    def decrypt_file(self, input_path: str, output_path: Optional[str] = None) -> str:
        """Decrypt a file and save to disk."""
        if not self._fernet:
            return input_path
            
        if output_path is None:
            output_path = input_path.replace('.enc', '')
        
        with open(input_path, 'rb') as f:
            encrypted = f.read()
        
        data = self.decrypt_bytes(encrypted)
        
        with open(output_path, 'wb') as f:
            f.write(data)
        
        return output_path

# Singleton instance
encryption_service = EncryptionService()

