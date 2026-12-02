import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { useAuth } from "../auth";

/* ---------- logo: the relational-algebra JOIN symbol (two tables meeting) ---------- */
export function Mark({ size = 26 }: { size?: number }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} aria-hidden="true">
      <g className="jl"><polygon points="9,13 9,51 30,32" fill="#ECEAE3" /></g>
      <g className="jr"><polygon points="55,13 55,51 34,32" fill="#7CF0B4" /></g>
    </svg>
  );
}

export function Brand({ to = "/" }: { to?: string }) {
  return <Link to={to} className="brand" aria-label="SchemaBridge home"><Mark />schemabridge</Link>;
}

/* ---------- cursor-reactive dot field (canvas) ---------- */
export function CursorField({ intensity = 1 }: { intensity?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, dpr = 1, raf = 0;
    const mouse = { x: -9999, y: -9999, tx: -9999, ty: -9999 };
    const gap = 34;
    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = window.innerWidth; h = window.innerHeight;
      cv.width = w * dpr; cv.height = h * dpr; cv.style.width = w + "px"; cv.style.height = h + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const move = (e: PointerEvent) => { mouse.tx = e.clientX; mouse.ty = e.clientY; };
    const leave = () => { mouse.tx = -9999; mouse.ty = -9999; };
    let scrollY = window.scrollY;
    const onScroll = () => { scrollY = window.scrollY; };
    const draw = (t: number) => {
      mouse.x += (mouse.tx - mouse.x) * 0.12; mouse.y += (mouse.ty - mouse.y) * 0.12;
      ctx.clearRect(0, 0, w, h);
      const off = (scrollY * 0.25) % gap;
      for (let y = -gap; y < h + gap; y += gap) {
        for (let x = 0; x < w + gap; x += gap) {
          const py = y - off;
          const dx = x - mouse.x, dy = py - mouse.y;
          const d = Math.sqrt(dx * dx + dy * dy);
          const f = Math.max(0, 1 - d / 210) * intensity;
          const wave = reduce ? 0 : Math.sin(t / 1400 + x * 0.012 + py * 0.009) * 0.5 + 0.5;
          const push = f * 14;
          const nx = x + (d ? (dx / d) * push : 0), ny = py + (d ? (dy / d) * push : 0);
          const r = 0.8 + f * 1.9;
          ctx.fillStyle = f > 0.02 ? `rgba(75,255,165,${0.16 + f * 0.75})` : `rgba(255,255,255,${0.05 + wave * 0.05})`;
          ctx.beginPath(); ctx.arc(nx, ny, r, 0, 6.283); ctx.fill();
        }
      }
      raf = requestAnimationFrame(draw);
    };
    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("pointerleave", leave);
    window.addEventListener("scroll", onScroll, { passive: true });
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerleave", leave);
      window.removeEventListener("scroll", onScroll);
    };
  }, [intensity]);
  return <canvas ref={ref} className="field" aria-hidden="true" />;
}

/* ---------- magnetic hover ---------- */
export function Magnetic({ children, strength = 0.28 }: { children: ReactNode; strength?: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  return (
    <span
      ref={ref}
      style={{ display: "inline-flex", transition: "transform .25s cubic-bezier(.2,.8,.2,1)" }}
      onMouseMove={(e) => {
        const r = ref.current!.getBoundingClientRect();
        const x = (e.clientX - r.left - r.width / 2) * strength, y = (e.clientY - r.top - r.height / 2) * strength;
        ref.current!.style.transform = `translate(${x}px, ${y}px)`;
      }}
      onMouseLeave={() => { ref.current!.style.transform = "translate(0,0)"; }}
    >{children}</span>
  );
}

/* ---------- headline whose letters swell toward the cursor (variable font axes) ---------- */
export function ReactiveTitle({ lines }: { lines: { text: string; dim?: boolean }[] }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const el = ref.current!;
    const chars = Array.from(el.querySelectorAll<HTMLSpanElement>(".ch"));
    let raf = 0, mx = -9999, my = -9999;
    const update = () => {
      raf = 0;
      for (const c of chars) {
        const r = c.getBoundingClientRect();
        const d = Math.hypot(mx - (r.left + r.width / 2), my - (r.top + r.height / 2));
        const f = Math.max(0, 1 - d / 260);
        const wdth = 100 + f * 32, wght = 800 + f * 100;
        c.style.fontVariationSettings = `"wdth" ${wdth.toFixed(0)}, "wght" ${wght.toFixed(0)}`;
        c.style.color = f > 0.35 ? "var(--green)" : "";
      }
    };
    const move = (e: PointerEvent) => { mx = e.clientX; my = e.clientY; if (!raf) raf = requestAnimationFrame(update); };
    const out = () => { mx = my = -9999; if (!raf) raf = requestAnimationFrame(update); };
    window.addEventListener("pointermove", move, { passive: true });
    document.addEventListener("pointerleave", out);
    return () => { window.removeEventListener("pointermove", move); document.removeEventListener("pointerleave", out); cancelAnimationFrame(raf); };
  }, []);
  return (
    <h1 className="reactive" ref={ref} aria-label={lines.map((l) => l.text).join(" ")}>
      {lines.map((l, i) => (
        <span key={i} className={"line" + (l.dim ? " dim" : "")} aria-hidden="true">
          {[...l.text].map((ch, j) => <span key={j} className="ch">{ch === " " ? " " : ch}</span>)}
        </span>
      ))}
    </h1>
  );
}

/* ---------- spotlight that follows the cursor inside cards ---------- */
export function spotlight(e: React.MouseEvent<HTMLElement>) {
  const el = e.currentTarget, r = el.getBoundingClientRect();
  el.style.setProperty("--mx", `${e.clientX - r.left}px`);
  el.style.setProperty("--my", `${e.clientY - r.top}px`);
}

/* ---------- public nav + footer ---------- */
export function Nav() {
  const { me } = useAuth();
  return (
    <header className="nav">
      <Brand />
      <nav className="navlinks" aria-label="Main">
        <a href="/#how">How it works</a>
        <NavLink to="/model">Model</NavLink>
        <NavLink to="/security">Security</NavLink>
      </nav>
      <div className="navright">
        {me ? <Link className="btn go sm" to="/app">Open console</Link> : <>
          <Link className="btn sm" to="/login">Sign in</Link>
          <Link className="btn go sm" to="/signup">Start free</Link>
        </>}
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="footer">
      <div>
        <Brand />
        <p className="muted" style={{ marginTop: 14, maxWidth: 320, fontSize: 14 }}>
          A trained matching model, a data pipeline and a security layer that turn two unfamiliar databases into a tested migration.
        </p>
      </div>
      <div><h6>PRODUCT</h6><Link to="/signup">Create account</Link><Link to="/model">Model card</Link><a href="/#how">How it works</a></div>
      <div><h6>TRUST</h6><Link to="/security">Security</Link><Link to="/privacy">Privacy policy</Link><Link to="/terms">Terms of service</Link></div>
      <div><h6>STATUS</h6><a href="/api/health" target="_blank" rel="noopener noreferrer">API health</a><span className="muted mono" style={{ fontSize: 12 }}>v1.0 · FastAPI + React on Vercel</span></div>
      <div className="fine"><span>© {new Date().getFullYear()} SchemaBridge</span><span>data encrypted at rest · AES-256-GCM</span></div>
    </footer>
  );
}

export function CookieNotice() {
  const [show, setShow] = useState(false);
  useEffect(() => {
    try { setShow(localStorage.getItem("sb_cookie_ok") !== "1"); } catch { setShow(true); }
  }, []);
  if (!show) return null;
  return (
    <div className="cookie" role="dialog" aria-label="Cookie notice">
      We use one essential cookie to keep you signed in. No tracking, no ads, no analytics. <Link to="/privacy">Privacy policy</Link>
      <div><button className="btn sm" onClick={() => { try { localStorage.setItem("sb_cookie_ok", "1"); } catch { /* storage blocked */ } setShow(false); }}>got it</button></div>
    </div>
  );
}

/* ---------- toasts ---------- */
type Toast = { id: number; text: string; kind: "s" | "e" | "i" };
const ToastCtx = createContext<(text: string, kind?: Toast["kind"]) => void>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, kind: Toast["kind"] = "i") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, text, kind }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 4200);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">{items.map((t) => <div key={t.id} className={"toast " + t.kind}>{t.text}</div>)}</div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);
