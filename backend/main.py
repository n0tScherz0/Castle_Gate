# backend/main.py
# Purpose: FastAPI application factory — registers routers, creates DB tables,
#          and provides GET /health.

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from backend.db.database import Base, engine, SessionLocal
from backend.routes.auth import router as auth_router
from backend.routes.discovery import router as discovery_router
from backend.routes.history import router as history_router
from backend.routes.upload import router as upload_router
from backend.routes.matching import router as matching_router

load_dotenv()

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)
logger.info("🔧 Environment loaded.")

# ── Ensure storage directories exist ─────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
(BASE_DIR / "storage" / "uploads").mkdir(parents=True, exist_ok=True)
(BASE_DIR / "storage" / "candidates").mkdir(parents=True, exist_ok=True)
(BASE_DIR / "static" / "frame_previews").mkdir(parents=True, exist_ok=True)
(BASE_DIR / "storage" / "embedding_cache").mkdir(parents=True, exist_ok=True)

# ── Create all DB tables ──────────────────────────────────────────────────────
Base.metadata.create_all(bind=engine)

# ── Create match_results table (additive — does not drop existing tables) ─────
with SessionLocal() as _db:
    _db.execute(text("""
        CREATE TABLE IF NOT EXISTS match_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_video_path TEXT NOT NULL,
            candidate_video_path TEXT NOT NULL,
            final_similarity_score REAL,
            visual_similarity_score REAL,
            temporal_sequence_score REAL,
            partial_overlap_score REAL,
            edit_robustness_score REAL,
            metadata_support_score REAL,
            classification_label TEXT,
            confidence_score REAL,
            recommended_action TEXT,
            explanation_summary TEXT,
            platform_decision TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """))
    _db.commit()

logger.info("✅ Database tables initialised.")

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

# ── CORS — reads FRONTEND_URL from environment for production ─────────────────
# Set FRONTEND_URL in Railway to your deployed Streamlit service URL
_frontend_url = os.getenv("FRONTEND_URL", "").strip()
_allowed_origins = [
    "http://localhost:8501",
    "http://127.0.0.1:8501",
    "http://localhost:3000",
]
if _frontend_url:
    _allowed_origins.append(_frontend_url)
    logger.info(f"🌐 CORS allowed origin added: {_frontend_url}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(upload_router)
app.include_router(discovery_router)
app.include_router(history_router)
app.include_router(matching_router)

# ── Static file serving (frame previews) ─────────────────────────────────────
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health", tags=["system"])
def health_check():
    """
    Liveness indicator used by Railway health checks and the Streamlit dashboard.
    Returns 200 with status='ok' when the API is running.
    """
    return {"status": "ok", "service": "AntiGravity API", "version": "1.0.0"}


_port = os.getenv("PORT", "8000")
logger.info(f"🚀 AntiGravity API ready — listening on 0.0.0.0:{_port} | Docs: /docs")
