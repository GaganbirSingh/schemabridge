import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { api, ApiError, setCsrf, type Me } from "./api";

type Ctx = {
  me: Me | null; ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (email: string, password: string, accept: boolean) => Promise<void>;
  logout: () => Promise<void>;
  startDemo: () => Promise<string>;
  refresh: () => Promise<void>;
  clear: () => void;
};
const AuthCtx = createContext<Ctx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const apply = (m: Me | null) => { setMe(m); setCsrf(m?.csrf || ""); };

  const refresh = useCallback(async () => {
    try {
      const s = await api.get<Me & { authenticated: boolean }>("/api/auth/session");
      apply(s.authenticated ? s : null);
    } catch (e) { if (e instanceof ApiError && e.status === 401) apply(null); }
    finally { setReady(true); }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);

  const value: Ctx = {
    me, ready, refresh,
    clear: () => apply(null),
    login: async (email, password) => apply(await api.post<Me>("/api/auth/login", { email, password })),
    signup: async (email, password, accept) => apply(await api.post<Me>("/api/auth/signup", { email, password, accept_terms: accept })),
    logout: async () => { try { await api.post("/api/auth/logout"); } finally { apply(null); } },
    startDemo: async () => { const r = await api.post<Me & { job_id: string }>("/api/auth/demo"); apply(r); return r.job_id; },
  };
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => {
  const c = useContext(AuthCtx);
  if (!c) throw new Error("useAuth outside provider");
  return c;
};

export function RequireAuth({ children }: { children: ReactNode }) {
  const { me, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <div className="loading"><span className="spin" />checking session…</div>;
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname)}`} replace />;
  return <>{children}</>;
}
