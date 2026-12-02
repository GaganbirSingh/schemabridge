"""Passwords, session tokens and encryption at rest."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import BASE_DIR, settings

log = logging.getLogger("schemabridge.security")

# ---------- passwords (Argon2id) ----------
_ph = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)  # argon2id by default
_DUMMY_HASH = _ph.hash("timing-equaliser-not-a-real-password")

COMMON_PASSWORDS = {
    "password", "password1", "password123", "123456789", "1234567890", "qwerty123", "letmein123",
    "welcome123", "iloveyou12", "admin12345", "passw0rd123", "abc1234567", "qwertyuiop",
}
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(hashed: str | None, pw: str) -> bool:
    """Constant-ish time: always runs one Argon2 verification, even for unknown emails."""
    try:
        return _ph.verify(hashed or _DUMMY_HASH, pw) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_problems(pw: str, email: str = "") -> list[str]:
    problems = []
    if len(pw) < 10:
        problems.append("at least 10 characters")
    if len(pw) > 128:
        problems.append("at most 128 characters")
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        problems.append("at least one letter and one number")
    if pw.lower() in COMMON_PASSWORDS:
        problems.append("not a commonly used password")
    local = email.split("@")[0].lower()
    if local and len(local) >= 4 and local in pw.lower():
        problems.append("must not contain your email name")
    return problems


# ---------- session tokens ----------
def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Only the SHA-256 of a session token is stored, so a DB leak can't be replayed."""
    return hashlib.sha256(token.encode()).hexdigest()


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


# ---------- encryption at rest (AES-256-GCM, envelope) ----------
def _load_master_key() -> bytes:
    secret = settings.master_key
    if not secret:
        if settings.is_production:
            raise RuntimeError("SB_MASTER_KEY must be set in production")
        path = BASE_DIR / ".dev_master_key"
        if path.exists():
            secret = path.read_text().strip()
        else:
            secret = secrets.token_urlsafe(48)
            path.write_text(secret)
            os.chmod(path, 0o600)
            log.warning("No SB_MASTER_KEY set: generated a development key in %s", path)
    # derive a fixed-length 256-bit key from whatever secret string is configured
    return hashlib.sha256(("schemabridge-kek:" + secret).encode()).digest()


_MASTER = _load_master_key()


def encrypt_blob(plaintext: bytes, aad: bytes) -> tuple[bytes, bytes]:
    """Returns (wrapped_data_key, ciphertext). Each blob gets its own random data key."""
    dek = AESGCM.generate_key(bit_length=256)
    n1, n2 = os.urandom(12), os.urandom(12)
    wrapped = n1 + AESGCM(_MASTER).encrypt(n1, dek, b"dek|" + aad)
    ct = n2 + AESGCM(dek).encrypt(n2, plaintext, aad)
    return wrapped, ct


def decrypt_blob(wrapped: bytes, ct: bytes, aad: bytes) -> bytes:
    dek = AESGCM(_MASTER).decrypt(wrapped[:12], wrapped[12:], b"dek|" + aad)
    return AESGCM(dek).decrypt(ct[:12], ct[12:], aad)


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def master_key_file() -> Path:
    return BASE_DIR / ".dev_master_key"
