# backend/routes/auth.py
# Purpose: Authentication endpoints — signup, login, get current user.
# Endpoints: POST /auth/signup  POST /auth/login  GET /auth/me

import hashlib
import os
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.db.models import User

router = APIRouter(prefix="/auth", tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _hash_password(password: str) -> str:
    """Return SHA-256 hex digest of the given password string."""
    return hashlib.sha256(password.encode()).hexdigest()


def _generate_token() -> str:
    """Generate a 32-byte URL-safe random session token (hex string)."""
    return secrets.token_hex(32)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    FastAPI dependency that validates the Bearer token and returns the User.

    Raises HTTP 401 if the token is missing or invalid.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    token = credentials.credentials
    user = db.query(User).filter(User.token == token).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )
    return user


# ── Schemas ───────────────────────────────────────────────────────────────────

class SignupRequest(BaseModel):
    """Request body for POST /auth/signup."""
    username: str
    email: str
    password: str


class LoginRequest(BaseModel):
    """Request body for POST /auth/login."""
    username: str
    password: str


class AuthResponse(BaseModel):
    """Response returned after successful signup or login."""
    token: str
    username: str
    message: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    """
    Register a new user account.

    Hashes the password with SHA-256, generates a session token, and persists
    the new User row.  Returns 409 if the username or email already exists.
    """
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(status_code=409, detail="Username already taken.")
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="Email already registered.")

    user = User(
        username=payload.username,
        email=payload.email,
        password_hash=_hash_password(payload.password),
        token=_generate_token(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return AuthResponse(token=user.token, username=user.username, message="Account created.")


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """
    Authenticate an existing user.

    Verifies the SHA-256 password hash, rotates the session token on each
    successful login, and returns the new token.  Returns 401 on failure.
    """
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or user.password_hash != _hash_password(payload.password):
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    user.token = _generate_token()
    db.commit()
    return AuthResponse(token=user.token, username=user.username, message="Login successful.")


@router.get("/me")
def me(current_user: User = Depends(get_current_user)):
    """
    Return the profile of the authenticated user.

    Requires a valid Bearer token in the Authorization header.
    """
    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
    }
