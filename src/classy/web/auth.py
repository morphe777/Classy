"""Single-account login (D-05): argon2id hash and session secret stored in the base, never in env.
First password on the setup page, with a one-time code shown in the container logs (D-27)."""

from __future__ import annotations

import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from classy.db import Database

MIN_LENGTH = 12
_ph = PasswordHasher()


def set_password(db: Database, password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise ValueError(f"at least {MIN_LENGTH} characters")
    db.set_meta("admin_password", _ph.hash(password))


def has_password(db: Database) -> bool:
    return db.get_meta("admin_password") is not None


def check_password(db: Database, password: str) -> bool:
    h = db.get_meta("admin_password")
    if h is None:
        return False
    try:
        return _ph.verify(h, password)
    except (VerificationError, InvalidHashError):
        return False


def session_secret(db: Database) -> str:
    s = db.get_meta("session_secret")
    if s is None:
        s = secrets.token_urlsafe(48)
        db.set_meta("session_secret", s)
    return s


CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: read from a log, typed by hand


def new_setup_code() -> str:
    """12 characters (60 bits), shown as XXXX-XXXX-XXXX."""
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    return "-".join(raw[i : i + 4] for i in range(0, 12, 4))


def same_code(typed: str, code: str) -> bool:
    """Case, spaces and dashes do not count."""

    def norm(v: str) -> str:
        return "".join(ch for ch in v.upper() if ch.isalnum())

    return hmac.compare_digest(norm(typed).encode(), norm(code).encode())
