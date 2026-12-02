import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, type JobDetail, type MatchT } from "../api";
import Tour, { type TourStep } from "../components/Tour";
import { useToast } from "../components/ui";

type Log = { t: string; kind: "INFO" | "WARN" | "AUDIT" | "DENY" | "PASS"; msg: string };
const now = () => new Date().toLocaleTimeString([], { hour12: false });

function scoreColor(s: number) { return s >= 0.85 ? "var(--green)" : s >= 0.5 ? "var(--amber)" : "var(--red)"; }

function Score({ s }: { s: number }) {
  return <div className="score"><u><i style={{ width: `${Math.round(s * 100)}%`, background: scoreColor(s) }} /></u><span style={{ color: scoreColor(s) }}>{s.toFixed(2)}</span></div>;
}

function StatusPill({ m }: { m: MatchT }) {
  if (m.decision === "accepted") return <span className="pill g">accepted</span>;
  if (m.decision === "rejected") return <span className="pill">skipped</span>;
  if (m.status === "auto") return <span className="pill g">confident</span>;
  if (m.status === "review" || m.status === "manual") return <span className="pill a">review</span>;
  return <span className="pill r">no match</span>;
}

type Cmd = { id: string; label: string; hint?: string; group: string; run: () => void };

export default function Review() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const [job, setJob] = useState<JobDetail | null>(null);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState(0);
  const [busy, setBusy] = useState("");
  const [logs, setLogs] = useState<Log[]>([]);
  const [palette, setPalette] = useState(false);
  const [samples, setSamples] = useState<Record<string, string[]>>({});
  const [sql, setSql] = useState<string | null>(null);
  const consoleRef = useRef<HTMLDivElement>(null);
  const [params, setParams] = useSearchParams();
  const tourOn = params.get("tour") === "1";
  const jobRef = useRef<JobDetail | null>(null);
  jobRef.current = job;

  const log = useCallback((kind: Log["kind"], msg: string) => setLogs((l) => [...l.slice(-80), { t: now(), kind, msg }]), []);

  useEffect(() => {
    api.get<JobDetail>(`/api/jobs/${id}`).then((j) => {
      setJob(j);
      log("INFO", `loaded ${j.source_table} → ${j.target_table} · ${j.counts.columns} columns · model ${j.model_version}`);
      log("INFO", `${j.counts.auto} confident · ${j.counts.review} to review · ${j.counts.unmatched} without a match`);
      if (j.rows.truncated) log("WARN", "file had more than 5,000 rows; only the first 5,000 were read");
    }).catch((e) => setErr(e.message));
  }, [id, log]);
  useEffect(() => { consoleRef.current?.scrollTo(0, 1e6); }, [logs]);

  const m = job?.matches[sel];
  useEffect(() => {
    if (!job || !m) return;
    const keys: [string, string | null][] = [["source", m.source], ["target", m.target]];
    keys.forEach(([side, col]) => {
      if (!col) return;
      const k = `${side}:${col}`;
      if (samples[k]) return;
      api.get<{ values: string[] }>(`/api/jobs/${id}/samples/${side}/${encodeURIComponent(col)}`)
        .then((r) => setSamples((s) => ({ ...s, [k]: r.values }))).catch(() => {});
    });
  }, [job, m, id, samples]);

  const run = useCallback(async (label: string, fn: () => Promise<JobDetail>, after?: (j: JobDetail) => void) => {
    setBusy(label);
    try { const j = await fn(); setJob(j); after?.(j); }
    catch (e) { const msg = (e as Error).message; toast(msg, "e"); log("DENY", msg); }
    finally { setBusy(""); }
  }, [toast, log]);

  const decide = useCallback((mm: MatchT, decision: "accepted" | "rejected" | "pending") =>
    run("decide", () => api.patch<JobDetail>(`/api/jobs/${id}/matches/${mm.id}`, { decision }),
      () => log("AUDIT", `${decision} ${mm.source}${mm.target ? " → " + mm.target : ""}`)), [run, id, log]);

  const remap = useCallback((mm: MatchT, target: string | null) =>
    run("remap", () => api.patch<JobDetail>(`/api/jobs/${id}/matches/${mm.id}`, { remap: true, target }),
      (j) => { const n = j.matches.find((x) => x.id === mm.id); log("AUDIT", `remapped ${mm.source} → ${target ?? "∅"}${n ? ` · model score ${n.score.toFixed(2)}` : ""}`); }), [run, id, log]);

  const acceptConfident = useCallback(() => run("bulk", () => api.post<JobDetail>(`/api/jobs/${id}/accept-confident`, { min_score: job?.auto_threshold ?? 0.85 }),
    (j) => log("AUDIT", `accepted all confident matches · ${j.counts.accepted} accepted so far`)), [run, id, job, log]);
  const skipUnmatched = useCallback(() => run("bulk", () => api.post<JobDetail>(`/api/jobs/${id}/reject-unmatched`),
    () => log("AUDIT", "skipped columns without a target")), [run, id, log]);
  const validate = useCallback(() => run("validate", () => api.post<JobDetail>(`/api/jobs/${id}/validate`), (j) => {
    const v = j.validation!;
    log("INFO", `duckdb: loaded ${v.rows_loaded}/${v.rows_in} rows`);
    v.columns.filter((c) => !c.ok).forEach((c) => log("DENY", `${c.target}: ${c.error}`));
    v.tests.forEach((t) => log(t.passed ? "PASS" : "WARN", `${t.test}(${t.column})${t.passed ? "" : ` · ${t.failing_rows ?? "?"} failing rows`}`));
    log(v.passed ? "PASS" : "WARN", v.passed ? "validation passed · export unlocked" : "validation failed · fix the items above");
    toast(v.passed ? "Validation passed. Export unlocked." : "Validation found problems.", v.passed ? "s" : "e");
  }), [run, id, log, toast]);

  const canExport = !!job && job.counts.pending === 0 && !!job.validation?.passed;
  const exportFile = useCallback((fmt: "sql" | "dbt" | "json") => {
    if (!canExport) { toast("Decide every column and pass validation first.", "e"); log("DENY", "export blocked: unresolved columns or validation not passed"); return; }
    const a = document.createElement("a");
    a.href = `/api/jobs/${id}/export/${fmt}`; a.rel = "noopener"; document.body.appendChild(a); a.click(); a.remove();
    log("AUDIT", `exported ${fmt}`);
  }, [canExport, id, toast, log]);

  const showSql = useCallback(async () => {
    try { const r = await api.get<{ sql: string }>(`/api/jobs/${id}/preview-sql`); setSql(r.sql); } catch (e) { toast((e as Error).message, "e"); }
  }, [id, toast]);

  const del = async () => {
    if (!confirm("Delete this job and its encrypted files permanently?")) return;
    try { await api.del(`/api/jobs/${id}`); toast("Job deleted", "s"); nav("/app"); } catch (e) { toast((e as Error).message, "e"); }
  };

  const commands: Cmd[] = useMemo(() => {
    if (!job) return [];
    const c: Cmd[] = [
      { id: "acc", group: "ACTIONS", label: "Accept all confident matches", hint: `≥ ${job.auto_threshold}`, run: acceptConfident },
      { id: "skip", group: "ACTIONS", label: "Skip columns with no match", run: skipUnmatched },
      { id: "val", group: "ACTIONS", label: "Validate: run the SQL on the sample", hint: "V", run: validate },
      { id: "sql", group: "ACTIONS", label: "Preview generated SQL", run: showSql },
      { id: "ex1", group: "EXPORT", label: "Export migration .sql", run: () => exportFile("sql") },
      { id: "ex2", group: "EXPORT", label: "Export dbt project .zip", run: () => exportFile("dbt") },
      { id: "ex3", group: "EXPORT", label: "Export mapping .json", run: () => exportFile("json") },
    ];
    job.matches.forEach((x, i) => c.push({ id: "go" + x.id, group: "JUMP TO COLUMN", label: `${x.source} → ${x.target ?? "∅"}`, hint: x.score.toFixed(2), run: () => setSel(i) }));
    return c;
  }, [job, acceptConfident, skipUnmatched, validate, showSql, exportFile]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((p) => !p); return; }
      if (palette || sql !== null || !job) return;
      if ((e.target as HTMLElement).closest("input,select,textarea")) return;
      const k = e.key.toLowerCase();
      if (k === "j" || e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(job.matches.length - 1, s + 1)); }
      else if (k === "k" || e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
      else if (k === "a" && m?.target) decide(m, "accepted");
      else if (k === "r" && m) decide(m, "rejected");
      else if (k === "v") validate();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [palette, sql, job, m, decide, validate]);

  const selectSource = (name: string) => {
    const k = jobRef.current?.matches.findIndex((x) => x.source === name) ?? -1;
    if (k >= 0) setSel(k);
  };
  const tourSteps: TourStep[] = [
    { title: "Welcome to the live demo", body: "This is a real migration: a legacy CRM export with 19 columns and a new platform table. The AI model has already matched every column. This tour shows you how to read the results and finish the migration in about a minute." },
    { target: "rows", title: "Every old column, matched", body: "Each row is one column from the old system, the new column the model picked, and its confidence. Green means confident, amber needs review, red means no match. You can change any target in the dropdown." },
    { target: "detail", enter: () => selectSource("CUST_ID"), title: "Why it matched", body: "Click any row to see the evidence: name meaning, value overlap, format and statistics, plus real sample values from both tables. Here CUST_ID matches customer_id even though the values look different." },
    { target: "transform", enter: () => selectSource("CUST_ID"), title: "It writes the conversion too", body: "The model inferred the SQL that turns C0010196 into CUS-10196. It does the same for dates (19951205 → 1995-12-05), phone formats, yes/no flags and money." },
    { target: "accept", title: "Accept the confident matches", body: "Nothing is ever accepted without a person. One click accepts every confident match; the rest wait for you.", act: { label: "accept them", run: acceptConfident } },
    { target: "skip", title: "Skip what has no home", body: "FILLER_09 and SRC_SYS exist only in the old system, so the model found no match. Skip them.", act: { label: "skip them", run: skipUnmatched } },
    { target: "detail", enter: () => selectSource("CUST_TYP"), title: "One needs a human", body: "CUST_TYP stores codes 1, 2, 3 while the new system wants new / repeat / corporate. The mapping was guessed from frequencies, so it is marked CHECK THIS. Review it, then accept (or press A).",
      act: { label: "accept it", run: async () => { const mm = jobRef.current?.matches.find((x) => x.source === "CUST_TYP"); if (mm && mm.decision !== "accepted") await decide(mm, "accepted"); } } },
    { target: "validate", title: "Prove it runs", body: "Validate runs the generated SQL on the sample inside an isolated DuckDB database, then runs data-quality tests such as not-null, unique ids and allowed values.", act: { label: "run validation", run: validate } },
    { target: "results", title: "Every column, every test", body: "Each converted column with a preview of real output, and each quality test with its result. Export only unlocks when everything has passed." },
    { target: "export", title: "Take the migration with you", body: "Download the migration as SQL, as a dbt project, or as a JSON mapping. Every action you took is in the Audit log in the sidebar.", act: { label: "download .sql", run: async () => exportFile("sql") } },
    { title: "That's the whole flow", body: "Upload two CSVs → the model matches → you review → it proves the SQL runs → you export. Try New mapping in the sidebar with your own files, or press ⌘K / Ctrl K for the command palette." },
  ];
  const closeTour = () => { params.delete("tour"); setParams(params, { replace: true }); };

  if (err) return <div className="panel empty"><h3>Can't open this job</h3><p>{err}</p></div>;
  if (!job || !m) return <div className="loading"><span className="spin" />loading job…</div>;

  const c = job.counts;
  const done = c.accepted + c.rejected;
  const pendingConfident = job.matches.filter((x) => x.decision === "pending" && x.target && x.score >= job.auto_threshold && !x.transform?.review).length;
  const pendingUnmatched = job.matches.filter((x) => x.decision === "pending" && !x.target).length;
  const usedTargets = new Set(job.matches.filter((x) => x.target && x.id !== m.id).map((x) => x.target));

  return (
    <>
      <div className="headrow">
        <div>
          <div className="crumb">JOBS / {job.id.slice(0, 8)} / REVIEW</div>
          <h1 className="title">{job.source_table} <span className="muted">→</span> {job.target_table}</h1>
          <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap", alignItems: "center" }}>
            <span className="pill g">{c.auto} confident</span><span className="pill a">{c.review} review</span><span className="pill r">{c.unmatched} no match</span>
            <span className="mono muted" style={{ fontSize: 11 }}>· {job.rows.source} / {job.rows.target} sample rows · {job.model_version}</span>
          </div>
        </div>
        <div style={{ textAlign: "right" }}>
          <div className="mono muted" style={{ fontSize: 11, marginBottom: 6 }}><b style={{ color: "var(--text)", fontSize: 18 }}>{done}</b> / {c.columns} decided</div>
          <div className="progress"><i style={{ width: `${(c.accepted / c.columns) * 100}%`, background: "var(--green)", display: "block" }} /><i style={{ width: `${(c.rejected / c.columns) * 100}%`, background: "#5c626a", display: "block" }} /></div>
        </div>
      </div>

      <div className="toolbar" style={{ marginTop: 18 }}>
        <button data-tour="accept" className="btn sm" onClick={acceptConfident} disabled={!pendingConfident || !!busy}>✓ accept confident ({pendingConfident})</button>
        <button data-tour="skip" className="btn sm" onClick={skipUnmatched} disabled={!pendingUnmatched || !!busy}>skip unmatched ({pendingUnmatched})</button>
        <button className="btn sm" onClick={showSql}>{"{ }"} preview SQL</button>
        <button data-tour="validate" className={"btn sm" + (c.pending === 0 && !job.validation?.passed ? " go" : "")} onClick={validate} disabled={!!busy || c.accepted === 0}>
          {busy === "validate" ? <><span className="spin" />running in duckdb…</> : "▶ validate"}</button>
        <span style={{ flex: 1 }} />
        <span data-tour="export" style={{ display: "inline-flex", gap: 8 }}>
          <button className={"btn sm" + (canExport ? " go" : "")} onClick={() => exportFile("sql")} disabled={!canExport}>export .sql</button>
          <button className="btn sm" onClick={() => exportFile("dbt")} disabled={!canExport}>dbt .zip</button>
          <button className="btn sm" onClick={() => exportFile("json")} disabled={!canExport}>.json</button>
        </span>
        <button className="btn sm" onClick={() => setPalette(true)}>⌘K</button>
      </div>

      <div className="rv">
        <div className="panel" data-tour="rows">
          <div className="panel-h"><span>SOURCE COLUMN → TARGET COLUMN</span><span><span className="kbd">J</span> <span className="kbd">K</span> move · <span className="kbd">A</span> accept · <span className="kbd">R</span> skip</span></div>
          <div className="rows" role="listbox" aria-label="Column matches">
            {job.matches.map((x, i) => (
              <div key={x.id} role="option" aria-selected={i === sel} className={"row" + (i === sel ? " sel" : "")} onClick={() => setSel(i)}>
                <div className="src" title={x.source}>{x.source}<span className="typ">{x.source_type}</span></div>
                <span className="arr">→</span>
                <select value={x.target ?? ""} onClick={(e) => e.stopPropagation()} onChange={(e) => remap(x, e.target.value || null)} aria-label={`Target for ${x.source}`}>
                  <option value="">∅ no target (skip)</option>
                  {job.target_columns.map((t) => <option key={t.name} value={t.name}>{t.name}{t.name !== x.target && job.matches.some((o) => o.target === t.name) ? " (in use)" : ""}</option>)}
                </select>
                <Score s={x.score} />
                <StatusPill m={x} />
                <div className="dec">
                  <button title="accept (A)" className={x.decision === "accepted" ? "on y" : ""} onClick={(e) => { e.stopPropagation(); if (x.target) decide(x, x.decision === "accepted" ? "pending" : "accepted"); else toast("Pick a target first, or skip it.", "e"); }}>✓</button>
                  <button title="skip (R)" className={x.decision === "rejected" ? "on n" : ""} onClick={(e) => { e.stopPropagation(); decide(x, x.decision === "rejected" ? "pending" : "rejected"); }}>✕</button>
                </div>
              </div>
            ))}
          </div>
        </div>

        <aside className="panel detail" data-tour="detail">
          <div className="lbl" style={{ marginTop: 0 }}>SELECTED MATCH</div>
          <div className="pair">{m.source} <span className="muted">→</span> {m.target ?? <span className="red">no target</span>}</div>
          <div style={{ display: "flex", alignItems: "baseline", gap: 10, marginTop: 10 }}>
            <span className="big" style={{ color: scoreColor(m.score) }}>{m.score.toFixed(2)}</span>
            <span className="muted mono" style={{ fontSize: 11 }}>{m.status === "manual" ? "score for your choice" : "model confidence"}</span>
          </div>
          {m.signals && (
            <div className="sig">
              {([["name meaning", m.signals.name], ["value overlap", m.signals.values], ["format match", m.signals.format], ["statistics", m.signals.stats]] as const).map(([k, v]) => (
                <div key={k}><div className="r"><span>{k}</span><span>{v.toFixed(2)}</span></div><div className="t"><i style={{ width: `${Math.max(2, v * 100)}%` }} /></div></div>
              ))}
              <div className="r" style={{ fontFamily: "var(--mono)", fontSize: 11.5 }}><span className="muted">types compatible</span><span className={m.signals.type_match ? "green" : "amber"}>{m.signals.type_match ? "yes" : "no · converted"}</span></div>
            </div>
          )}
          <div className="lbl">SAMPLE VALUES</div>
          <div className="samples">
            <div><span className="muted">{m.source}</span>{(samples[`source:${m.source}`] || []).map((v, i) => <p key={i}>{v}</p>)}</div>
            <div><span className="muted">{m.target ?? "—"}</span>{m.target && (samples[`target:${m.target}`] || []).map((v, i) => <p key={i}>{v}</p>)}</div>
          </div>
          {m.transform && <div data-tour="transform">
            <div className="lbl">TRANSFORM {m.transform.review && <span className="amber">· CHECK THIS</span>}</div>
            <div className="mono soft" style={{ fontSize: 12, marginBottom: 8 }}>{m.transform.label}</div>
            <div className="code">{m.transform.sql}</div>
          </div>}
          {m.alternatives.length > 0 && <>
            <div className="lbl">OTHER CANDIDATES</div>
            {m.alternatives.filter((a) => a.target !== m.target).slice(0, 2).map((a) => (
              <button key={a.target} className="alt" onClick={() => remap(m, a.target)} title="use this target instead">
                <span>{a.target}{usedTargets.has(a.target) ? <span className="muted"> · in use</span> : null}</span><span style={{ color: scoreColor(a.score) }}>{a.score.toFixed(2)}</span></button>
            ))}
          </>}
          <div style={{ display: "flex", gap: 8, marginTop: 20 }}>
            <button className="btn" style={{ flex: 1, justifyContent: "center" }} onClick={() => decide(m, "rejected")}>skip</button>
            <button className="btn go" style={{ flex: 1, justifyContent: "center" }} onClick={() => decide(m, "accepted")} disabled={!m.target}>accept ✓</button>
          </div>
        </aside>
      </div>

      {job.validation && (
        <div className="panel" style={{ marginTop: 16 }} data-tour="results">
          <div className="panel-h"><span>VALIDATION · DUCKDB SANDBOX · {new Date(job.validation.ran_at).toLocaleTimeString()}</span>
            <span className={job.validation.passed ? "green" : "red"}>{job.validation.passed ? "● passed" : "● failed"}</span></div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, padding: 16 }}>
            <div>
              <div className="lbl" style={{ marginTop: 0 }}>COLUMN PREVIEW ({job.validation.rows_loaded}/{job.validation.rows_in} ROWS LOADED)</div>
              <div className="tests">
                {job.validation.columns.filter((x) => !x.skipped).map((x) => (
                  <div key={x.target}><span>{x.target}</span><span className={x.ok ? "soft" : "red"} style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 260 }}>{x.ok ? (x.preview || []).slice(0, 2).join(" · ") : x.error}</span></div>
                ))}
              </div>
              {job.validation.load_error && <div className="err">{job.validation.load_error}</div>}
            </div>
            <div>
              <div className="lbl" style={{ marginTop: 0 }}>DATA-QUALITY TESTS</div>
              <div className="tests">
                {job.validation.tests.length === 0 && <div className="muted">no tests generated</div>}
                {job.validation.tests.map((t, i) => (
                  <div key={i}><span>{t.test}({t.column})</span><span className={t.passed ? "green" : "red"}>{t.passed ? "pass" : `${t.failing_rows ?? "?"} failing`}</span></div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="panel console" ref={consoleRef} aria-label="Activity log">
        {logs.map((l, i) => (
          <div key={i}><span className="ts">{l.t}</span>{" "}
            <span className={l.kind === "DENY" ? "red" : l.kind === "WARN" ? "amber" : "green"}>{l.kind.padEnd(5, " ")}</span> {l.msg}</div>
        ))}
      </div>
      <div style={{ marginTop: 16, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <span className="mono muted" style={{ fontSize: 11 }}>auto-deletes on {new Date(job.expires_at).toLocaleDateString()}</span>
        <button className="btn sm warn" onClick={del}>delete job</button>
      </div>

      {tourOn && <Tour steps={tourSteps} onClose={closeTour} />}
      {palette && <Palette commands={commands} onClose={() => setPalette(false)} />}
      {sql !== null && (
        <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && setSql(null)}>
          <div className="palette" style={{ width: "min(900px, 94vw)" }}>
            <div className="in"><span>{"{ }"}</span>generated migration SQL<span className="kbd" style={{ marginLeft: "auto" }}>ESC</span></div>
            <pre className="code" style={{ maxHeight: "60vh", border: 0, borderRadius: 0 }}>{sql}</pre>
            <div className="ft"><button className="btn sm" onClick={() => { navigator.clipboard?.writeText(sql); toast("Copied", "s"); }}>copy</button><button className="btn sm" onClick={() => setSql(null)}>close</button></div>
          </div>
        </div>
      )}
      {sql !== null && <EscClose onClose={() => setSql(null)} />}
    </>
  );
}

function EscClose({ onClose }: { onClose: () => void }) {
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  return null;
}

function Palette({ commands, onClose }: { commands: Cmd[]; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const list = commands.filter((c) => c.label.toLowerCase().includes(q.toLowerCase())).slice(0, 40);
  useEffect(() => setI(0), [q]);
  const pick = (c: Cmd | undefined) => { if (!c) return; onClose(); c.run(); };
  let lastGroup = "";
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="palette" role="dialog" aria-label="Command palette">
        <div className="in"><span>›</span>
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="type a command or a column name…" aria-label="Command"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(list.length - 1, x + 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
              else if (e.key === "Enter") pick(list[i]);
              else if (e.key === "Escape") onClose();
            }} />
          <span className="kbd">ESC</span></div>
        <div className="list">
          {list.length === 0 && <div className="it muted">no results</div>}
          {list.map((c, k) => {
            const head = c.group !== lastGroup ? <div className="grp">{c.group}</div> : null;
            lastGroup = c.group;
            return <div key={c.id}>{head}<button className={"it" + (k === i ? " on" : "")} onMouseEnter={() => setI(k)} onClick={() => pick(c)}><span>{c.label}</span>{c.hint && <span className="muted" style={{ fontSize: 11 }}>{c.hint}</span>}</button></div>;
          })}
        </div>
        <div className="ft"><span><span className="kbd">↑↓</span> navigate</span><span><span className="kbd">⏎</span> run</span><span style={{ marginLeft: "auto" }}>⌘K / Ctrl K anywhere</span></div>
      </div>
    </div>
  );
}
