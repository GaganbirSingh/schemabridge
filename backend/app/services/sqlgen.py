"""SQL, dbt and JSON exports plus data-quality tests, and DuckDB validation."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime, timezone

import os
import tempfile

import duckdb

from .csvio import to_csv_bytes
from .transforms import qi, ql

SQL_TYPES = {"integer": "BIGINT", "decimal": "DECIMAL(18, 2)", "date": "DATE", "timestamp": "TIMESTAMP",
             "boolean": "BOOLEAN", "text": "VARCHAR"}
EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def plan(job) -> list[dict]:
    """One entry per target column: where its value comes from."""
    by_target = {m.target_col: m for m in job.matches if m.target_col and m.decision == "accepted"}
    out = []
    for t in job.profiles["target"]:
        m = by_target.get(t["name"])
        ttype = t["inferred_type"]
        if m and m.transform:
            out.append({"target": t["name"], "type": ttype, "source": m.source_col, "sql": m.transform["sql"],
                        "label": m.transform.get("label", ""), "match_id": m.id})
        else:
            out.append({"target": t["name"], "type": ttype, "source": None,
                        "sql": f"CAST(NULL AS {SQL_TYPES[ttype]})", "label": "no source column (left empty)", "match_id": None})
    return out


def quality_tests(job) -> list[dict]:
    tests = []
    mapped = {p["target"] for p in plan(job) if p["source"]}
    for t in job.profiles["target"]:
        name = t["name"]
        if name not in mapped:
            continue
        if t["null_rate"] == 0:
            tests.append({"column": name, "test": "not_null"})
        id_like = "id" in t.get("tokens", []) or \
            max(t["patterns"].get("uuid", 0), t["patterns"].get("code", 0)) > 0.8
        if id_like and t["unique_ratio"] == 1 and t["distinct"] >= 20:
            tests.append({"column": name, "test": "unique"})
        if t["inferred_type"] == "text" and 1 < t["distinct"] <= 12 and t["unique_ratio"] < 0.5:
            tests.append({"column": name, "test": "accepted_values", "values": t.get("accepted_values", [])})
        if t["patterns"].get("email", 0) > 0.8:
            tests.append({"column": name, "test": "matches_pattern", "pattern": EMAIL_REGEX})
    return tests


def _test_sql(table: str, t: dict) -> str:
    c, tbl = qi(t["column"]), qi(table)
    if t["test"] == "not_null":
        return f"SELECT count(*) FROM {tbl} WHERE {c} IS NULL"
    if t["test"] == "unique":
        return f"SELECT count(*) FROM (SELECT {c} FROM {tbl} WHERE {c} IS NOT NULL GROUP BY {c} HAVING count(*) > 1)"
    if t["test"] == "accepted_values":
        vals = ", ".join(ql(v) for v in t["values"]) or "NULL"
        return f"SELECT count(*) FROM {tbl} WHERE {c} IS NOT NULL AND CAST({c} AS VARCHAR) NOT IN ({vals})"
    if t["test"] == "matches_pattern":
        return f"SELECT count(*) FROM {tbl} WHERE {c} IS NOT NULL AND NOT regexp_matches(CAST({c} AS VARCHAR), {ql(t['pattern'])})"
    raise ValueError(t["test"])


def migration_sql(job, model_version: str) -> str:
    p = plan(job)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    cols_ddl = ",\n".join(f"    {qi(x['target'])} {SQL_TYPES[x['type']]}" for x in p)
    def _comment(x: dict) -> str:
        text = f"from {x['source']}: {x['label']}" if x["source"] else "no source column"
        return re.sub(r"[\r\n]+", " ", text)

    sel = "\n".join(
        f"    {x['sql']} AS {qi(x['target'])}{',' if k < len(p) - 1 else ''}  -- {_comment(x)}" for k, x in enumerate(p)
    )
    tests = quality_tests(job)
    checks = "\n".join(f"-- [{t['test']}] {t['column']}\n{_test_sql(job.target_table, t)};" for t in tests)
    safe_name = re.sub(r"[\r\n]+", " ", job.name)
    return (
        f"-- SchemaBridge migration: {safe_name}\n"
        f"-- generated {ts} | model {model_version} | dialect: DuckDB\n"
        f"-- source table: {job.source_table}  ->  target table: {job.target_table}\n\n"
        f"CREATE TABLE IF NOT EXISTS {qi(job.target_table)} (\n{cols_ddl}\n);\n\n"
        f"INSERT INTO {qi(job.target_table)} ({', '.join(qi(x['target']) for x in p)})\nSELECT\n{sel}\nFROM {qi(job.source_table)};\n\n"
        f"-- Data-quality checks: every query below should return 0\n{checks}\n"
    )


def mapping_json(job, model_version: str) -> str:
    return json.dumps({
        "job": job.name, "model_version": model_version,
        "source_table": job.source_table, "target_table": job.target_table,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "columns": [{k: x[k] for k in ("target", "type", "source", "label", "sql")} for x in plan(job)],
        "unmapped_source_columns": [m.source_col for m in job.matches if m.decision == "rejected" or not m.target_col],
        "tests": quality_tests(job),
    }, indent=2)


def dbt_zip(job, model_version: str) -> bytes:
    p = plan(job)
    model = job.target_table
    sel = ",\n".join(f"    {x['sql']} as {qi(x['target'])}" for x in p)
    model_sql = (f"-- generated by SchemaBridge ({model_version})\n"
                 f"select\n{sel}\nfrom {{{{ source('legacy', '{job.source_table}') }}}}\n")
    tests_by_col: dict[str, list] = {}
    for t in quality_tests(job):
        entry: object
        if t["test"] == "accepted_values":
            entry = {"accepted_values": {"values": t["values"]}}
        elif t["test"] == "matches_pattern":
            continue  # needs a dbt package; kept in the SQL checks instead
        else:
            entry = t["test"]
        tests_by_col.setdefault(t["column"], []).append(entry)

    def yml_list(items):
        lines = []
        for it in items:
            if isinstance(it, str):
                lines.append(f"          - {it}")
            else:
                vals = ", ".join(json.dumps(v) for v in it["accepted_values"]["values"])
                lines.append(f"          - accepted_values:\n              values: [{vals}]")
        return "\n".join(lines)

    cols_yml = "\n".join(
        f"      - name: {json.dumps(x['target'])}\n        description: {json.dumps(('from ' + x['source'] + '; ' + x['label']) if x['source'] else 'no source column')}"
        + (f"\n        tests:\n{yml_list(tests_by_col[x['target']])}" if x["target"] in tests_by_col else "")
        for x in p
    )
    schema_yml = f"version: 2\n\nmodels:\n  - name: {model}\n    columns:\n{cols_yml}\n"
    sources_yml = f"version: 2\n\nsources:\n  - name: legacy\n    tables:\n      - name: {job.source_table}\n"
    project = (f"name: schemabridge_{model}\nversion: '1.0.0'\nconfig-version: 2\nprofile: schemabridge\n"
               f"model-paths: ['models']\nmodels:\n  schemabridge_{model}:\n    +materialized: table\n")
    readme = (f"# {job.name}\n\nGenerated by SchemaBridge ({model_version}).\n\n"
              "Uses the DuckDB dialect (`dbt-duckdb`). Load the legacy table into a `legacy` schema, then run:\n\n"
              "    dbt run && dbt test\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("dbt_project.yml", project)
        z.writestr(f"models/{model}.sql", model_sql)
        z.writestr("models/schema.yml", schema_yml)
        z.writestr("models/sources.yml", sources_yml)
        z.writestr("README.md", readme)
    return buf.getvalue()


def validate(job, source_columns: dict[str, list[str]]) -> dict:
    """Run the generated SQL on the sample in an isolated in-memory DuckDB."""
    started = datetime.now(timezone.utc)
    con = duckdb.connect(":memory:", config={"home_directory": tempfile.gettempdir()})
    fd, tmp = tempfile.mkstemp(suffix=".csv")
    try:
        # load the decrypted sample from a private temp file, delete it, THEN lock the engine down
        with os.fdopen(fd, "wb") as fh:
            fh.write(to_csv_bytes(source_columns))
        names = list(source_columns)
        cols = ", ".join(f"{ql(n)}: 'VARCHAR'" for n in names)
        con.execute(f"CREATE TABLE {qi(job.source_table)} AS SELECT * FROM read_csv({ql(tmp)}, header = true, "
                    f"columns = {{{cols}}}, quote = '\"', escape = '\"', delim = ',', strict_mode = false)")
        os.remove(tmp)
        con.execute("SET enable_external_access = false")
        n_source = con.execute(f"SELECT count(*) FROM {qi(job.source_table)}").fetchone()[0]

        columns = []
        for x in plan(job):
            if not x["source"]:
                columns.append({"target": x["target"], "ok": True, "skipped": True})
                continue
            try:
                q = (f"SELECT count(*) FILTER (WHERE v IS NULL), count(*) FROM "
                     f"(SELECT CAST({x['sql']} AS VARCHAR) AS v FROM {qi(job.source_table)})")
                nulls, total = con.execute(q).fetchone()
                sample = [r[0] for r in con.execute(
                    f"SELECT CAST({x['sql']} AS VARCHAR) FROM {qi(job.source_table)} WHERE {x['sql']} IS NOT NULL LIMIT 3").fetchall()]
                columns.append({"target": x["target"], "source": x["source"], "ok": True, "null_rate": round(nulls / max(total, 1), 4), "preview": sample})
            except duckdb.Error as e:
                columns.append({"target": x["target"], "source": x["source"], "ok": False, "error": str(e).split("\n")[0][:300]})

        load_ok, load_error, n_loaded = True, None, 0
        tests = []
        if all(c["ok"] for c in columns):
            try:
                con.execute(migration_sql(job, "validation").split("-- Data-quality checks")[0])
                n_loaded = con.execute(f"SELECT count(*) FROM {qi(job.target_table)}").fetchone()[0]
            except duckdb.Error as e:
                load_ok, load_error = False, str(e).split("\n")[0][:300]
            if load_ok:
                for t in quality_tests(job):
                    try:
                        failing = con.execute(_test_sql(job.target_table, t)).fetchone()[0]
                        tests.append({**t, "failing_rows": int(failing), "passed": failing == 0})
                    except duckdb.Error as e:
                        tests.append({**t, "passed": False, "error": str(e).split("\n")[0][:300]})
        else:
            load_ok, load_error = False, "Fix the failing column transforms first."

        passed = load_ok and all(t["passed"] for t in tests)
        return {
            "passed": passed, "ran_at": started.isoformat(timespec="seconds"),
            "rows_in": int(n_source), "rows_loaded": int(n_loaded), "load_error": load_error,
            "columns": columns, "tests": tests,
        }
    finally:
        con.close()
        if os.path.exists(tmp):
            os.remove(tmp)
