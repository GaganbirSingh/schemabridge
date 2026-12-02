"""Safe CSV parsing for uploads."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from ..config import settings


class UploadError(ValueError):
    pass


@dataclass
class ParsedTable:
    table_name: str
    columns: dict[str, list[str]]
    n_rows: int
    truncated: bool


def table_name_from(filename: str) -> str:
    base = re.sub(r"\.[A-Za-z0-9]+$", "", filename or "table")
    base = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_").lower() or "table"
    if not base[0].isalpha():
        base = "t_" + base
    return base[:48]


def _decode(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise UploadError("This file looks binary. Please upload a plain-text CSV file.")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UploadError("Could not read the file's text encoding. Save it as UTF-8 CSV.")


def parse_csv(data: bytes, filename: str) -> ParsedTable:
    if not filename.lower().endswith((".csv", ".txt", ".tsv")):
        raise UploadError("Only .csv files are supported.")
    if not data.strip():
        raise UploadError("The file is empty.")
    text = _decode(data)
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    try:
        header = next(reader)
    except StopIteration:
        raise UploadError("The file has no header row.") from None
    header = [h.strip().strip('"')[:128] for h in header]
    if len(header) < 1 or all(not h for h in header):
        raise UploadError("The first row must contain column names.")
    if len(header) > settings.max_columns:
        raise UploadError(f"Too many columns ({len(header)}). The limit is {settings.max_columns}.")
    names, seen = [], set()
    for i, h in enumerate(header):
        name = h or f"column_{i + 1}"
        base, k = name, 2
        while name.lower() in seen:
            name, k = f"{base}_{k}", k + 1
        seen.add(name.lower())
        names.append(name)

    cols: dict[str, list[str]] = {n: [] for n in names}
    n_rows, truncated = 0, False
    try:
        for row in reader:
            if not row or all(not c.strip() for c in row):
                continue
            if n_rows >= settings.max_rows:
                truncated = True
                break
            row = (row + [""] * len(names))[: len(names)]
            for n, v in zip(names, row):
                cols[n].append(v[:1000])
            n_rows += 1
    except csv.Error as e:
        raise UploadError(f"The CSV is malformed near row {n_rows + 2}: {e}") from None
    if n_rows == 0:
        raise UploadError("The file has a header but no data rows. Include at least a few sample rows.")
    if len(names) < 2:
        raise UploadError("The file needs at least 2 columns.")
    return ParsedTable(table_name_from(filename), cols, n_rows, truncated)


def to_csv_bytes(columns: dict[str, list[str]]) -> bytes:
    names = list(columns)
    n = len(next(iter(columns.values()), []))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(names)
    for i in range(n):
        w.writerow([columns[c][i] for c in names])
    return buf.getvalue().encode("utf-8")


def from_csv_bytes(data: bytes) -> dict[str, list[str]]:
    rows = list(csv.reader(io.StringIO(data.decode("utf-8"))))
    names = rows[0]
    return {c: [r[i] if i < len(r) else "" for r in rows[1:]] for i, c in enumerate(names)}
