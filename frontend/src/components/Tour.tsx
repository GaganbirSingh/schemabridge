import { useEffect, useState } from "react";

export type TourStep = {
  target?: string;            // value of a data-tour attribute to spotlight
  title: string;
  body: string;
  enter?: () => void;         // runs when the step opens (e.g. select a row)
  act?: { label: string; run: () => void | Promise<void> };  // optional "do it for me"
};

/** A small guided walkthrough: highlights one part of the screen at a time and explains it. */
export default function Tour({ steps, onClose }: { steps: TourStep[]; onClose: () => void }) {
  const [i, setI] = useState(0);
  const [busy, setBusy] = useState(false);
  const s = steps[i];
  useEffect(() => {
    s.enter?.();
    const t = setTimeout(() => {
      document.querySelectorAll(".tour-hl").forEach((e) => e.classList.remove("tour-hl"));
      const el = s.target ? document.querySelector(`[data-tour="${s.target}"]`) : null;
      if (el) { el.classList.add("tour-hl"); el.scrollIntoView({ behavior: "smooth", block: "center" }); }
    }, 120);
    return () => clearTimeout(t);
  }, [i]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => document.querySelectorAll(".tour-hl").forEach((e) => e.classList.remove("tour-hl")), []);
  const next = () => (i < steps.length - 1 ? setI(i + 1) : onClose());
  const doIt = async () => {
    if (!s.act) return;
    setBusy(true);
    try { await s.act.run(); } finally { setBusy(false); }
    setI((x) => Math.min(x + 1, steps.length - 1));
  };
  return (
    <div className="tour" role="dialog" aria-label="Guided tour">
      <div className="tour-top"><span>GUIDED TOUR · {i + 1} / {steps.length}</span><button onClick={onClose} aria-label="Close the tour">✕</button></div>
      <h4>{s.title}</h4>
      <p>{s.body}</p>
      <div className="tour-bar"><i style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>
      <div className="tour-actions">
        <button className="btn sm" onClick={() => setI(Math.max(0, i - 1))} disabled={i === 0}>back</button>
        <span style={{ flex: 1 }} />
        {s.act && <button className="btn sm go" onClick={doIt} disabled={busy}>{busy ? "working…" : s.act.label}</button>}
        <button className={"btn sm" + (s.act ? "" : " go")} onClick={next}>{i === steps.length - 1 ? "finish" : s.act ? "skip →" : "next →"}</button>
      </div>
    </div>
  );
}
