# backend/main.py
# Purpose: FastAPI application factory — registers routers, creates DB tables,
#          and provides GET /health.

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.db.database import Base, engine
from backend.routes.auth import router as auth_router
from backend.routes.discovery import router as discovery_router
from backend.routes.history import router as history_router
from backend.routes.upload import router as upload_router

load_dotenv()

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

# ── Ensure storage directories exist ─────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
(BASE_DIR / "storage" / "uploads").mkdir(parents=True, exist_ok=True)
(BASE_DIR / "storage" / "candidates").mkdir(parents=True, exist_ok=True)

# ── Create all DB tables ──────────────────────────────────────────────────────
Base.metadata.create_all(bind=engine)
logger.info("Database tables initialised.")

# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="AntiGravity — Sports Content Discovery API",
    description=(
        "MVP backend for the AntiGravity sports content discovery and "
        "protection system.  Handles upload intake, Reddit-based candidate "
        "scraping, and structured JSON results."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Allow Streamlit (default 8501) and any localhost origin during development
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "http://127.0.0.1:8501",
        "http://localhost:3000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(upload_router)
app.include_router(discovery_router)
app.include_router(history_router)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health", tags=["system"])
def health_check():
    """
    Return a simple liveness indicator.

    Used by the Streamlit dashboard to confirm the backend is reachable.
    Returns 200 with status='ok' when the API is running.
    """
    return {"status": "ok", "service": "AntiGravity API", "version": "1.0.0"}


logger.info("AntiGravity API ready.  Docs: http://localhost:8000/docs")
