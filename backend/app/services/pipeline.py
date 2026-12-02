"""The end-to-end job pipeline: encrypt → profile → match → infer transforms."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..config import settings
from ..ml.matcher import load_model, match, pair_detail
from ..ml.profiling import ColumnProfile, profile_table
from ..models import Dataset, Job, Match, User
from ..security import decrypt_blob, encrypt_blob, sha256_hex
from . import transforms
from .csvio import ParsedTable, from_csv_bytes, to_csv_bytes

PRIVATE_FIELDS = ("top_values", "digit_values")


def public_profile(p: ColumnProfile) -> dict:
    """Column statistics without raw values (raw values stay encrypted)."""
    d = p.to_dict()
    for k in PRIVATE_FIELDS:
        d.pop(k, None)
    if p.inferred_type == "text" and 1 < p.distinct <= 12 and p.unique_ratio < 0.5:
        d["accepted_values"] = p.categories  # category labels, e.g. new / repeat / corporate
    return d


def _store(db: Session, job: Job, side: str, filename: str, table: ParsedTable) -> None:
    raw = to_csv_bytes(table.columns)
    ds = Dataset(job_id=job.id, side=side, filename=filename[:255], n_rows=table.n_rows, n_cols=len(table.columns),
                 sha256=sha256_hex(raw), wrapped_key=b"", ciphertext=b"")
    db.add(ds)
    db.flush()  # assigns ds.id, used as associated data so blobs can't be swapped between rows
    ds.wrapped_key, ds.ciphertext = encrypt_blob(raw, aad=ds.id.encode())


def load_columns(job: Job, side: str) -> dict[str, list[str]]:
    ds = next(d for d in job.datasets if d.side == side)
    return from_csv_bytes(decrypt_blob(ds.wrapped_key, ds.ciphertext, aad=ds.id.encode()))


def _profiles(columns: dict[str, list[str]]) -> list[ColumnProfile]:
    return profile_table(columns)


def create_job(db: Session, user: User, name: str, src_file: str, src: ParsedTable, tgt_file: str, tgt: ParsedTable) -> Job:
    if src.table_name == tgt.table_name:
        tgt.table_name = tgt.table_name + "_target"
    sp, tp = _profiles(src.columns), _profiles(tgt.columns)
    bundle = load_model()
    job = Job(
        user_id=user.id, name=name[:120] or "Untitled mapping", source_table=src.table_name, target_table=tgt.table_name,
        profiles={"source": [public_profile(p) for p in sp], "target": [public_profile(p) for p in tp],
                  "source_rows": src.n_rows, "target_rows": tgt.n_rows,
                  "truncated": src.truncated or tgt.truncated},
        model_version=bundle["version"],
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.retention_days),
    )
    db.add(job)
    db.flush()
    _store(db, job, "source", src_file, src)
    _store(db, job, "target", tgt_file, tgt)

    t_by_name = {p.name: p for p in tp}
    for pos, (m, s) in enumerate(zip(match(sp, tp), sp)):
        tr = None
        if m["target"]:
            t = t_by_name[m["target"]]
            tr = transforms.infer(s, t, src.columns[s.name], tgt.columns[t.name])
        db.add(Match(
            job_id=job.id, position=pos, source_col=s.name, source_type=s.inferred_type, target_col=m["target"],
            score=m["score"], status=m["status"], decision="pending", signals=m["signals"],
            alternatives=m["alternatives"], transform=tr,
        ))
    db.flush()
    db.refresh(job)
    return job


def remap(job: Job, m: Match, target_col: str | None) -> None:
    """A person points a source column at a different target (or none)."""
    if target_col is None:
        m.target_col, m.transform, m.status = None, None, "manual"
        return
    src_cols, tgt_cols = load_columns(job, "source"), load_columns(job, "target")
    sp, tp = _profiles(src_cols), _profiles(tgt_cols)
    s = next(p for p in sp if p.name == m.source_col)
    t = next(p for p in tp if p.name == target_col)
    detail = pair_detail(s, t, sp, tp)
    m.target_col = target_col
    m.score, m.signals, m.status = detail["score"], detail["signals"], "manual"
    m.transform = transforms.infer(s, t, src_cols[s.name], tgt_cols[t.name])
