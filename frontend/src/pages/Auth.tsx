import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth";
import DemoButton from "../components/DemoButton";
import { Nav } from "../components/ui";

function strength(pw: string): { score: number; label: string; color: string } {
  let s = 0;
  if (pw.length >= 10) s++;
  if (pw.length >= 14) s++;
  if (/[A-Za-z]/.test(pw) && /\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  const labels = ["too weak", "weak", "okay", "strong", "very strong"];
  const colors = ["#ff5d5d", "#ff8a5d", "#ffb547", "#9be37a", "#4bffa5"];
  return { score: s, label: labels[s], color: colors[s] };
}

function safeNext(next: string | null) {
  return next && next.startsWith("/app") && !next.startsWith("//") ? next : "/app";
}

function Side({ a, b }: { a: string; b: string }) {
  return (
    <div className="side">
      <h1>{a} <em>{b}</em></h1>
      <div className="mono muted" style={{ fontSize: 12, lineHeight: 2 }}>
        <div><span className="green">✓</span> passwords hashed with Argon2id</div>
        <div><span className="green">✓</span> session cookie is HttpOnly, Secure, SameSite=Strict</div>
        <div><span className="green">✓</span> uploads encrypted with AES-256-GCM</div>
        <div><span className="green">✓</span> your data is deleted after 30 days</div>
      </div>
    </div>
  );
}

export function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [q] = useSearchParams();
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try { await login(email, pw); nav(safeNext(q.get("next")), { replace: true }); }
    catch (x) { setErr((x as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <>
      <div className="page"><Nav />
        <div className="auth">
          <Side a="Welcome" b="back." />
          <form onSubmit={submit} noValidate>
            <h2>Log in</h2>
            <p className="muted">No account yet? <Link to="/signup" className="green">Create one</Link></p>
            <div className="fieldset"><label className="l" htmlFor="em">EMAIL</label>
              <input id="em" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} /></div>
            <div className="fieldset"><label className="l" htmlFor="pw">PASSWORD</label>
              <input id="pw" className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required maxLength={128} /></div>
            {err && <div className="err" role="alert">{err}</div>}
            <button className="btn go lg" style={{ marginTop: 24, width: "100%", justifyContent: "center" }} disabled={busy || !email || !pw}>
              {busy ? <span className="spin" /> : "log in →"}</button>
            <p className="hint">5 wrong attempts lock the account for 15 minutes.</p>
            <div className="or">OR</div>
            <DemoButton className="btn lg demo-full" label="Try with a demo account (no sign-up)" />
          </form>
        </div>
      </div>
    </>
  );
}

export function Signup() {
  const { signup } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [accept, setAccept] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const st = strength(pw);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    if (pw !== pw2) { setErr("The two passwords don't match."); return; }
    setBusy(true);
    try { await signup(email, pw, accept); nav("/app/new", { replace: true }); }
    catch (x) { setErr((x as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <>
      <div className="page"><Nav />
        <div className="auth">
          <Side a="Start" b="mapping." />
          <form onSubmit={submit} noValidate>
            <h2>Create your account</h2>
            <p className="muted">Already have one? <Link to="/login" className="green">Log in</Link></p>
            <div className="fieldset"><label className="l" htmlFor="em">EMAIL</label>
              <input id="em" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} /></div>
            <div className="fieldset"><label className="l" htmlFor="pw">PASSWORD</label>
              <input id="pw" className="input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required maxLength={128} />
              <div className="meter"><i style={{ width: `${(st.score / 4) * 100}%`, background: st.color }} /></div>
              <div className="hint">{pw ? st.label + " · " : ""}10+ characters with letters and numbers</div></div>
            <div className="fieldset"><label className="l" htmlFor="pw2">CONFIRM PASSWORD</label>
              <input id="pw2" className="input" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required maxLength={128} /></div>
            <label className="check"><input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
              <span>I agree to the <Link to="/terms" target="_blank">Terms of Service</Link> and the <Link to="/privacy" target="_blank">Privacy Policy</Link>.</span></label>
            {err && <div className="err" role="alert">{err}</div>}
            <button className="btn go lg" style={{ marginTop: 24, width: "100%", justifyContent: "center" }} disabled={busy || !email || !pw || !pw2 || !accept}>
              {busy ? <span className="spin" /> : "create account →"}</button>
            <div className="or">OR</div>
            <DemoButton className="btn lg demo-full" label="Just looking? Try a demo account" />
          </form>
        </div>
      </div>
    </>
  );
}
