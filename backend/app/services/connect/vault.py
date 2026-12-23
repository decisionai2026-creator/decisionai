"""Keeps connection secrets encrypted in the database, with a key made from SECRET_KEY."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from ...config import settings

WEAK = {"", "change-me-in-production", "change-me-to-a-long-random-string"}


class ConnectError(Exception):
    """A problem the shop owner can read and act on."""


def _box() -> Fernet:
    if settings.secret_key in WEAK:
        raise ConnectError("Set your own SECRET_KEY on the server before connecting a store, so its key is stored safely.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"decisionai-connections:" + settings.secret_key.encode()).digest()))


def seal(text: str) -> str:
    return _box().encrypt(text.encode()).decode()


def unseal(token: str) -> str:
    try:
        return _box().decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise ConnectError("The saved key can no longer be read. Please connect again.") from e
