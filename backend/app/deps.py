from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import AuditLog, User, UserSession
from .ratelimit import client_ip
from .security import same, token_hash

COOKIE = "sb_session"


def set_session_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(
        COOKIE, token, max_age=settings.session_hours * 3600, httponly=True,
        secure=settings.cookie_secure, samesite="strict", path="/",
    )


def clear_session_cookie(resp: Response) -> None:
    resp.delete_cookie(COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="strict")


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def current_session(request: Request, db: Session = Depends(get_db)) -> UserSession:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Not signed in")
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    if not sess or _aware(sess.expires_at) < datetime.now(timezone.utc):
        if sess:
            db.delete(sess)
            db.commit()
        raise HTTPException(401, "Session expired, please sign in again")
    return sess


def current_user(sess: UserSession = Depends(current_session)) -> User:
    return sess.user


def require_csrf(request: Request, sess: UserSession = Depends(current_session)) -> UserSession:
    """Synchronizer-token CSRF check for every state-changing request."""
    sent = request.headers.get("x-csrf-token", "")
    if not sent or not same(sent, sess.csrf_token):
        raise HTTPException(403, "Security check failed (CSRF). Refresh the page and try again.")
    return sess


def audit(db: Session, request: Request | None, user_id: str | None, action: str, target: str = "",
          detail: dict | None = None, ok: bool = True) -> None:
    db.add(AuditLog(user_id=user_id, action=action, target=target[:200], detail=detail or {},
                    ip=client_ip(request) if request else "", ok=ok))
