"""Time-based one-time codes (RFC 6238) for authenticator apps. Standard library only."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time

STEP = 30


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 10**6:06d}"


def verify(secret: str, code: str, last_step: int = 0, now: float | None = None) -> int | None:
    """Returns the matched time step (so a code cannot be used twice), or None."""
    code = "".join(c for c in code if c.isdigit())
    if len(code) != 6:
        return None
    cur = int((now if now is not None else time.time()) // STEP)
    for st in (cur - 1, cur, cur + 1):
        if st > last_step and hmac.compare_digest(_code(secret, st), code):
            return st
    return None


def uri(secret: str, account: str, issuer: str = "PayFlow") -> str:
    from urllib.parse import quote
    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}&digits=6&period={STEP}"
