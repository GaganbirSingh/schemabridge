import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Footer, Nav } from "../components/ui";

function DocPage({ eyebrow, title, children }: { eyebrow: string; title: ReactNode; children: ReactNode }) {
  useEffect(() => { window.scrollTo(0, 0); }, []);
  return (
    <>
      <div className="page"><Nav />
        <article className="doc"><div className="eyebrow">{eyebrow}</div><h1>{title}</h1>{children}</article>
        <Footer />
      </div>
    </>
  );
}

const UPDATED = "2 December 2026";

type MetricSet = { precision: number; recall: number; f1: number; top1_accuracy: number; roc_auc?: number; avg_precision?: number };
type Card = {
  name: string; version: string; trained_at: string; algorithm: string; features: string[]; n_features: number;
  training_data: { source: string; domains: string[]; table_pairs: number; column_pairs: number; positive_pairs: number };
  evaluation: { protocol: string; threshold: number; model: MetricSet; baseline_name_only: MetricSet };
  thresholds: Record<string, number>; limitations: string[]; library_versions: Record<string, string>;
};

export function ModelCard() {
  const [c, setC] = useState<Card | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.get<Card>("/api/model").then(setC).catch((e) => setErr(e.message)); }, []);
  const p = (x?: number) => (x === undefined ? "—" : (x * 100).toFixed(1) + "%");
  return (
    <DocPage eyebrow="// MODEL CARD" title={<>How the matcher<br />works, and where it fails.</>}>
      {err && <div className="err">{err}</div>}
      {!c && !err && <div className="loading"><span className="spin" /></div>}
      {c && <>
        <p><code>{c.version}</code> · trained {new Date(c.trained_at).toLocaleString()}</p>
        <h2>What it does</h2>
        <p>Given a column from an old system and a column from a new system, the model estimates the probability that they hold the same information. It scores every possible pair, then the Hungarian algorithm picks the best one-to-one set of matches for the whole table. Pairs below the threshold become “no match”.</p>
        <p><b>Algorithm:</b> {c.algorithm}.</p>
        <h2>Evaluation</h2>
        <p>{c.evaluation.protocol}.</p>
        <table>
          <thead><tr><th>metric</th><th>SchemaBridge</th><th>name-only baseline</th></tr></thead>
          <tbody>
            {(["precision", "recall", "f1", "top1_accuracy"] as const).map((k) => (
              <tr key={k}><td>{k}</td><td className="green">{p(c.evaluation.model[k])}</td><td>{p(c.evaluation.baseline_name_only[k])}</td></tr>
            ))}
            <tr><td>roc_auc</td><td className="green">{c.evaluation.model.roc_auc?.toFixed(4)}</td><td>—</td></tr>
          </tbody>
        </table>
        <p>The baseline only compares column names (token similarity plus synonyms). The gap shows how much reading the values, formats and statistics adds.</p>
        <h2>Training data</h2>
        <p>{c.training_data.source}: {c.training_data.table_pairs.toLocaleString()} table pairs and {c.training_data.column_pairs.toLocaleString()} labelled column pairs ({c.training_data.positive_pairs.toLocaleString()} true matches) across {c.training_data.domains.length} business domains: {c.training_data.domains.join(", ")}. The legacy side is made messy on purpose: abbreviations, prefixes, cryptic names like <code>FLD_017</code>, other date and phone formats, codes instead of labels, padded and upper-case text.</p>
        <h2>The {c.n_features} signals</h2>
        <p style={{ fontFamily: "var(--mono)", fontSize: 12.5, lineHeight: 2 }}>{c.features.join(" · ")}</p>
        <p>They fall into four groups: <b>name meaning</b> (abbreviation expansion, synonyms, fuzzy similarity), <b>values</b> (overlap of actual values and digit sequences, numeric range overlap), <b>format</b> (17 value patterns such as dates, phones, emails and codes) and <b>statistics</b> (null rate, uniqueness, length). Four rank features compare each pair with the best alternative for the same column.</p>
        <h2>Thresholds</h2>
        <ul>
          <li>Minimum to propose a match: <code>{c.thresholds.minimum_match}</code> (chosen to maximise F1 on a validation split).</li>
          <li>Marked “confident” at <code>{c.thresholds.auto_accept_suggestion}</code>. Nothing is ever accepted without a person clicking.</li>
        </ul>
        <h2>Limitations</h2>
        <ul>{c.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
        <h2>Software</h2>
        <p style={{ fontFamily: "var(--mono)", fontSize: 13 }}>{Object.entries(c.library_versions).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>
      </>}
    </DocPage>
  );
}

export function Security() {
  return (
    <DocPage eyebrow="// SECURITY" title={<>Security is part<br />of the product.</>}>
      <p>This page describes exactly how SchemaBridge protects accounts and uploaded data. If you find a vulnerability, please report it responsibly to the site operator before disclosing it.</p>
      <h2>Accounts</h2>
      <ul>
        <li>Passwords are hashed with <b>Argon2id</b> (64 MB memory, 3 passes). We never store or log a plain password.</li>
        <li>Passwords need 10+ characters with letters and numbers; very common passwords are refused.</li>
        <li>Five wrong attempts lock the account for 15 minutes. Login, sign-up and upload endpoints are rate-limited per IP address.</li>
        <li>Sessions use a random 256-bit token in a cookie marked <code>HttpOnly</code>, <code>Secure</code> and <code>SameSite=Strict</code>. Only a SHA-256 hash of the token is stored, so a database leak can't be replayed as a login. Sessions expire after 8 hours, and you can sign out of every device from Settings.</li>
      </ul>
      <h2>Requests</h2>
      <ul>
        <li>Every state-changing request needs a per-session <b>CSRF token</b>, and requests from other origins are rejected.</li>
        <li>A strict <b>Content Security Policy</b> allows scripts, styles and fonts only from this site, and blocks framing (clickjacking).</li>
        <li>Other headers: <code>X-Content-Type-Options: nosniff</code>, <code>Referrer-Policy</code>, <code>Permissions-Policy</code>, cross-origin isolation, and HSTS when served over HTTPS.</li>
        <li>All input is validated on the server. Each job is checked against its owner on every request; another user's job always returns “not found”.</li>
      </ul>
      <h2>Your data</h2>
      <ul>
        <li>Uploads must be CSV text under 2 MB; binary files are rejected. Only the first 5,000 rows are read.</li>
        <li>Each file is encrypted with <b>AES-256-GCM</b> using its own random data key. That key is itself encrypted with a master key kept outside the database (envelope encryption). The database never contains readable upload data.</li>
        <li>Generated SQL is validated in an isolated in-memory DuckDB instance with external file and network access switched off.</li>
        <li>Jobs and their files are deleted automatically after 30 days. You can delete a job, or your whole account and everything in it, at any time.</li>
        <li>An audit log records sign-ins, uploads, decisions and exports, and you can read your own log in the console.</li>
      </ul>
      <h2>Infrastructure</h2>
      <ul>
        <li>The app runs as a Vercel Function behind Vercel's TLS, with a managed Postgres database (Neon). A Docker image is also provided for self-hosting.</li>
        <li>Secrets (master key, database URL) come from environment variables and are never committed to the repository.</li>
        <li>Every push runs the automated test suite, including security tests for CSRF, cross-site requests, login lock-out, encryption at rest and access control.</li>
      </ul>
    </DocPage>
  );
}

export function Privacy() {
  return (
    <DocPage eyebrow="// PRIVACY POLICY" title="Privacy policy">
      <p className="muted">Last updated {UPDATED}</p>
      <div className="notice">SchemaBridge is a portfolio project. Please upload sample or anonymised data only, never real personal data of other people.</div>
      <h2>What we collect</h2>
      <ul>
        <li><b>Account data:</b> your email address and a one-way hash of your password.</li>
        <li><b>Uploaded files:</b> the CSV files you upload, stored encrypted, plus column statistics (types, null rates, value patterns) needed for matching.</li>
        <li><b>Activity:</b> an audit log of sign-ins, uploads, mapping decisions and exports, with the IP address of each request.</li>
      </ul>
      <h2>What we don't do</h2>
      <ul><li>No advertising, no tracking pixels, no analytics, and no third-party scripts.</li><li>We do not sell or share your data. Your files are never used to train the model.</li></ul>
      <h2>Cookies</h2>
      <p>One strictly necessary cookie, <code>sb_session</code>, keeps you signed in. It expires after 8 hours or when you log out. Your browser's local storage remembers that you dismissed the cookie notice. That is all.</p>
      <h2>Retention and deletion</h2>
      <p>Jobs and uploaded files are deleted automatically 30 days after creation. You can delete any job immediately, or delete your account in Settings, which removes your account, all jobs, all files and your audit history.</p>
      <h2>Security</h2>
      <p>See the <Link to="/security" className="green">security page</Link> for how data is protected.</p>
      <h2>Your rights</h2>
      <p>You can access your data in the console, export your mappings, and delete everything at any time. For other requests, contact the site operator.</p>
    </DocPage>
  );
}

export function Terms() {
  return (
    <DocPage eyebrow="// TERMS OF SERVICE" title="Terms of service">
      <p className="muted">Last updated {UPDATED}</p>
      <h2>1. The service</h2>
      <p>SchemaBridge suggests column mappings between two tables, generates transformation SQL and data-quality tests, and validates them on the sample you upload. It is provided free of charge as a demonstration project.</p>
      <h2>2. Your account</h2>
      <p>Keep your password secret. You are responsible for activity on your account. One person per account.</p>
      <h2>3. Acceptable use</h2>
      <ul>
        <li>Only upload data you have the right to use. Do not upload real personal, financial or health data of other people.</li>
        <li>Do not attempt to break, overload, probe or bypass the security of the service, or access other users' data.</li>
        <li>Do not use automated scripts beyond normal use of the interface.</li>
      </ul>
      <h2>4. Suggestions, not guarantees</h2>
      <p>Matches and generated SQL are suggestions produced by a statistical model. Always review them, and test any migration in a non-production environment before running it on real systems. The service is provided “as is”, without warranties of any kind.</p>
      <h2>5. Liability</h2>
      <p>To the maximum extent allowed by law, the operator is not liable for any loss of data, revenue or profit arising from use of the service or of generated outputs.</p>
      <h2>6. Your content</h2>
      <p>You keep all rights to what you upload and export. You grant us only the permission needed to store and process it to provide the service. Content is deleted as described in the <Link to="/privacy" className="green">privacy policy</Link>.</p>
      <h2>7. Changes and termination</h2>
      <p>We may change these terms or the service. Accounts that break these terms may be suspended. You can stop using the service and delete your account at any time.</p>
    </DocPage>
  );
}

export function NotFound() {
  return (
    <DocPage eyebrow="// 404" title={<>No bridge<br /><span className="muted">to this page.</span></>}>
      <p>The address doesn't match anything here. It may have moved, or the job may have been deleted after 30 days.</p>
      <p style={{ marginTop: 24 }}><Link to="/" className="btn go">← back to the start</Link></p>
    </DocPage>
  );
}
