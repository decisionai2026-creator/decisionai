"""Password hashing (PBKDF2-SHA256, standard library) and signed login tokens (JWT)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import jwt

from .config import settings

ITERATIONS = 240_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
        new = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iters))
        return hmac.compare_digest(new, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def create_token(user_id: int, store_id: int, role: str, password_version: int = 0) -> str:
    """password_version goes up on every password change or reset; older tokens then stop working."""
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "store": store_id, "role": role, "pv": password_version, "iat": now,
               "exp": now + timedelta(hours=settings.token_hours)}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
