from pydantic_settings import BaseSettings
from pydantic import field_validator
from typing import Optional, List
import os

class Settings(BaseSettings):
    PROJECT_NAME: str = "VATE"
    DEBUG: bool = False
    
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://vate:vate_password_change_me@postgres/vate"
    
    @field_validator("DATABASE_URL")
    def validate_db_url(cls, v: str) -> str:
        if not v.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must be a postgresql+asyncpg:// URL")
        return v
    
    # Redis
    REDIS_URL: str = "redis://redis:6379"
    
    @field_validator("REDIS_URL")
    def validate_redis_url(cls, v: str) -> str:
        if not v.startswith("redis://"):
            raise ValueError("REDIS_URL must be a redis:// URL")
        return v
    
    # AI/LLM
    OLLAMA_URL: str = "http://ollama:11434"
    OLLAMA_MODEL: str = "deepseek-r1:8b"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    
    # Anthropic
    ANTHROPIC_API_KEY: Optional[str] = None
    ANTHROPIC_MODEL: str = "claude-3-sonnet-20240229"
    
    EMBEDDING_PROVIDER: str = "ollama"  # ollama | openai | gemini
    OPENAI_API_KEY: Optional[str] = None
    GEMINI_API_KEY: Optional[str] = None
    
    # Auth
    SECRET_KEY: str = "your-secret-key-here"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    
    # Billing (Stripe)
    STRIPE_SECRET_KEY: Optional[str] = None
    STRIPE_WEBHOOK_SECRET: Optional[str] = None
    STRIPE_PRICE_ID: Optional[str] = "price_H5ggYwtDq5"
    
    # File Storage
    UPLOAD_DIR: str = "/app/uploads"
    
    # Logging
    CORS_ORIGINS: List[str] = ["http://localhost:3000"]
    SUBSYSTEM_LOGGING: bool = True
    
    # Observability
    OTLP_ENDPOINT: str = "http://localhost:4317"
    SERVICE_NAME: str = "vate-api"
    
    # Encryption at Rest (Phase 1.4)
    ENCRYPTION_SECRET: str = "your-production-secret-key-here"  # Override in .env
    ENCRYPTION_SALT: str = "vate-production-salt-v1"

    model_config = {
        "env_file": ".env",
        "extra": "ignore"
    }

settings = Settings()
