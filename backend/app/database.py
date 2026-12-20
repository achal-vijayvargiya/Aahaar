"""
Database configuration and session management.
"""
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.config import settings

def _connect_args(database_url: str) -> dict:
    """Require SSL for hosted Postgres such as Neon."""
    url = database_url.lower()
    if "sslmode=" in url or "localhost" in url or "127.0.0.1" in url:
        return {}
    return {"sslmode": "require"}


# Create database engine
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=240,  # Neon/pgbouncer drop idle SSL connections; recycle before that
    pool_size=10,
    max_overflow=20,
    connect_args=_connect_args(settings.DATABASE_URL),
)

# Create session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base class for models
Base = declarative_base()


def get_db():
    """
    Dependency function to get database session.
    Yields a database session and ensures it's closed after use.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initialize database tables."""
    from app.platform.data import models  # noqa: F401

    Base.metadata.create_all(bind=engine)

