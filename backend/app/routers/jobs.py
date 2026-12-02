from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import settings
from ..db import get_db
from ..deps import audit, current_session, require_csrf
from ..ml.matcher import AUTO_THRESHOLD
from ..models import AuditLog, Job, Match, UserSession
from ..services import pipeline, sqlgen
from ..services.csvio import UploadError, parse_csv
from ..services.demo import create_sample_job

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _job_or_404(db: Session, job_id: str, user_id: str) -> Job:
    if not re.fullmatch(r"[0-9a-f]{32}", job_id or ""):
        raise HTTPException(404, "Job not found")
    job = db.get(Job, job_id)
    if not job or job.user_id != user_id:  # never reveal other users' jobs
        raise HTTPException(404, "Job not found")
    return job


def _summary(job: Job) -> dict:
    ms = job.matches
    pending = sum(1 for m in ms if m.decision == "pending")
    return {
        "id": job.id, "name": job.name, "status": job.status,
        "source_table": job.source_table, "target_table": job.target_table,
        "created_at": job.created_at.isoformat(), "expires_at": job.expires_at.isoformat(),
        "model_version": job.model_version,
        "counts": {
            "columns": len(ms),
            "auto": sum(1 for m in ms if m.status == "auto"),
            "review": sum(1 for m in ms if m.status == "review"),
            "unmatched": sum(1 for m in ms if m.status == "unmatched"),
            "accepted": sum(1 for m in ms if m.decision == "accepted"),
            "rejected": sum(1 for m in ms if m.decision == "rejected"),
            "pending": pending,
        },
        "validated": bool(job.validation and job.validation.get("passed")),
    }


def _match_out(m: Match) -> dict:
    return {
        "id": m.id, "source": m.source_col, "source_type": m.source_type, "target": m.target_col,
        "score": m.score, "status": m.status, "decision": m.decision, "signals": m.signals,
        "alternatives": m.alternatives, "transform": m.transform,
        "decided_at": m.decided_at.isoformat() if m.decided_at else None,
    }


def _detail(job: Job) -> dict:
    return {
        **_summary(job),
        "matches": [_match_out(m) for m in job.matches],
        "source_columns": [{"name": p["name"], "type": p["inferred_type"], "null_rate": p["null_rate"],
                            "unique_ratio": p["unique_ratio"]} for p in job.profiles["source"]],
        "target_columns": [{"name": p["name"], "type": p["inferred_type"], "null_rate": p["null_rate"],
                            "unique_ratio": p["unique_ratio"]} for p in job.profiles["target"]],
        "rows": {"source": job.profiles.get("source_rows"), "target": job.profiles.get("target_rows"),
                 "truncated": job.profiles.get("truncated", False)},
        "validation": job.validation,
        "auto_threshold": AUTO_THRESHOLD,
    }


@router.get("")
def list_jobs(sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    jobs = db.scalars(select(Job).where(Job.user_id == sess.user_id).order_by(Job.created_at.desc())).all()
    return [_summary(j) for j in jobs]


async def _read_limited(f: UploadFile) -> bytes:
    limit = int(settings.max_upload_mb * 1024 * 1024)
    data = await f.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{f.filename}: file is larger than {settings.max_upload_mb:g} MB.")
    return data


@router.post("")
async def create_job(request: Request, name: str = Form("", max_length=120), source: UploadFile = File(...),
                     target: UploadFile = File(...), sess: UserSession = Depends(require_csrf), db: Session = Depends(get_db)):
    ratelimit.check(request, "upload")
    try:
        src = parse_csv(await _read_limited(source), source.filename or "source.csv")
        tgt = parse_csv(await _read_limited(target), target.filename or "target.csv")
    except UploadError as e:
        audit(db, request, sess.user_id, "job.upload_rejected", detail={"reason": str(e)[:200]}, ok=False)
        db.commit()
        raise HTTPException(422, str(e)) from None
    job = pipeline.create_job(db, sess.user, name.strip() or f"{src.table_name} → {tgt.table_name}",
                              source.filename or "source.csv", src, target.filename or "target.csv", tgt)
    audit(db, request, sess.user_id, "job.created", job.id,
          {"source": src.table_name, "target": tgt.table_name, "rows": [src.n_rows, tgt.n_rows]})
    db.commit()
    return {"id": job.id}


@router.post("/demo")
def create_demo(request: Request, sess: UserSession = Depends(require_csrf), db: Session = Depends(get_db)):
    ratelimit.check(request, "upload")
    job = create_sample_job(db, sess.user)
    audit(db, request, sess.user_id, "job.created_demo", job.id)
    db.commit()
    return {"id": job.id}


@router.get("/{job_id}")
def get_job(job_id: str, sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    return _detail(_job_or_404(db, job_id, sess.user_id))


@router.get("/{job_id}/samples/{side}/{column}")
def samples(job_id: str, side: Literal["source", "target"], column: str, sess: UserSession = Depends(current_session),
            db: Session = Depends(get_db)):
    job = _job_or_404(db, job_id, sess.user_id)
    cols = pipeline.load_columns(job, side)
    if column not in cols:
        raise HTTPException(404, "Column not found")
    vals = [v for v in cols[column] if v.strip()][:5]
    return {"column": column, "values": vals}


class Decision(BaseModel):
    decision: Literal["accepted", "rejected", "pending"] | None = None
    target: str | None = Field(default=None, max_length=128)
    remap: bool = False


@router.patch("/{job_id}/matches/{match_id}")
def decide(job_id: str, match_id: str, body: Decision, request: Request, sess: UserSession = Depends(require_csrf),
           db: Session = Depends(get_db)):
    ratelimit.check(request, "match")
    job = _job_or_404(db, job_id, sess.user_id)
    m = next((x for x in job.matches if x.id == match_id), None)
    if not m:
        raise HTTPException(404, "Match not found")
    if body.remap:
        tnames = {p["name"] for p in job.profiles["target"]}
        if body.target is not None and body.target not in tnames:
            raise HTTPException(422, "Unknown target column")
        if body.target:
            for other in job.matches:  # keep the mapping one-to-one
                if other.id != m.id and other.target_col == body.target:
                    other.target_col, other.transform, other.status, other.decision = None, None, "unmatched", "pending"
        pipeline.remap(job, m, body.target)
        m.decision = "accepted" if body.target else "rejected"
        audit(db, request, sess.user_id, "match.remapped", job.id, {"source": m.source_col, "target": body.target})
    elif body.decision:
        if body.decision == "accepted" and not m.target_col:
            raise HTTPException(422, "This column has no target. Remap it first or reject it.")
        m.decision = body.decision
        audit(db, request, sess.user_id, f"match.{body.decision}", job.id, {"source": m.source_col, "target": m.target_col})
    m.decided_at = datetime.now(timezone.utc)
    job.validation, job.status = None, "matched"  # any change invalidates the last validation
    db.commit()
    return _detail(job)


class Bulk(BaseModel):
    min_score: float = Field(default=AUTO_THRESHOLD, ge=0.5, le=1.0)


@router.post("/{job_id}/accept-confident")
def accept_confident(job_id: str, body: Bulk, request: Request, sess: UserSession = Depends(require_csrf),
                     db: Session = Depends(get_db)):
    job = _job_or_404(db, job_id, sess.user_id)
    n = 0
    for m in job.matches:
        if m.decision == "pending" and m.target_col and m.score >= body.min_score and not (m.transform or {}).get("review"):
            m.decision, m.decided_at = "accepted", datetime.now(timezone.utc)
            n += 1
    if n:
        job.validation, job.status = None, "matched"
    audit(db, request, sess.user_id, "match.bulk_accepted", job.id, {"count": n, "min_score": body.min_score})
    db.commit()
    return _detail(job)


@router.post("/{job_id}/reject-unmatched")
def reject_unmatched(job_id: str, request: Request, sess: UserSession = Depends(require_csrf), db: Session = Depends(get_db)):
    job = _job_or_404(db, job_id, sess.user_id)
    n = 0
    for m in job.matches:
        if m.decision == "pending" and not m.target_col:
            m.decision, m.decided_at = "rejected", datetime.now(timezone.utc)
            n += 1
    audit(db, request, sess.user_id, "match.bulk_rejected_unmatched", job.id, {"count": n})
    db.commit()
    return _detail(job)


@router.post("/{job_id}/validate")
def validate(job_id: str, request: Request, sess: UserSession = Depends(require_csrf), db: Session = Depends(get_db)):
    ratelimit.check(request, "match")
    job = _job_or_404(db, job_id, sess.user_id)
    if not any(m.decision == "accepted" for m in job.matches):
        raise HTTPException(422, "Accept at least one match before validating.")
    result = sqlgen.validate(job, pipeline.load_columns(job, "source"))
    job.validation = result
    job.status = "validated" if result["passed"] else "matched"
    audit(db, request, sess.user_id, "job.validated", job.id, {"passed": result["passed"]}, ok=result["passed"])
    db.commit()
    return _detail(job)


@router.get("/{job_id}/preview-sql")
def preview_sql(job_id: str, sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    job = _job_or_404(db, job_id, sess.user_id)
    return {"sql": sqlgen.migration_sql(job, job.model_version)}


@router.get("/{job_id}/export/{fmt}")
def export(job_id: str, fmt: Literal["sql", "dbt", "json"], request: Request, sess: UserSession = Depends(current_session),
           db: Session = Depends(get_db)):
    ratelimit.check(request, "export")
    job = _job_or_404(db, job_id, sess.user_id)
    pending = [m.source_col for m in job.matches if m.decision == "pending"]
    if pending:
        audit(db, request, sess.user_id, "export.blocked", job.id, {"pending": len(pending)}, ok=False)
        db.commit()
        raise HTTPException(409, f"Export blocked: {len(pending)} column(s) still need a decision.")
    if not (job.validation and job.validation.get("passed")):
        raise HTTPException(409, "Export blocked: run validation and make sure it passes first.")
    base = re.sub(r"[^a-z0-9_]+", "_", job.target_table.lower())
    if fmt == "sql":
        body, mime, fname = sqlgen.migration_sql(job, job.model_version).encode(), "application/sql", f"{base}_migration.sql"
    elif fmt == "json":
        body, mime, fname = sqlgen.mapping_json(job, job.model_version).encode(), "application/json", f"{base}_mapping.json"
    else:
        body, mime, fname = sqlgen.dbt_zip(job, job.model_version), "application/zip", f"{base}_dbt.zip"
    audit(db, request, sess.user_id, f"export.{fmt}", job.id)
    db.commit()
    return Response(body, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{fname}"',
                                                    "Cache-Control": "no-store"})


@router.delete("/{job_id}")
def delete_job(job_id: str, request: Request, sess: UserSession = Depends(require_csrf), db: Session = Depends(get_db)):
    job = _job_or_404(db, job_id, sess.user_id)
    db.delete(job)
    audit(db, request, sess.user_id, "job.deleted", job_id)
    db.commit()
    return {"ok": True}


audit_router = APIRouter(prefix="/api/audit", tags=["audit"])


@audit_router.get("")
def my_audit(sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.user_id == sess.user_id).order_by(AuditLog.id.desc()).limit(300)).all()
    return [{"id": r.id, "at": r.created_at.isoformat(), "action": r.action, "target": r.target, "detail": r.detail,
             "ip": r.ip, "ok": r.ok} for r in rows]
