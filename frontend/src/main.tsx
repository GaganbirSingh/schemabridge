import { StrictMode, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, RequireAuth, useAuth } from "./auth";
import { CookieNotice, ToastProvider } from "./components/ui";
import { AuditPage, Dashboard, NewJob, Settings, Shell } from "./pages/App";
import { Login, Signup } from "./pages/Auth";
import { ModelCard, NotFound, Privacy, Security, Terms } from "./pages/Docs";
import Landing from "./pages/Landing";
import Review from "./pages/Review";
import "./styles.css";

const TITLES: [RegExp, string][] = [
  [/^\/$/, "SchemaBridge — map any legacy schema in seconds"], [/^\/login/, "Log in · SchemaBridge"],
  [/^\/signup/, "Create account · SchemaBridge"], [/^\/model/, "Model card · SchemaBridge"], [/^\/security/, "Security · SchemaBridge"],
  [/^\/privacy/, "Privacy · SchemaBridge"], [/^\/terms/, "Terms · SchemaBridge"], [/^\/app\/jobs/, "Review · SchemaBridge"],
  [/^\/app\/new/, "New mapping · SchemaBridge"], [/^\/app/, "Console · SchemaBridge"],
];

function Titles() {
  const { pathname } = useLocation();
  useEffect(() => { document.title = TITLES.find(([r]) => r.test(pathname))?.[1] ?? "SchemaBridge"; }, [pathname]);
  return null;
}

function GuestOnly({ children }: { children: React.ReactNode }) {
  // only bounce people who were already signed in when they opened the page;
  // a fresh login/sign-up navigates on its own
  const { me, ready } = useAuth();
  const first = useRef<boolean | null>(null);
  if (ready && first.current === null) first.current = !!me;
  if (first.current) return <Navigate to="/app" replace />;
  return <>{children}</>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
          <Titles />
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/login" element={<GuestOnly><Login /></GuestOnly>} />
            <Route path="/signup" element={<GuestOnly><Signup /></GuestOnly>} />
            <Route path="/model" element={<ModelCard />} />
            <Route path="/security" element={<Security />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="/terms" element={<Terms />} />
            <Route path="/app" element={<RequireAuth><Shell /></RequireAuth>}>
              <Route index element={<Dashboard />} />
              <Route path="new" element={<NewJob />} />
              <Route path="jobs/:id" element={<Review />} />
              <Route path="audit" element={<AuditPage />} />
              <Route path="settings" element={<Settings />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Routes>
          <CookieNotice />
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);
