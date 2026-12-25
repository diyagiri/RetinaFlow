import { useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, ROLES, setApiRole, type ModelInfo, type Role } from "./api";
import PhonePanel from "./components/PhonePanel";
import { Logo } from "./components/ui";
import { SwitchRole } from "./role";
import Capture from "./pages/Capture";
import CaseReview from "./pages/CaseReview";
import Dashboard from "./pages/Dashboard";
import Integration from "./pages/Integration";
import Referrals from "./pages/Referrals";
import Report from "./pages/Report";
import Welcome from "./pages/Welcome";
import Worklist from "./pages/Worklist";

const NAV: { to: string; label: string; roles: Role[] }[] = [
  { to: "/capture", label: "Capture", roles: ["technician"] },
  { to: "/worklist", label: "Worklist", roles: ["doctor"] },
  { to: "/referrals", label: "Referrals", roles: ["coordinator"] },
  { to: "/dashboard", label: "Dashboard", roles: ["coordinator", "doctor"] },
  { to: "/integration", label: "Integration", roles: ["it"] },
];

export const HOME: Record<Role, string> = { technician: "/capture", doctor: "/worklist", coordinator: "/referrals", it: "/integration" };

export default function App() {
  const [role, setRole] = useState<Role>((localStorage.getItem("rf-role") as Role) || "doctor");
  const [model, setModel] = useState<ModelInfo | null>(null);
  const [phoneOpen, setPhoneOpen] = useState(false);
  const navigate = useNavigate();
  const { pathname } = useLocation();

  useEffect(() => {
    api.get<ModelInfo>("/api/model").then(setModel).catch(() => setModel(null));
  }, []);

  function switchRole(r: Role, go = true) {
    setRole(r);
    setApiRole(r);
    if (go) navigate(HOME[r]);
  }

  if (pathname === "/") return <Welcome model={model} onPickRole={switchRole} />;

  return (
    <SwitchRole.Provider value={switchRole}>
    <div className="min-h-screen">
      <div className="bg-ink px-4 py-1.5 text-center text-xs text-slate-200">
        Portfolio prototype · synthetic patients and a simulated hospital · not a medical device
        {model?.mode === "demo" && <span className="ml-2 rounded bg-amber-400 px-1.5 py-0.5 font-semibold text-slate-900">Demo AI engine: train and install the model to see real predictions</span>}
      </div>
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur [view-transition-name:app-header]">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2.5">
          <NavLink to="/" className="flex items-center gap-2 text-lg font-medium tracking-tight text-slate-900">
            <Logo className="h-7 w-7 text-brand-700" />
            RetinaFlow
          </NavLink>
          <nav className="flex flex-wrap gap-1">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to}
                className={({ isActive }) => `rounded-full px-3 py-1.5 text-sm ${isActive ? "bg-ink font-medium text-white" : n.roles.includes(role) ? "text-slate-800 hover:bg-slate-100" : "text-slate-500 hover:bg-slate-100"}`}>
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <label className="text-xs text-slate-500" htmlFor="role">Viewing as</label>
            <select id="role" value={role} onChange={(e) => switchRole(e.target.value as Role)}
              className="rounded-full border border-slate-300 bg-white px-3 py-1 text-sm">
              {(Object.keys(ROLES) as Role[]).map((r) => (
                <option key={r} value={r}>{ROLES[r].person} · {ROLES[r].title}</option>
              ))}
            </select>
            <button className="btn-secondary py-1" onClick={() => setPhoneOpen((o) => !o)} aria-pressed={phoneOpen}>
              Patient phone
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <Routes>
          <Route path="/capture" element={<Capture />} />
          <Route path="/worklist" element={<Worklist />} />
          <Route path="/case/:id" element={<CaseReview />} />
          <Route path="/report/:id" element={<Report />} />
          <Route path="/referrals" element={<Referrals />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/integration" element={<Integration />} />
        </Routes>
      </main>
      {phoneOpen && <PhonePanel onClose={() => setPhoneOpen(false)} />}
    </div>
    </SwitchRole.Provider>
  );
}
