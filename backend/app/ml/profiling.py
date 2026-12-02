"""Column profiling: turns a column of raw text values into a numeric fingerprint.

Every value is treated as text first (that is how CSV exports arrive), then we
measure what the values *look like*: types, formats, lengths, null rate,
uniqueness and the most common values.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, field

from .vocab import concepts, expand_tokens, known_ratio, split_name

NULLS = {"", "null", "none", "na", "n/a", "nan", "-", "nil", "(null)"}

PATTERNS: dict[str, re.Pattern] = {
    "email": re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$"),
    "url": re.compile(r"^(https?://|www\.)\S+$", re.I),
    "uuid": re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I),
    "date_iso": re.compile(r"^\d{4}-\d{2}-\d{2}$"),
    "datetime_iso": re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$"),
    "date_compact": re.compile(r"^(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$"),
    "date_slash": re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"),
    "date_dot": re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}$"),
    "date_text": re.compile(r"^\d{1,2} [A-Za-z]{3} \d{4}$"),
    "phone": re.compile(r"^\+?[\d\s().-]{7,20}$"),
    "boolean": re.compile(r"^(true|false|yes|no|y|n|t|f|0|1)$", re.I),
    "integer": re.compile(r"^[+-]?\d+$"),
    "decimal": re.compile(r"^[+-]?\d+\.\d+$"),
    "money": re.compile(r"^[$€£₹]?\s?[+-]?\d{1,3}(,\d{3})*(\.\d+)?$|^[+-]?\d+(\.\d{2})\s?(USD|EUR|GBP|INR)?$"),
    "postal": re.compile(r"^(\d{5}(-\d{4})?|\d{6}|[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}|\d{3}-\d{4})$", re.I),
    "code": re.compile(r"^[A-Z]{1,5}[-_]?\d{2,10}$"),
    "alpha": re.compile(r"^[A-Za-z][A-Za-z .'-]*$"),
}
PATTERN_KEYS = list(PATTERNS)
DATE_KEYS = ("date_iso", "datetime_iso", "date_compact", "date_slash", "date_dot", "date_text")


@dataclass
class ColumnProfile:
    name: str
    tokens: list[str]
    concepts: list[str]
    known_ratio: float
    n: int
    null_rate: float
    unique_ratio: float
    distinct: int
    mean_len: float
    std_len: float
    patterns: dict[str, float]
    numeric_ratio: float
    num_min: float | None
    num_max: float | None
    num_mean: float | None
    char_mix: list[float]  # letters, digits, spaces, punctuation
    upper_ratio: float
    lower_ratio: float
    padded_ratio: float
    top_values: list[str]
    digit_values: list[str]
    inferred_type: str = "text"
    categories: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "ColumnProfile":
        return ColumnProfile(**d)


def _to_float(v: str) -> float | None:
    s = v.strip().replace(",", "")
    s = re.sub(r"^[$€£₹]\s?", "", s)
    s = re.sub(r"\s?(USD|EUR|GBP|INR)$", "", s)
    try:
        f = float(s)
        if math.isfinite(f):
            return f
    except ValueError:
        return None
    return None


def _is_phone(s: str) -> bool:
    digits = re.sub(r"\D", "", s)
    if not 9 <= len(digits) <= 15:
        return False
    if PATTERNS["integer"].match(s):
        return s.startswith(("0", "+")) and len(s) >= 10
    if PATTERNS["date_iso"].match(s) or PATTERNS["datetime_iso"].match(s):
        return False
    return bool(PATTERNS["phone"].match(s))


def infer_type(p: dict[str, float], numeric_ratio: float, distinct: int, lead_zero: bool = False) -> str:
    if lead_zero and p["integer"] > 0.9:
        return "text"  # codes like 01234 (postal codes, account numbers) must keep their zeros
    if p["boolean"] > 0.9 and distinct <= 2:
        return "boolean"
    if p["datetime_iso"] > 0.8:
        return "timestamp"
    if max(p[k] for k in DATE_KEYS) > 0.8:
        return "date"
    if p["integer"] > 0.9:
        return "integer"
    if numeric_ratio > 0.9:
        return "decimal"
    return "text"


def profile_column(name: str, values: list[str], max_rows: int = 2000) -> ColumnProfile:
    raw = [("" if v is None else str(v)) for v in values[:max_rows]]
    n = len(raw)
    present = [v for v in raw if v.strip().lower() not in NULLS]
    m = len(present)
    null_rate = 1 - m / n if n else 1.0
    stripped = [v.strip() for v in present]

    counts = Counter(s.lower() for s in stripped)
    distinct = len(counts)
    unique_ratio = distinct / m if m else 0.0

    lens = [len(s) for s in stripped] or [0]
    mean_len = sum(lens) / len(lens)
    std_len = math.sqrt(sum((x - mean_len) ** 2 for x in lens) / len(lens))

    sample = stripped[:500]
    ns = len(sample) or 1
    patterns = {k: sum(1 for s in sample if rx.match(s)) / ns for k, rx in PATTERNS.items()}
    # a phone must contain enough digits; a plain integer id is not a phone
    patterns["phone"] = sum(1 for s in sample if _is_phone(s)) / ns
    # compact dates are also integers; don't double count them as plain numbers
    if patterns["date_compact"] > 0.8:
        patterns["integer"] = 0.0

    nums = [f for f in (_to_float(s) for s in sample) if f is not None]
    numeric_ratio = len(nums) / ns if sample else 0.0
    if nums and numeric_ratio > 0.5:
        num_min, num_max, num_mean = min(nums), max(nums), sum(nums) / len(nums)
    else:
        num_min = num_max = num_mean = None

    text = "".join(sample)
    tl = len(text) or 1
    char_mix = [
        sum(c.isalpha() for c in text) / tl,
        sum(c.isdigit() for c in text) / tl,
        sum(c.isspace() for c in text) / tl,
        sum((not c.isalnum()) and (not c.isspace()) for c in text) / tl,
    ]
    alpha_vals = [s for s in sample if any(c.isalpha() for c in s)] or [""]
    upper_ratio = sum(1 for s in alpha_vals if s and s == s.upper()) / len(alpha_vals)
    lower_ratio = sum(1 for s in alpha_vals if s and s == s.lower()) / len(alpha_vals)
    padded_ratio = sum(1 for v in present[:500] if v != v.strip()) / (min(m, 500) or 1)

    top_values = [v for v, _ in counts.most_common(200)]
    digit_values = sorted({(re.sub(r"\D", "", s).lstrip("0") or "0")[-9:] for s in sample[:300] if sum(c.isdigit() for c in s) >= 4})

    raw_tokens = split_name(name)
    tokens = expand_tokens(raw_tokens)
    return ColumnProfile(
        name=str(name),
        tokens=tokens,
        concepts=sorted(concepts(tokens)),
        known_ratio=known_ratio(tokens),
        n=n,
        null_rate=null_rate,
        unique_ratio=unique_ratio,
        distinct=distinct,
        mean_len=mean_len,
        std_len=std_len,
        patterns=patterns,
        numeric_ratio=numeric_ratio,
        num_min=num_min,
        num_max=num_max,
        num_mean=num_mean,
        char_mix=char_mix,
        upper_ratio=upper_ratio,
        lower_ratio=lower_ratio,
        padded_ratio=padded_ratio,
        top_values=top_values,
        digit_values=digit_values,
        inferred_type=infer_type(patterns, numeric_ratio, distinct,
                                 lead_zero=any(len(x) > 1 and x[0] == "0" and x.isdigit() for x in sample)),
        categories=sorted(set(stripped)) if distinct <= 12 else [],
    )


def profile_table(columns: dict[str, list[str]]) -> list[ColumnProfile]:
    return [profile_column(name, vals) for name, vals in columns.items()]
