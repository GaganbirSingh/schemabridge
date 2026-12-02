import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import DemoButton from "../components/DemoButton";
import { Mark } from "../components/ui";

const COLS = [
  { modern: "customer_id", legacy: "CUST_ID", type: "text", score: "1.00" },
  { modern: "full_name", legacy: "CUST_NM", type: "text", score: "0.99" },
  { modern: "email", legacy: "EML_ADDR", type: "text", score: "1.00" },
  { modern: "phone_number", legacy: "TEL_NO", type: "text", score: "1.00" },
  { modern: "date_of_birth", legacy: "BIRTH_DT", type: "date", score: "1.00" },
  { modern: "is_active", legacy: "ACT_FLG", type: "boolean", score: "0.99" },
  { modern: "created_at", legacy: "CRT_TS", type: "timestamp", score: "0.99" },
  { modern: "credit_limit", legacy: "CR_LMT", type: "decimal", score: "1.00" },
];

const STEPS = [
  { n: "01", t: "Upload two tables", b: "A CSV from the old system and one from the new. Encrypted the moment they arrive." },
  { n: "02", t: "The model matches", b: "Every column pair is scored on 32 signals, then the best one-to-one mapping is chosen. Each match shows why." },
  { n: "03", t: "Prove it, then export", b: "The generated SQL runs on your sample with quality tests. Only then can you export SQL, dbt or JSON." },
];

const MAPS = [
  { from: "BIRTH_DT", to: "date_of_birth", kind: "date", note: "19951205  →  1995-12-05",
    sql: "CAST(strptime(BIRTH_DT, '%Y%m%d')\n     AS DATE)" },
  { from: "CUST_ID", to: "customer_id", kind: "id", note: "C0010196  →  CUS-10196",
    sql: "'CUS-' || lpad(\n  regexp_replace(CUST_ID, '[^0-9]', ''),\n  5, '0')" },
  { from: "ACT_FLG", to: "is_active", kind: "boolean", note: "Y / N  →  true / false",
    sql: "CASE WHEN lower(ACT_FLG) IN ('y','yes','1')\n       THEN TRUE\n     WHEN lower(ACT_FLG) IN ('n','no','0')\n       THEN FALSE END" },
  { from: "CR_LMT", to: "credit_limit", kind: "decimal", note: "$25,000.00  →  25000.00",
    sql: "CAST(regexp_replace(CR_LMT,\n     '[^0-9.]', '') AS DECIMAL(18,2))" },
  { from: "CUST_NM", to: "full_name", kind: "text", note: "RICARDO HUNTER  →  Ricardo Hunter",
    sql: "array_to_string(list_transform(\n  string_split(lower(trim(CUST_NM)), ' '),\n  lambda w: upper(w[1]) || w[2:]), ' ')" },
];

type Card = { evaluation: { model: { f1: number } }; n_features: number };

/* a thin ring that trails the pointer and fills in over links and buttons */
function Cursor({ hidden }: { hidden: boolean }) {
  const ring = useRef<HTMLDivElement>(null);
  const dot = useRef<HTMLDivElement>(null);
  const [hot, setHot] = useState(false);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    let x = -100, y = -100, rx = -100, ry = -100, raf = 0;
    const move = (e: PointerEvent) => {
      x = e.clientX; y = e.clientY; setSeen(true);
      setHot(!!(e.target as HTMLElement).closest?.("a, button"));
    };
    const tick = () => {
      rx += (x - rx) * 0.2; ry += (y - ry) * 0.2;
      if (ring.current) ring.current.style.transform = `translate(${rx}px, ${ry}px) translate(-50%, -50%)`;
      if (dot.current) dot.current.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
      raf = requestAnimationFrame(tick);
    };
    window.addEventListener("pointermove", move, { passive: true });
    raf = requestAnimationFrame(tick);
    return () => { window.removeEventListener("pointermove", move); cancelAnimationFrame(raf); };
  }, []);
  const size = hidden ? 0 : hot ? 64 : 30;
  return (
    <>
      <div ref={ring} className={"ring" + (hot ? " hot" : "")} aria-hidden="true" style={{ width: size, height: size, opacity: seen ? 1 : 0 }} />
      <div ref={dot} className="dot" aria-hidden="true" style={{ opacity: seen ? 1 : 0 }} />
    </>
  );
}

export default function Landing() {
  const { me } = useAuth();
  const [lens, setLens] = useState({ x: 0, y: 0, on: false });
  const [step, setStep] = useState(0);
  const [pick, setPick] = useState(0);
  const [card, setCard] = useState<Card | null>(null);
  useEffect(() => { api.get<Card>("/api/model").then(setCard).catch(() => {}); }, []);
  useEffect(() => {
    if (location.hash) document.querySelector(location.hash)?.scrollIntoView();
  }, []);

  const start = me ? "/app/new" : "/signup";
  const onLens = (e: MouseEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    setLens({ x: e.clientX - r.left, y: e.clientY - r.top, on: true });
  };
  const m = MAPS[pick];
  const f1 = card ? (card.evaluation.model.f1 * 100).toFixed(1) : "98.9";

  return (
    <div className="ml">
      <Cursor hidden={lens.on} />
      <div className="wrap">
        <header className="mhead">
          <Link to="/" className="brand" aria-label="SchemaBridge home"><Mark />schemabridge</Link>
          <nav className="mnav" aria-label="Main">
            <a className="ul hide-sm" href="#how">How it works</a>
            <DemoButton className="ul hide-sm demo-link" label="Live demo" />
            <Link className="ul hide-sm" to="/model">Model</Link>
            <Link className="ul hide-sm" to="/security">Security</Link>
            {me ? <Link className="cta solid sm" to="/app">Open console</Link> : <>
              <Link className="ul" to="/login">Sign in</Link>
              <Link className="cta solid sm" to="/signup">Start free</Link>
            </>}
          </nav>
        </header>

        <section className="hero1" id="top">
          <p className="kick">AI SCHEMA MATCHING — FOR DATA MIGRATIONS</p>
          <h1>Every old column <em>finds its</em> new home.</h1>
          <div className="hrow">
            <p className="lede1">Upload a table from the old system and one from the new. A trained model matches every column, writes the migration SQL, and proves it runs. You only approve.</p>
            <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
              <DemoButton />
              {me ? <Link className="cta line" to="/app">Open console</Link> : <Link className="cta line" to="/signup">Create free account</Link>}
            </div>
          </div>
        </section>

        <section className="lens" aria-label="Column names in the new system" onMouseMove={onLens} onMouseLeave={() => setLens((l) => ({ ...l, on: false }))}>
          <div className="grid">
            {COLS.map((c) => <div key={c.modern} className="lc">{c.modern}<small>{c.type}</small></div>)}
          </div>
          <div className="over" aria-hidden="true" style={{ clipPath: `circle(${lens.on ? 130 : 0}px at ${lens.x}px ${lens.y}px)` }}>
            <div className="grid">
              {COLS.map((c) => <div key={c.legacy} className="lc" style={{ fontWeight: 500 }}>{c.legacy}<small>match {c.score}</small></div>)}
            </div>
          </div>
          <p className="cap">HOVER TO SEE WHAT EACH COLUMN USED TO BE CALLED</p>
        </section>

        <section className="s3" id="how">
          <div className="head">
            <h2 className="serif h">Three steps. <em className="m">No guesswork.</em></h2>
            <p className="kick">HOVER A STEP</p>
          </div>
          <div style={{ borderTop: "1px solid var(--line)" }}>
            {STEPS.map((s, i) => (
              <div key={s.n} className={"srow" + (step === i ? " on" : "")} onMouseEnter={() => setStep(i)}>
                <span className="n">{s.n}</span><span className="t">{s.t}</span><span className="b">{s.b}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="sql2" id="model">
          <div>
            <p className="kick" style={{ marginBottom: 24 }}>WHAT IT WRITES FOR YOU</p>
            {MAPS.map((x, i) => (
              <div key={x.from} className={"mrow" + (pick === i ? " on" : "")} onMouseEnter={() => setPick(i)}>
                <span>{x.from} <span>→</span> {x.to}</span><span className="muted" style={{ fontSize: 12 }}>{x.kind}</span>
              </div>
            ))}
          </div>
          <div className="codebox">
            <div className="kick" style={{ fontSize: 11 }}>GENERATED SQL · {m.from} → {m.to}</div>
            <pre>{m.sql}</pre>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, fontSize: 14, color: "var(--mute)" }}>
              <span>{m.note}</span><span className="green">✓ runs on your sample</span>
            </div>
          </div>
        </section>

        <section className="stats3" id="security">
          <div><b>{f1}<small>%</small></b><p>F1 on business domains the model never saw in training (synthetic benchmark).</p></div>
          <div><b>{card?.n_features ?? 32}</b><p>signals read for every column pair: name meaning, values, format, statistics.</p></div>
          <div><b>AES<small>-256</small></b><p>encryption on every upload. Deleted automatically after 30 days.</p></div>
        </section>

        <section className="end">
          <h2 className="serif">Your first mapping takes <em>under a minute.</em></h2>
          <div style={{ display: "flex", gap: 14, justifyContent: "center", flexWrap: "wrap", marginTop: 50 }}>
            <DemoButton label="Try the guided demo →" />
            <Link className="cta line" to={start}>Create a free account</Link>
          </div>
          <p className="kick" style={{ marginTop: 22 }}>THE DEMO USES A THROW-AWAY GUEST ACCOUNT, DELETED AFTER 24 HOURS</p>
        </section>

        <footer className="mfoot">
          <span>© {new Date().getFullYear()} SchemaBridge</span>
          <nav aria-label="Footer">
            <Link className="ul" to="/privacy">Privacy</Link><Link className="ul" to="/terms">Terms</Link>
            <Link className="ul" to="/security">Security</Link><Link className="ul" to="/model">Model card</Link>
            <a className="ul" href="/api/health" target="_blank" rel="noopener noreferrer">Status</a>
          </nav>
        </footer>
      </div>
    </div>
  );
}
