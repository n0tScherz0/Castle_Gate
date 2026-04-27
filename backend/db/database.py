# backend/db/database.py
# Purpose: SQLAlchemy engine, session factory, and FastAPI dependency injection.

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()

# ── Resolve DB path ───────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parents[2]  # project root
DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'antigravity.db'}")

# SQLite needs check_same_thread=False for multi-threaded FastAPI/threading use
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


def get_db():
    """
    FastAPI dependency that yields a SQLAlchemy session and
    ensures it is closed after every request.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
