"""The built-in sample migration (a legacy CRM export -> a modern platform table)."""

from pathlib import Path

from sqlalchemy.orm import Session

from ..models import Job, User
from . import pipeline
from .csvio import parse_csv

DEMO_DIR = Path(__file__).resolve().parent.parent / "demo"
SOURCE, TARGET = "legacy_crm_customers.csv", "platform_customers.csv"


def create_sample_job(db: Session, user: User) -> Job:
    src = parse_csv((DEMO_DIR / SOURCE).read_bytes(), SOURCE)
    tgt = parse_csv((DEMO_DIR / TARGET).read_bytes(), TARGET)
    return pipeline.create_job(db, user, "Demo · legacy CRM → platform", SOURCE, src, TARGET, tgt)
