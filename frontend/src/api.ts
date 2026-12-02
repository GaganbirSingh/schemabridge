let csrf = "";
export const setCsrf = (t: string) => { csrf = t; };

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  if (method !== "GET" && csrf) headers["X-CSRF-Token"] = csrf;
  let res: Response;
  try {
    res = await fetch(url, { method, headers, body: payload, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const j = await res.json(); if (j?.detail) msg = typeof j.detail === "string" ? j.detail : msg; } catch { /* not json */ }
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T,>(u: string) => request<T>("GET", u),
  post: <T,>(u: string, b?: unknown) => request<T>("POST", u, b),
  patch: <T,>(u: string, b?: unknown) => request<T>("PATCH", u, b),
  del: <T,>(u: string, b?: unknown) => request<T>("DELETE", u, b),
};

export type Signals = { name: number; values: number; format: number; stats: number; type_match: boolean };
export type Transform = { sql: string; label: string; review: boolean; mapping: Record<string, string>; target_type: string };
export type MatchT = {
  id: string; source: string; source_type: string; target: string | null; score: number;
  status: "auto" | "review" | "unmatched" | "manual"; decision: "pending" | "accepted" | "rejected";
  signals: Signals | null; alternatives: { target: string; score: number }[]; transform: Transform | null; decided_at: string | null;
};
export type Counts = { columns: number; auto: number; review: number; unmatched: number; accepted: number; rejected: number; pending: number };
export type JobSummary = {
  id: string; name: string; status: string; source_table: string; target_table: string; created_at: string;
  expires_at: string; model_version: string; counts: Counts; validated: boolean;
};
export type Validation = {
  passed: boolean; ran_at: string; rows_in: number; rows_loaded: number; load_error: string | null;
  columns: { target: string; source?: string; ok: boolean; skipped?: boolean; error?: string; null_rate?: number; preview?: string[] }[];
  tests: { column: string; test: string; passed: boolean; failing_rows?: number; error?: string }[];
};
export type ColumnInfo = { name: string; type: string; null_rate: number; unique_ratio: number };
export type JobDetail = JobSummary & {
  matches: MatchT[]; source_columns: ColumnInfo[]; target_columns: ColumnInfo[];
  rows: { source: number; target: number; truncated: boolean }; validation: Validation | null; auto_threshold: number;
};
export type Me = { email: string; csrf: string; expires_at: string; member_since?: string; demo?: boolean };
