from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import settings
from ..db import get_db
from ..deps import audit, clear_session_cookie, current_session, require_csrf, set_session_cookie
from ..models import AuditLog, User, UserSession
from ..security import EMAIL_RE, hash_password, new_token, password_problems, token_hash, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

MAX_FAILS = 5
LOCK_MINUTES = 15


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class SignupBody(Credentials):
    accept_terms: bool


class DeleteBody(BaseModel):
    password: str = Field(min_length=1, max_length=128)


def _start_session(db: Session, request: Request, response: Response, user: User, hours: int | None = None) -> dict:
    token = new_token()
    sess = UserSession(
        token_hash=token_hash(token), csrf_token=new_token(), user_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=hours or settings.session_hours),
        user_agent=(request.headers.get("user-agent") or "")[:200],
    )
    db.add(sess)
    set_session_cookie(response, token)
    return {"email": user.email, "csrf": sess.csrf_token, "expires_at": sess.expires_at.isoformat(), "demo": bool(user.is_demo)}


DEMO_HOURS = 2


@router.post("/demo")
def demo(request: Request, response: Response, db: Session = Depends(get_db)):
    """One click, no sign-up: a throw-away guest account preloaded with the sample migration.

    The guest gets an unguessable random password nobody knows, a 2-hour session, and is deleted
    (with everything it created) by the retention job after 24 hours.
    """
    ratelimit.check(request, "signup")
    from ..services.demo import create_sample_job  # local import: avoids a router -> service cycle
    user = User(email=f"guest-{new_token()[:10].lower()}@demo.schemabridge", password_hash=hash_password(new_token()),
                is_demo=True)
    db.add(user)
    db.flush()
    out = _start_session(db, request, response, user, hours=DEMO_HOURS)
    job = create_sample_job(db, user)
    audit(db, request, user.id, "demo.started", job.id)
    db.commit()
    return {**out, "job_id": job.id}


@router.post("/signup")
def signup(body: SignupBody, request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.check(request, "signup")
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    if not body.accept_terms:
        raise HTTPException(422, "Please accept the Terms of Service and Privacy Policy.")
    problems = password_problems(body.password, email)
    if problems:
        raise HTTPException(422, "Password needs: " + "; ".join(problems) + ".")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists. Try signing in.")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    out = _start_session(db, request, response, user)
    audit(db, request, user.id, "account.created")
    db.commit()
    return out


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.check(request, "login")
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    now = datetime.now(timezone.utc)
    if user and user.locked_until and user.locked_until.replace(tzinfo=user.locked_until.tzinfo or timezone.utc) > now:
        audit(db, request, user.id, "login.blocked_locked", ok=False)
        db.commit()
        raise HTTPException(423, f"Too many failed attempts. Try again in {LOCK_MINUTES} minutes.")
    if not verify_password(user.password_hash if user else None, body.password):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILS:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
            audit(db, request, user.id, "login.failed", ok=False)
            db.commit()
        raise HTTPException(401, "Email or password is incorrect.")
    user.failed_logins, user.locked_until = 0, None
    out = _start_session(db, request, response, user)
    audit(db, request, user.id, "login.success")
    db.commit()
    return out


@router.get("/session")
def session_status(request: Request, db: Session = Depends(get_db)):
    """Like /me, but answers 200 for signed-out visitors (no console noise on public pages)."""
    try:
        sess = current_session(request, db)
    except HTTPException:
        return {"authenticated": False}
    return {"authenticated": True, **me(sess)}


@router.get("/me")
def me(sess: UserSession = Depends(current_session)):
    return {"email": sess.user.email, "csrf": sess.csrf_token, "expires_at": sess.expires_at.isoformat(),
            "member_since": sess.user.created_at.isoformat(), "demo": bool(sess.user.is_demo)}


@router.post("/logout")
def logout(request: Request, response: Response, sess: UserSession = Depends(require_csrf), db: Session = Depends(get_db)):
    audit(db, request, sess.user_id, "logout")
    db.delete(db.merge(sess))
    db.commit()
    clear_session_cookie(response)
    return {"ok": True}


@router.post("/logout-all")
def logout_all(request: Request, response: Response, sess: UserSession = Depends(require_csrf), db: Session = Depends(get_db)):
    n = db.execute(delete(UserSession).where(UserSession.user_id == sess.user_id)).rowcount
    audit(db, request, sess.user_id, "logout.all_devices", detail={"sessions_ended": n})
    db.commit()
    clear_session_cookie(response)
    return {"ok": True, "sessions_ended": n}


@router.get("/sessions")
def sessions(sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    rows = db.scalars(select(UserSession).where(UserSession.user_id == sess.user_id).order_by(UserSession.created_at.desc())).all()
    return [{"id": s.id, "created_at": s.created_at.isoformat(), "user_agent": s.user_agent, "current": s.id == sess.id} for s in rows]


@router.delete("/account")
def delete_account(body: DeleteBody, request: Request, response: Response, sess: UserSession = Depends(require_csrf),
                   db: Session = Depends(get_db)):
    ratelimit.check(request, "login")
    user = db.get(User, sess.user_id)
    if not verify_password(user.password_hash, body.password):
        raise HTTPException(401, "Password is incorrect.")
    uid = user.id
    db.delete(user)  # cascades to sessions, jobs, datasets, matches
    db.execute(delete(AuditLog).where(AuditLog.user_id == uid))
    audit(db, request, None, "account.deleted", detail={"user": uid[:8] + "…"})
    db.commit()
    clear_session_cookie(response)
    return {"ok": True}
