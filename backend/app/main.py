from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import delete, text

from .config import settings
from .db import Base, SessionLocal, engine
from .ml.matcher import load_model, model_card
from .models import AuditLog, Job, User, UserSession
from .routers import auth, jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("schemabridge")


def cleanup() -> dict:
    """Retention: delete expired jobs (with their encrypted files) and expired sessions."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        expired = db.query(Job).filter(Job.expires_at < now).all()
        for j in expired:
            db.delete(j)
        s = db.execute(delete(UserSession).where(UserSession.expires_at < now)).rowcount
        guests = db.query(User).filter(User.is_demo.is_(True), User.created_at < now - timedelta(hours=24)).all()
        for g in guests:  # cascades to their sessions, jobs and encrypted files
            db.execute(delete(AuditLog).where(AuditLog.user_id == g.id))
            db.delete(g)
        db.commit()
    if expired or s or guests:
        log.info("retention cleanup: %d jobs, %d sessions, %d demo accounts removed", len(expired), s, len(guests))
    return {"jobs": len(expired), "sessions": s, "demo_accounts": len(guests)}


async def _cleanup_loop():
    while True:
        await asyncio.sleep(3600)
        try:
            cleanup()
        except Exception:  # keep the loop alive
            log.exception("cleanup failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    load_model()  # fail fast if the model artifact is missing
    cleanup()
    # on Vercel a daily Cron Job calls /api/cron/cleanup instead of a background loop
    task = None if settings.serverless else asyncio.create_task(_cleanup_loop())
    yield
    if task:
        task.cancel()


app = FastAPI(title="SchemaBridge", version="1.0.0", lifespan=lifespan,
              docs_url=None if settings.is_production else "/api/docs", redoc_url=None, openapi_url=None if settings.is_production else "/api/openapi.json")

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")


@app.middleware("http")
async def security(request: Request, call_next):
    # 1) cross-site request guard: state-changing requests must come from our own origin
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin") or request.headers.get("referer")
        if origin:
            o = urlparse(origin)
            host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
            allowed = {host} | {urlparse(a).netloc for a in settings.allowed_origins}
            if o.netloc not in allowed:
                return JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
    response = await call_next(request)
    # 2) hardening headers on every response
    h = response.headers
    if not request.url.path.startswith("/api/docs"):  # Swagger UI (dev only) loads its own scripts
        h["Content-Security-Policy"] = CSP
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "strict-origin-when-cross-origin"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    h["Cross-Origin-Resource-Policy"] = "same-origin"
    if settings.https:
        h["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    if request.url.path.startswith("/api/"):
        h.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(x) for x in first.get("loc", [])[1:]) or "request"
    return JSONResponse({"detail": f"Invalid {field}: {first.get('msg', 'bad value')}"}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse({"detail": "Something went wrong on our side. The error was logged."}, status_code=500)


app.include_router(auth.router)
app.include_router(jobs.router)
app.include_router(jobs.audit_router)


@app.get("/api/health")
def health():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))
    return {"status": "ok", "model": load_model()["version"], "time": datetime.now(timezone.utc).isoformat(timespec="seconds")}


@app.get("/api/cron/cleanup")
def cron_cleanup(request: Request):
    """Called once a day by Vercel Cron (Authorization: Bearer <CRON_SECRET>)."""
    expected = f"Bearer {settings.cron_secret}"
    if not settings.cron_secret or request.headers.get("authorization", "") != expected:
        raise HTTPException(401, "Unauthorized")
    return {"ok": True, "removed": cleanup()}


@app.get("/api/model")
def model():
    return model_card()


# ---------- single-page app ----------
DIST = settings.frontend_dist


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    if not DIST.exists():
        return JSONResponse({"detail": "Frontend not built. Run `npm run build` in /frontend."}, status_code=503)
    target = (DIST / path).resolve()
    if path and target.is_file() and DIST.resolve() in target.parents:
        headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {}
        return FileResponse(target, headers=headers)
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
