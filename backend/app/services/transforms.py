"""Transformation inference: how must a source value change to fit the target column?

Each rule produces a DuckDB SQL expression over the raw source column (all
values arrive as text). The expressions are validated later by actually running
them on the sample data.
"""

from __future__ import annotations

import re
from collections import Counter

from ..ml.profiling import NULLS, ColumnProfile


def qi(name: str) -> str:
    """Quote an SQL identifier safely."""
    return '"' + str(name).replace('"', '""') + '"'


def ql(value: str) -> str:
    """Quote an SQL string literal safely."""
    return "'" + str(value).replace("'", "''") + "'"


def _clean(values: list[str]) -> list[str]:
    return [v.strip() for v in values if v is not None and v.strip().lower() not in NULLS]


def _dominant(p: ColumnProfile, keys: tuple[str, ...], min_share: float = 0.8) -> str | None:
    best = max(keys, key=lambda k: p.patterns.get(k, 0.0))
    return best if p.patterns.get(best, 0.0) >= min_share else None


def _slash_order(values: list[str]) -> str:
    firsts = [int(v.split("/")[0]) for v in values if re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", v)]
    return "%d/%m/%Y" if any(x > 12 for x in firsts) else "%m/%d/%Y"


def _template(v: str) -> str:
    return re.sub(r"\d", "9", v)


def _phone_format(src_vals: list[str], tgt_vals: list[str], v: str) -> tuple[str, str] | None:
    """Rebuild source digits in the exact shape the target uses, e.g. +1 999-999-9999."""
    if not tgt_vals or not src_vals:
        return None
    temps = Counter(_template(t) for t in tgt_vals)
    tmpl, cnt = temps.most_common(1)[0]
    if cnt / len(tgt_vals) < 0.8:
        return None
    k = tmpl.count("9")
    tdigits = [re.sub(r"\D", "", t) for t in tgt_vals if _template(t) == tmpl]
    sdigit_lens = Counter(len(re.sub(r"\D", "", s)) for s in src_vals)
    m, mc = sdigit_lens.most_common(1)[0]
    if mc / len(src_vals) < 0.8 or m > k:
        return None
    pre_len = k - m
    prefixes = Counter(d[:pre_len] for d in tdigits)
    prefix, pc = prefixes.most_common(1)[0] if pre_len else ("", len(tdigits))
    if pc / len(tdigits) < 0.8:
        return None
    digits = f"({ql(prefix)} || regexp_replace({v}, '[^0-9]', '', 'g'))" if prefix else f"regexp_replace({v}, '[^0-9]', '', 'g')"
    parts, pos, buf = [], 1, ""
    for ch in tmpl:
        if ch == "9":
            if buf:
                parts.append(ql(buf))
                buf = ""
            run_start = pos
            pos += 1
            parts.append(("D", run_start))
        else:
            buf += ch
    if buf:
        parts.append(ql(buf))
    # merge consecutive digit positions into substr() calls
    sql_parts, i = [], 0
    while i < len(parts):
        if isinstance(parts[i], tuple):
            start = parts[i][1]
            length = 1
            while i + 1 < len(parts) and isinstance(parts[i + 1], tuple):
                length += 1
                i += 1
            sql_parts.append(f"substr({digits}, {start}, {length})")
        else:
            sql_parts.append(parts[i])
        i += 1
    return " || ".join(sql_parts), f"reformat phone to {tmpl.replace('9', '#')}"


def _code_format(src_vals: list[str], tgt_vals: list[str], v: str) -> tuple[str, str] | None:
    """C0010196 -> CUS-10196 style id rewrites."""
    rx = re.compile(r"^([A-Za-z]+[-_]?)(\d+)$")
    tm = [rx.match(t) for t in tgt_vals]
    if not tgt_vals or sum(1 for x in tm if x) / len(tgt_vals) < 0.9:
        return None
    prefixes = Counter(x.group(1) for x in tm if x)
    prefix, pc = prefixes.most_common(1)[0]
    if pc / len(tgt_vals) < 0.9:
        return None
    width = Counter(len(x.group(2)) for x in tm if x).most_common(1)[0][0]
    if not all(re.search(r"\d", s) for s in src_vals[:200]):
        return None
    expr = (f"{ql(prefix)} || lpad(CAST(CAST(regexp_replace({v}, '[^0-9]', '', 'g') AS BIGINT) AS VARCHAR), {width}, '0')")
    return expr, f"rewrite id as {prefix}{'#' * width}"


def _category_map(src_vals: list[str], tgt_vals: list[str], v: str) -> tuple[str, str, dict, bool] | None:
    sc, tc = Counter(src_vals), Counter(tgt_vals)
    if not (1 <= len(sc) <= 15 and 1 <= len(tc) <= 15):
        return None
    sset, tset = set(sc), set(tc)
    if sset <= tset:
        return None  # already compatible
    lower_t = {t.lower(): t for t in tset}
    if all(s.lower() in lower_t for s in sset):
        if all(lower_t[s.lower()] == s.lower() for s in sset):
            return f"lower({v})", "lower-case to match target values", {}, False
        mapping = {s: lower_t[s.lower()] for s in sset}
    else:
        mapping = {}
        for s in sset:
            cands = [t for t in tset if t.lower().startswith(s.lower())]
            if len(cands) == 1:
                mapping[s] = cands[0]
        review = False
        if len(mapping) != len(sset):
            # fall back to aligning by frequency rank: plausible, but a person must check it
            s_rank = [s for s, _ in sc.most_common()]
            t_rank = [t for t, _ in tc.most_common()]
            mapping = {s: t_rank[i] for i, s in enumerate(s_rank) if i < len(t_rank)}
            review = True
        whens = " ".join(f"WHEN {ql(s)} THEN {ql(t)}" for s, t in sorted(mapping.items()))
        label = "map codes to labels" + (" (inferred by frequency, please verify)" if review else "")
        return f"CASE {v} {whens} END", label, mapping, review
    whens = " ".join(f"WHEN {ql(s)} THEN {ql(t)}" for s, t in sorted(mapping.items()))
    return f"CASE {v} {whens} END", "normalise category spelling", mapping, False


TRUE_SET = ("y", "yes", "true", "t", "1")
FALSE_SET = ("n", "no", "false", "f", "0")


def infer(src: ColumnProfile, tgt: ColumnProfile, src_values: list[str], tgt_values: list[str]) -> dict:
    col = qi(src.name)
    v = f"NULLIF(TRIM({col}), '')"
    sv, tv = _clean(src_values), _clean(tgt_values)
    ttype = tgt.inferred_type
    steps: list[str] = []
    if src.padded_ratio > 0:
        steps.append("trim spaces")

    def out(sql: str, label: str, review: bool = False, mapping: dict | None = None) -> dict:
        lbl = ", ".join([*steps, label]) if label else (", ".join(steps) or "copy as is")
        return {"sql": sql, "label": lbl, "review": review, "mapping": mapping or {}, "target_type": ttype}

    date_keys = ("date_iso", "datetime_iso", "date_compact", "date_slash", "date_dot", "date_text")
    sdate = _dominant(src, date_keys)
    if ttype in ("date", "timestamp") and sdate:
        cast = "DATE" if ttype == "date" else "TIMESTAMP"
        fmt = {
            "date_compact": "%Y%m%d", "date_slash": _slash_order(sv), "date_dot": "%d.%m.%Y", "date_text": "%d %b %Y",
        }.get(sdate)
        if fmt:
            return out(f"CAST(strptime({v}, {ql(fmt)}) AS {cast})", f"parse {fmt.replace('%', '')} → {cast.lower()}")
        if sdate == "datetime_iso":
            return out(f"CAST(CAST(replace(replace({v}, 'T', ' '), 'Z', '') AS TIMESTAMP) AS {cast})", f"cast → {cast.lower()}")
        return out(f"CAST({v} AS {cast})", "" if sdate == "date_iso" and cast == "DATE" else f"cast → {cast.lower()}")

    if ttype == "boolean":
        lv = f"lower({v})"
        tset = {t.lower() for t in tv}
        t_true, t_false = ("true", "false")
        sql = (f"CASE WHEN {lv} IN ({', '.join(ql(x) for x in TRUE_SET)}) THEN TRUE "
               f"WHEN {lv} IN ({', '.join(ql(x) for x in FALSE_SET)}) THEN FALSE END")
        same = {s.lower() for s in sv} <= tset
        return out(sql, "" if same else f"map yes/no values → {t_true}/{t_false}")

    if ttype == "integer":
        if src.patterns.get("integer", 0) > 0.95:
            return out(f"CAST({v} AS BIGINT)", "")
        return out(f"CAST(regexp_replace({v}, '[^0-9-]', '', 'g') AS BIGINT)", "strip non-digits → integer")

    if ttype == "decimal":
        if src.numeric_ratio > 0.95 and src.patterns.get("money", 0) < 0.5 and not any("," in s for s in sv[:200]):
            return out(f"CAST({v} AS DECIMAL(18, 2))", "cast → decimal")
        return out(f"CAST(regexp_replace({v}, '[^0-9.-]', '', 'g') AS DECIMAL(18, 2))", "strip currency symbols and commas → decimal")

    # ---- text targets ----
    if tgt.patterns.get("phone", 0) > 0.8 and src.patterns.get("phone", 0) > 0.6:
        pf = _phone_format(sv, tv, v)
        if pf:
            return out(*pf)
        return out(f"regexp_replace({v}, '[^0-9+]', '', 'g')", "keep digits only")

    if tgt.patterns.get("code", 0) > 0.8 or (tv and all(re.match(r"^[A-Za-z]+[-_]\d+$", t) for t in tv[:200])):
        cf = _code_format(sv, tv, v)
        if cf and not set(sv[:200]) <= set(tv):
            return out(*cf)

    if tgt.patterns.get("email", 0) > 0.8:
        if src.upper_ratio > 0.2 or any(c.isupper() for s in sv[:200] for c in s):
            return out(f"lower({v})", "lower-case emails")
        return out(v, "")

    cat = _category_map(sv, tv, v)
    if cat:
        sql, label, mapping, review = cat
        return out(sql, label, review, mapping)

    if src.upper_ratio > 0.8 and tgt.upper_ratio < 0.3:
        if tgt.lower_ratio > 0.8:
            return out(f"lower({v})", "lower-case")
        title = f"array_to_string(list_transform(string_split(lower({v}), ' '), lambda w: upper(w[1]) || w[2:]), ' ')"
        return out(title, "UPPER CASE → Title Case")

    return out(v, "")
