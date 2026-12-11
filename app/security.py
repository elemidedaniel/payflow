"""Passwords, sessions, roles."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock
from .db import get_db
from .errors import BusinessError
from .models import Audit, LoginSession, User

COOKIE = "payflow_session"
SESSION_DAYS = 14
STRICT = True
CAPS = {
    "owner": {"read", "write", "till", "users"},
    "manager": {"read", "write", "till"},
    "accountant": {"read"},
    "cashier": {"till"},
}
_fails: dict[str, list] = {}
_DUMMY = None


def hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()}"


def verify_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        check = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
        return hmac.compare_digest(check, digest)
    except ValueError:
        return False


COMMON = {"password", "12345678", "123456789", "1234567890", "qwerty123", "payflow123", "11111111", "00000000", "abcd1234", "letmein123"}


def check_password(pw: str, role: str = "owner", username: str = "") -> None:
    need = {"owner": 8, "manager": 8, "accountant": 8, "cashier": 4}.get(role, 8)
    if not STRICT:
        need = 4
    if len(pw) < need:
        raise BusinessError(f"The password must be at least {need} characters.")
    if len(pw) > 64:
        raise BusinessError("The password can be at most 64 characters.")
    if STRICT and (pw.lower() in COMMON or len(set(pw)) < 3 or (username and len(username) >= 3 and username.lower() in pw.lower())):
        raise BusinessError("That password is too easy to guess. Use something others cannot guess.")


def audit(db: Session, user_id: int | None, action: str, detail: str = "") -> None:
    db.add(Audit(user_id=user_id, action=action, detail=detail[:2000]))


def _hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def start_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=_hash_token(token), user_id=user.id, expires_at=clock.utcnow() + timedelta(days=SESSION_DAYS)))
    return token


def end_session(db: Session, token: str) -> None:
    s = db.scalar(select(LoginSession).where(LoginSession.token_hash == _hash_token(token)))
    if s:
        db.delete(s)


def login(db: Session, username: str, password: str) -> User:
    name = username.strip().lower()
    key = f"{db.info.get('tenant', '')}:{name}"
    now = clock.utcnow()
    recent = [t for t in _fails.get(key, []) if now - t < timedelta(minutes=15)]
    if len(recent) >= 5:
        raise BusinessError("Too many wrong attempts. Wait 15 minutes and try again.", "locked", 429)
    user = db.scalar(select(User).where(User.username == name, User.active.is_(True)))
    if not user:
        verify_pw(password, _DUMMY)          # same time whether or not the name exists
    if not user or not verify_pw(password, user.pw_hash):
        recent.append(now)
        _fails[key] = recent
        raise BusinessError("Wrong username or password.", "login", 401)
    _fails.pop(key, None)
    return user


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    if not token:
        raise BusinessError("Please sign in.", "auth", 401)
    s = db.scalar(select(LoginSession).where(LoginSession.token_hash == _hash_token(token)))
    if not s or s.expires_at < clock.utcnow():
        raise BusinessError("Your session ended. Please sign in again.", "auth", 401)
    user = db.get(User, s.user_id)
    if not user or not user.active:
        raise BusinessError("Please sign in.", "auth", 401)
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "payflow":
        raise BusinessError("Request blocked.", "csrf", 403)
    return user


def _check_paid(request, db) -> None:
    """A business whose subscription has fully lapsed can still look and download, but not record anything new."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    from . import billing
    if billing.is_locked(db):
        raise BusinessError("Your PayFlow subscription has ended, so new entries are paused. Your books are safe. Renew under Billing to continue.", "payment_required", 402)


def need(cap: str):
    def dep(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
        if cap not in CAPS.get(user.role, set()):
            raise BusinessError("You do not have permission to do that.", "forbidden", 403)
        _check_paid(request, db)
        return user
    return dep


def need_any(*caps: str):
    def dep(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
        if not any(c in CAPS.get(user.role, set()) for c in caps):
            raise BusinessError("You do not have permission to do that.", "forbidden", 403)
        _check_paid(request, db)
        return user
    return dep


_DUMMY = hash_pw("not-a-real-password")
