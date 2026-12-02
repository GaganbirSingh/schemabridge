import { useEffect, useState, type DragEvent, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api, type JobSummary } from "../api";
import { useAuth } from "../auth";
import { Brand, useToast } from "../components/ui";

export function Shell() {
  const { me, logout } = useAuth();
  const nav = useNavigate();
  const { pathname } = useLocation();
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  useEffect(() => { api.get<JobSummary[]>("/api/jobs").then(setJobs).catch(() => {}); }, [pathname]);
  return (
    <div className="shell">
      <aside className="side-nav">
        <Brand to="/app" />
        <NavLink to="/app" end>overview</NavLink>
        <NavLink to="/app/new">new mapping <span className="kbd">N</span></NavLink>
        <NavLink to="/app/audit">audit log</NavLink>
        <NavLink to="/app/settings">settings</NavLink>
        <NavLink to="/model">model card</NavLink>
        {jobs.length > 0 && <div className="sec">RECENT</div>}
        {jobs.slice(0, 5).map((j) => (
          <NavLink key={j.id} to={`/app/jobs/${j.id}`} title={j.name}>
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{j.name}</span>
            <span className={j.validated ? "green" : j.counts.pending ? "amber" : "muted"}>●</span>
          </NavLink>
        ))}
        <div className="who">
          <div><b>●</b> encrypted session</div>
          <div>{me?.email}</div>
          <button className="lnk" style={{ padding: "8px 0", color: "var(--soft)" }} onClick={async () => { await logout(); nav("/"); }}>log out →</button>
        </div>
      </aside>
      <main className="main">
        {me?.demo && (
          <div className="demo-bar" role="status">
            <span><b>Demo account.</b> Everything works for real, but this guest account and its data are deleted automatically after 24 hours.</span>
            <span style={{ display: "flex", gap: 8 }}>
              {jobs[0] && <Link className="btn sm" to={`/app/jobs/${jobs[jobs.length - 1].id}?tour=1`}>restart guided tour</Link>}
              <button className="btn sm go" onClick={async () => { await logout(); nav("/signup"); }}>create a real account</button>
            </span>
          </div>
        )}
        <Outlet />
      </main>
    </div>
  );
}

function Bar({ c }: { c: JobSummary["counts"] }) {
  const total = Math.max(c.columns, 1);
  return (
    <div className="bar">
      <i style={{ width: `${(c.accepted / total) * 100}%`, background: "var(--green)" }} />
      <i style={{ width: `${(c.rejected / total) * 100}%`, background: "#5c626a" }} />
      <i style={{ width: `${(c.pending / total) * 100}%`, background: "var(--amber)", opacity: 0.5 }} />
    </div>
  );
}

export function Dashboard() {
  const go = useNavigate();
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.get<JobSummary[]>("/api/jobs").then(setJobs).catch((e) => setErr(e.message)); }, []);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "n" && !(e.target as HTMLElement).closest("input,textarea,select")) go("/app/new"); };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, [go]);
  return (
    <>
      <div className="headrow">
        <div><div className="crumb">CONSOLE / OVERVIEW</div><h1 className="title">Your mappings</h1></div>
        <Link to="/app/new" className="btn go">+ new mapping</Link>
      </div>
      {err && <div className="err">{err}</div>}
      {!jobs && !err && <div className="loading"><span className="spin" />loading jobs…</div>}
      {jobs && jobs.length === 0 && (
        <div className="panel empty" style={{ marginTop: 26 }}>
          <h3>No mappings yet</h3>
          <p>Upload two CSV files, or start with our sample legacy CRM to see the whole flow in under a minute.</p>
          <div style={{ display: "flex", gap: 10, justifyContent: "center", marginTop: 20 }}>
            <Link to="/app/new?demo=1" className="btn go">use sample data</Link><Link to="/app/new" className="btn">upload my files</Link>
          </div>
        </div>
      )}
      {jobs && jobs.length > 0 && (
        <div className="jobs">
          {jobs.map((j) => (
            <Link key={j.id} to={`/app/jobs/${j.id}`} className="jobcard">
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="mono muted" style={{ fontSize: 11 }}>{new Date(j.created_at).toLocaleString()}</span>
                {j.validated ? <span className="pill g">validated</span> : j.counts.pending ? <span className="pill a">{j.counts.pending} to review</span> : <span className="pill">ready to validate</span>}
              </div>
              <h4>{j.name}</h4>
              <div className="tables">{j.source_table} <span className="muted">→</span> {j.target_table}</div>
              <Bar c={j.counts} />
              <div className="legend"><span><span className="green">■</span> {j.counts.accepted} accepted</span><span>■ {j.counts.rejected} skipped</span><span><span className="amber">■</span> {j.counts.pending} pending</span></div>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

function Drop({ label, file, onFile }: { label: string; file: File | null; onFile: (f: File) => void }) {
  const [over, setOver] = useState(false);
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) onFile(f); };
  return (
    <label className={"drop" + (over ? " over" : "")} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
      <input type="file" accept=".csv,text/csv" onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); }} />
      <div className="mono muted" style={{ fontSize: 11, letterSpacing: ".1em" }}>{label}</div>
      <h5>{file ? "file ready" : "drop a .csv here"}</h5>
      <div className="muted" style={{ fontSize: 14 }}>or click to browse · max 2 MB · first row = column names</div>
      {file && <div className="f">{file.name} · {(file.size / 1024).toFixed(1)} KB</div>}
    </label>
  );
}

export function NewJob() {
  const nav = useNavigate();
  const toast = useToast();
  const [q] = useSearchParams();
  const [name, setName] = useState("");
  const [src, setSrc] = useState<File | null>(null);
  const [tgt, setTgt] = useState<File | null>(null);
  const [busy, setBusy] = useState<"" | "upload" | "demo">("");
  const [err, setErr] = useState("");
  const demo = async () => {
    setBusy("demo"); setErr("");
    try { const r = await api.post<{ id: string }>("/api/jobs/demo"); toast("Sample job created", "s"); nav(`/app/jobs/${r.id}`); }
    catch (e) { setErr((e as Error).message); setBusy(""); }
  };
  useEffect(() => { if (q.get("demo") === "1") demo(); /* eslint-disable-line */ }, []);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!src || !tgt) return;
    const big = [src, tgt].find((f) => f.size > 2 * 1024 * 1024);
    if (big) { setErr(`${big.name} is larger than 2 MB.`); return; }
    setBusy("upload"); setErr("");
    const fd = new FormData();
    fd.append("name", name); fd.append("source", src); fd.append("target", tgt);
    try { const r = await api.post<{ id: string }>("/api/jobs", fd); toast("Matching complete", "s"); nav(`/app/jobs/${r.id}`); }
    catch (x) { setErr((x as Error).message); setBusy(""); }
  };
  return (
    <>
      <div className="crumb">CONSOLE / NEW MAPPING</div>
      <h1 className="title">New mapping</h1>
      <p className="muted" style={{ maxWidth: 640, marginTop: 8 }}>Upload one table from the old system and one from the new system. Include a few dozen sample rows in each so the model can read the values, not just the names.</p>
      <form onSubmit={submit} className="panel" style={{ padding: 24, marginTop: 22, maxWidth: 980 }}>
        <label className="l" htmlFor="jn">JOB NAME (OPTIONAL)</label>
        <input id="jn" className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} placeholder="e.g. CRM customers → new platform" />
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14, marginTop: 18 }}>
          <Drop label="SOURCE · OLD SYSTEM" file={src} onFile={setSrc} />
          <Drop label="TARGET · NEW SYSTEM" file={tgt} onFile={setTgt} />
        </div>
        {err && <div className="err" role="alert">{err}</div>}
        <div style={{ display: "flex", gap: 10, marginTop: 20, alignItems: "center", flexWrap: "wrap" }}>
          <button className="btn go" disabled={!src || !tgt || !!busy}>{busy === "upload" ? <><span className="spin" />profiling & matching…</> : "run matching →"}</button>
          <span className="muted mono" style={{ fontSize: 12 }}>or</span>
          <button type="button" className="btn" onClick={demo} disabled={!!busy}>{busy === "demo" ? <><span className="spin" />creating…</> : "use sample legacy CRM"}</button>
        </div>
        <p className="hint" style={{ marginTop: 16 }}>Files are encrypted with AES-256-GCM on arrival and deleted automatically after 30 days. Only the first 5,000 rows are read; each file can be up to 2 MB.</p>
      </form>
    </>
  );
}

type AuditRow = { id: number; at: string; action: string; target: string; detail: Record<string, unknown>; ip: string; ok: boolean };
export function AuditPage() {
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  useEffect(() => { api.get<AuditRow[]>("/api/audit").then(setRows).catch(() => setRows([])); }, []);
  return (
    <>
      <div className="crumb">CONSOLE / AUDIT LOG</div>
      <h1 className="title">Audit log</h1>
      <p className="muted" style={{ marginTop: 6 }}>Every sign-in, upload, decision and export on your account. Kept until you delete your account.</p>
      <div className="panel" style={{ marginTop: 20 }}>
        <div className="panel-h"><span>EVENT</span><span>{rows ? `${rows.length} entries` : ""}</span></div>
        <div className="console" style={{ maxHeight: "none", marginTop: 0 }}>
          {!rows && <span className="spin" />}
          {rows?.map((r) => (
            <div key={r.id}><span className="ts">{new Date(r.at).toLocaleString()}</span>{" "}
              <span className={r.ok ? "green" : "red"}>{r.ok ? "OK  " : "DENY"}</span>{" "}
              <span className="w" style={{ color: "var(--text)" }}>{r.action}</span>{" "}
              <span className="muted">{Object.keys(r.detail || {}).length ? JSON.stringify(r.detail) : ""} {r.ip && `· ${r.ip}`}</span></div>
          ))}
        </div>
      </div>
    </>
  );
}

function Modal({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  return <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}><div className="modal" role="dialog" aria-modal="true">{children}</div></div>;
}

export function Settings() {
  const { me, clear } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [sessions, setSessions] = useState<{ id: string; created_at: string; user_agent: string; current: boolean }[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { api.get<typeof sessions>("/api/auth/sessions").then(setSessions).catch(() => {}); }, []);
  const logoutAll = async () => { await api.post("/api/auth/logout-all"); clear(); toast("Signed out everywhere", "s"); nav("/login"); };
  const del = async () => {
    setErr("");
    try { await api.del("/api/auth/account", { password: pw }); clear(); nav("/"); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <>
      <div className="crumb">CONSOLE / SETTINGS</div>
      <h1 className="title">Settings</h1>
      <div className="panel" style={{ marginTop: 22, padding: 22, maxWidth: 760 }}>
        <div className="lbl" style={{ marginTop: 0 }}>ACCOUNT</div>
        <div className="mono">{me?.email}</div>
        <div className="muted mono" style={{ fontSize: 12, marginTop: 4 }}>member since {me?.member_since ? new Date(me.member_since).toLocaleDateString() : "—"} · session expires {me ? new Date(me.expires_at).toLocaleTimeString() : ""}</div>
        <div className="lbl">ACTIVE SESSIONS</div>
        {sessions.map((s) => (
          <div key={s.id} className="mono" style={{ fontSize: 12, padding: "8px 0", borderBottom: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 12 }}>
            <span className="soft" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.user_agent || "unknown device"}</span>
            <span className={s.current ? "green" : "muted"}>{s.current ? "this device" : new Date(s.created_at).toLocaleString()}</span>
          </div>
        ))}
        <button className="btn" style={{ marginTop: 16 }} onClick={logoutAll}>sign out of all devices</button>
        <div className="lbl">DANGER ZONE</div>
        <p className="muted" style={{ fontSize: 14, maxWidth: 560 }}>Deleting your account permanently removes every job, every encrypted upload, every mapping decision and your audit history. This cannot be undone.</p>
        <button className="btn warn" style={{ marginTop: 12 }} onClick={() => setConfirm(true)}>delete my account and all data</button>
      </div>
      {confirm && (
        <Modal onClose={() => setConfirm(false)}>
          <h3 style={{ fontSize: 24, fontWeight: 780 }}>Delete everything?</h3>
          <p className="muted" style={{ margin: "8px 0 16px" }}>Enter your password to confirm. This permanently deletes your account and all data.</p>
          <input className="input" type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="password" autoFocus />
          {err && <div className="err">{err}</div>}
          <div style={{ display: "flex", gap: 10, marginTop: 18 }}><button className="btn warn" onClick={del} disabled={!pw}>delete permanently</button><button className="btn" onClick={() => setConfirm(false)}>cancel</button></div>
        </Modal>
      )}
    </>
  );
}
