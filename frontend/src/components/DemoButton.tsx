import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

/** One click: a throw-away guest account, the sample migration, and the guided tour. */
export default function DemoButton({ className = "cta solid", label = "Try the live demo — no sign-up →" }: { className?: string; label?: string }) {
  const { startDemo } = useAuth();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true); setErr("");
    try { const id = await startDemo(); nav(`/app/jobs/${id}?tour=1`); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <>
      <button type="button" className={className} onClick={go} disabled={busy}>{busy ? "Preparing the demo…" : label}</button>
      {err && <span className="red" role="alert" style={{ fontSize: 13 }}>{err}</span>}
    </>
  );
}
