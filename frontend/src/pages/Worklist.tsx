import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, waited, type Summary } from "../api";
import { AiTag, CategoryBadge, Empty, ErrorNote, PageHeader, useApi } from "../components/ui";

type WL = { tabs: Record<"urgent" | "review" | "normal", Summary[]>; counts: Record<string, number> };
const TABS = [
  { key: "urgent", label: "Urgent", hint: "Sight-threatening signs or high AI confidence of referable disease. Read these first." },
  { key: "review", label: "Needs review", hint: "AI unsure, moderate findings, or a photo that could not be graded." },
  { key: "normal", label: "Confident normal", hint: "AI is confident there is no referable disease. Check the thumbnails and sign as a batch." },
] as const;

function EyeCell({ s, eye }: { s: Summary; eye: "L" | "R" }) {
  const e = s.eyes[eye];
  if (!e) return <span className="text-slate-400">no photo</span>;
  if (!e.gradable) return <span className="text-slate-600">Ungradable</span>;
  return (
    <span>
      <span className="font-medium">{e.grade_name}</span>
      <span className="ml-1 text-xs text-slate-500">{Math.round(e.confidence * 100)}%</span>
    </span>
  );
}

export default function Worklist() {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("urgent");
  const [wl, error, reload] = useApi(() => api.get<WL>("/api/worklist"));
  const [picked, setPicked] = useState<number[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const navigate = useNavigate();
  const rows = wl?.tabs[tab] ?? [];

  async function batchSign() {
    const r = await api.post<{ signed: number[] }>("/api/worklist/batch-sign", { screening_ids: picked });
    setMsg(`Signed ${r.signed.length} confident-normal reports. Patients will be recalled in 12 months.`);
    setPicked([]);
    reload();
  }

  return (
    <div>
      <PageHeader title="Reading worklist" subtitle="Sorted by AI urgency, then waiting time. Every result needs your sign-off." />
      <ErrorNote error={error} />
      {msg && <div className="mb-3 rounded-lg bg-green-50 px-3 py-2 text-sm text-green-800 ring-1 ring-green-200">{msg}</div>}
      <div className="mb-3 flex flex-wrap gap-2" role="tablist">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => { setTab(t.key); setPicked([]); }}
            className={`rounded-lg px-4 py-2 text-sm font-medium ring-1 ${tab === t.key ? "bg-slate-900 text-white ring-slate-900" : "bg-white text-slate-700 ring-slate-200 hover:bg-slate-50"}`}>
            {t.label} <span className="ml-1 rounded-full bg-white/20 px-1.5 tabular-nums">{wl?.counts[t.key] ?? 0}</span>
          </button>
        ))}
      </div>
      <p className="mb-3 text-sm text-slate-600">{TABS.find((t) => t.key === tab)!.hint}</p>

      {tab === "normal" && rows.length > 0 && (
        <div className="mb-3 flex items-center gap-3">
          <button className="btn-secondary" onClick={() => setPicked(picked.length === rows.length ? [] : rows.map((r) => r.id))}>
            {picked.length === rows.length ? "Clear selection" : "Select all"}
          </button>
          <button className="btn-primary" disabled={picked.length === 0} onClick={batchSign}>
            Sign {picked.length || ""} as no referable DR
          </button>
        </div>
      )}

      {rows.length === 0 ? <Empty>Nothing waiting in this tab.</Empty> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                {tab === "normal" && <th className="w-10 px-3 py-2" />}
                {tab === "normal" && <th className="px-3 py-2">Photos</th>}
                <th className="px-3 py-2">Patient</th>
                <th className="px-3 py-2">Right eye <AiTag /></th>
                <th className="px-3 py-2">Left eye</th>
                <th className="px-3 py-2">Triage</th>
                <th className="px-3 py-2">Waiting</th>
                <th />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((s) => (
                <tr key={s.id} className="hover:bg-slate-50">
                  {tab === "normal" && (
                    <td className="px-3 py-2">
                      <input type="checkbox" aria-label={`Select ${s.patient.name}`} checked={picked.includes(s.id)}
                        onChange={(e) => setPicked(e.target.checked ? [...picked, s.id] : picked.filter((x) => x !== s.id))} />
                    </td>
                  )}
                  {tab === "normal" && (
                    <td className="px-3 py-2">
                      <div className="flex gap-1">
                        {(["R", "L"] as const).map((e) => s.eyes[e] && (
                          <img key={e} src={`/api/images/${s.eyes[e]!.image_id}/file`} alt={`${e} eye`} className="h-12 w-12 rounded object-cover" />
                        ))}
                      </div>
                    </td>
                  )}
                  <td className="px-3 py-2">
                    <div className="font-medium">{s.patient.name}</div>
                    <div className="text-xs text-slate-500">{s.patient.mrn} · {s.patient.age} {s.patient.sex} · DM {s.patient.diabetes_years} y</div>
                  </td>
                  <td className="px-3 py-2"><EyeCell s={s} eye="R" /></td>
                  <td className="px-3 py-2"><EyeCell s={s} eye="L" /></td>
                  <td className="px-3 py-2"><CategoryBadge cat={s.ai_category} /></td>
                  <td className="px-3 py-2 tabular-nums text-slate-600">{waited(s.waiting_minutes)}</td>
                  <td className="px-3 py-2 text-right">
                    <button className="btn-secondary py-1" onClick={() => navigate(`/case/${s.id}`)}>Open</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
