"""
Configuration settings for the application.
"""
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ENV_FILE = _BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Application settings."""
    
    # API Configuration
    API_V1_PREFIX: str = "/api/v1"
    PROJECT_NAME: str = "DrAssistent API"
    DEBUG: bool = True
    ENVIRONMENT: str = "development"
    
    # Database
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/drassistent"
    
    # Security
    SECRET_KEY: str = "your-secret-key-here-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    
    # OpenRouter AI Configuration
    OPENROUTER_API_KEY: str = "sk-or-v1-placeholder-get-from-openrouter-ai"
    DIET_PLAN_MODEL: str = "anthropic/claude-3.5-sonnet"  # or "meta-llama/llama-3.1-70b-instruct"
    DIET_PLAN_TEMPERATURE: float = 0.7
    # Vision-capable model for blood report PDF/image extraction (no Tesseract on Render)
    BLOOD_REPORT_MODEL: str = "openai/gpt-4o-mini"
    RECIPE_MAX_WORKERS: int = 4
    # Food Enrichment Model - Use qwen/qwen-2.5-72b-instruct or qwen/qwen-2.5-7b-instruct
    # Note: qwen-2.5-32b-instruct does NOT exist. Available: 7B and 72B versions
    FOOD_ENRICHMENT_MODEL: str = "qwen/qwen-2.5-72b-instruct"  # Verified available on OpenRouter
    FOOD_ENRICHMENT_TEMPERATURE: float = 0.3  # Lower temperature for consistent enrichment
    
    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "logs/app.log"

    # Browser origins allowed to call the API. Comma-separated.
    FRONTEND_URL: str = ""
    BACKEND_CORS_ORIGINS: str = ""
    
    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=str(_ENV_FILE),
        str_strip_whitespace=True,
        validate_default=True,
        env_file_encoding='utf-8'
    )


settings = Settings()

_LOCAL_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:5173",
    "http://localhost:8080",
    "http://localhost:8081",
]
_INSECURE_SECRET_KEYS = {
    "",
    "your-secret-key-here-change-in-production",
}
_PLACEHOLDER_OPENROUTER_KEYS = {
    "",
    "sk-or-v1-placeholder-get-from-openrouter-ai",
}


def _normalize_origin(origin: str) -> str:
    return origin.strip().rstrip("/")


def get_cors_origins() -> List[str]:
    """Return localhost origins plus any production frontend URLs from env."""
    origins: List[str] = list(_LOCAL_CORS_ORIGINS)
    extras = [settings.FRONTEND_URL, *settings.BACKEND_CORS_ORIGINS.split(",")]
    for origin in extras:
        cleaned = _normalize_origin(origin)
        if cleaned and cleaned not in origins:
            origins.append(cleaned)
    return origins


def validate_production_settings() -> None:
    """Fail fast when production is missing required secrets."""
    if settings.ENVIRONMENT.lower() not in {"production", "prod"}:
        return

    if settings.SECRET_KEY in _INSECURE_SECRET_KEYS:
        raise RuntimeError("SECRET_KEY must be set to a strong unique value in production")

    database_url = settings.DATABASE_URL.lower()
    if "localhost" in database_url or "127.0.0.1" in database_url:
        raise RuntimeError("DATABASE_URL must point at the hosted Neon database in production")

    if not get_cors_origins() or set(get_cors_origins()) <= set(_LOCAL_CORS_ORIGINS):
        raise RuntimeError(
            "Set FRONTEND_URL or BACKEND_CORS_ORIGINS to the Vercel frontend origin in production"
        )


# CORS Origins used by FastAPI middleware
BACKEND_CORS_ORIGINS = get_cors_origins()

