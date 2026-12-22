"""Authentication and password hashing utilities using Argon2 and PyJWT."""

from datetime import datetime, timedelta, timezone

import jwt
from bson import ObjectId
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pymongo.database import Database

from app.core.config import (
    get_jwt_algorithm,
    get_jwt_expire_minutes,
    get_jwt_secret,
)
from app.core.database import get_database

_password_hash = PasswordHash((Argon2Hasher(),))
_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using Argon2."""
    return _password_hash.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain-text password against an Argon2 hash."""
    try:
        return _password_hash.verify(plain_password, password_hash)
    except Exception:
        return False


def create_access_token(user_id: str) -> str:
    """Create a signed HS256 JWT with subject and expiry claims."""
    if not user_id or not ObjectId.is_valid(user_id):
        raise ValueError("user_id must be a valid ObjectId string.")
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=get_jwt_expire_minutes())
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": expires_at,
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=get_jwt_algorithm())


def decode_access_token(token: str) -> str:
    """Validate signature, algorithm, expiry, and subject; return user_id."""
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[get_jwt_algorithm()],
            options={"require": ["sub", "exp"]},
        )
    except InvalidTokenError as error:
        raise credentials_error from error

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip() or not ObjectId.is_valid(subject):
        raise credentials_error
    return subject


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Database = Depends(get_database),
) -> dict:
    """Resolve and return the authenticated user document (without password_hash)."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = decode_access_token(credentials.credentials)
    user = db.users.find_one({"_id": ObjectId(user_id)}, {"password_hash": 0})
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
