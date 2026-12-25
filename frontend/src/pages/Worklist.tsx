import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, waited, type Summary, years } from "../api";
import { AiTag, Empty, ErrorNote, PageHeader, useApi } from "../components/ui";

type WL = { tabs: Record<"urgent" | "review" | "normal", Summary[]>; counts: Record<string, number> };
const TABS = [
  { key: "urgent", label: "Urgent", hint: "Sight-threatening signs, or the AI is confident the patient needs a referral. Read these first." },
  { key: "review", label: "Needs review", hint: "The AI is unsure, found moderate changes, or could not grade a photo." },
  { key: "normal", label: "Confident normal", hint: "The AI is confident there is nothing to refer. Check the photos and click any you want to leave out." },
] as const;
const EYES = [["R", "Right eye"], ["L", "Left eye"]] as const;

function verdict(s: Summary, eye: "L" | "R") {
  const e = s.eyes[eye];
  return !e ? "No photo" : e.gradable ? e.grade_name : "Ungradable";
}

function Photo({ s, eye, className }: { s: Summary; eye: "L" | "R"; className: string }) {
  const e = s.eyes[eye];
  return (
    <span className={`block aspect-square overflow-hidden rounded-full bg-ink ${className}`}>
      {e && <img src={`/api/images/${e.image_id}/file`} alt={eye === "R" ? "Right eye" : "Left eye"} className="h-full w-full scale-[1.02] object-cover" />}
    </span>
  );
}

/** Both eyes of the row under the pointer, so the doctor sees the photos before opening the case. */
function Preview({ s }: { s: Summary }) {
  return (
    <aside className="sticky top-20 hidden rounded-[1.75rem] bg-ink p-6 text-white lg:block" aria-label={`Preview of ${s.patient.name}`}>
      <p className="text-2xl font-light tracking-tight">{s.patient.name}</p>
      <p className="text-sm text-slate-300">
        {s.patient.age} {s.patient.sex} · diabetes for {years(s.patient.diabetes_years)}{s.patient.hba1c && ` · HbA1c ${s.patient.hba1c}%`}
      </p>
      <div key={s.id} className="rise mt-5 grid grid-cols-2 gap-4">
        {EYES.map(([eye, name]) => (
          <div key={eye}>
            <Photo s={s} eye={eye} className="w-full" />
            <p className="mt-3 text-sm text-slate-300">{name}</p>
            <p className="text-lg font-light leading-tight">{verdict(s, eye)}</p>
            {s.eyes[eye]?.gradable && <p className="text-sm text-slate-300">{Math.round(s.eyes[eye]!.confidence * 100)}% confident</p>}
          </div>
        ))}
      </div>
      <div className="mt-5 flex items-center justify-between">
        <AiTag />
        <Link className="btn bg-lime text-ink hover:bg-[#d6f778]" to={`/case/${s.id}`}>Open case</Link>
      </div>
    </aside>
  );
}

function Rows({ rows }: { rows: Summary[] }) {
  const [shown, setShown] = useState(rows[0].id);
  const navigate = useNavigate();
  const current = rows.find((s) => s.id === shown) ?? rows[0];
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[1fr_400px]">
      <div className="card overflow-x-auto">
        <table className="w-full">
          <thead className="text-left text-sm text-slate-600">
            <tr>
              <th className="px-5 py-3 font-medium">Patient</th>
              <th className="px-3 py-3 font-medium">Right eye</th>
              <th className="px-3 py-3 font-medium">Left eye</th>
              <th className="px-3 py-3 font-medium">Waiting</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} onMouseEnter={() => setShown(s.id)} onFocus={() => setShown(s.id)} onClick={() => navigate(`/case/${s.id}`)}
                className={`cursor-pointer border-t border-slate-200 ${s.id === current.id ? "lg:bg-brand-50" : ""}`}>
                <th scope="row" className="px-5 py-3.5 text-left font-normal">
                  <Link to={`/case/${s.id}`} onClick={(e) => e.stopPropagation()} className="text-lg font-medium">{s.patient.name}</Link>
                  <span className="block text-sm text-slate-600">{s.patient.mrn} · {s.patient.age} {s.patient.sex}</span>
                </th>
                <td className="px-3 py-3.5">{verdict(s, "R")}</td>
                <td className="px-3 py-3.5">{verdict(s, "L")}</td>
                <td className="whitespace-nowrap px-3 py-3.5 tabular-nums text-slate-600">{waited(s.waiting_minutes)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Preview s={current} />
    </div>
  );
}

/** Confident normals as photo cards. All are selected; a click leaves one out, and it stays on the list to open alone. */
function Normals({ rows, onSign }: { rows: Summary[]; onSign: (ids: number[]) => Promise<void> }) {
  const [out, setOut] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const ids = rows.map((r) => r.id).filter((id) => !out.includes(id));
  return (
    <>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {rows.map((s) => {
          const on = !out.includes(s.id);
          return (
            <li key={s.id} style={{ viewTransitionName: `case-${s.id}` }} className={`rounded-2xl border-2 bg-white ${on ? "border-brand-700" : "border-slate-200"}`}>
              <button aria-pressed={on} disabled={busy} onClick={() => setOut(on ? [...out, s.id] : out.filter((x) => x !== s.id))} className="block w-full p-4 text-left">
                <span className={`grid grid-cols-2 gap-3 transition ${on ? "" : "opacity-50"}`}>
                  <Photo s={s} eye="R" className="w-full" /><Photo s={s} eye="L" className="w-full" />
                </span>
                <span className="mt-3 block font-medium">{s.patient.name}</span>
                <span className="block text-sm text-slate-600">{s.patient.age} {s.patient.sex} · diabetes for {years(s.patient.diabetes_years)}</span>
              </button>
              <p className="flex items-center justify-between px-4 pb-3 text-sm">
                <span className={on ? "font-medium text-brand-700" : "text-slate-600"}>{on ? "Selected" : "Left out"}</span>
                <Link className="underline underline-offset-4" to={`/case/${s.id}`} aria-label={`Open ${s.patient.name}`}>Open</Link>
              </p>
            </li>
          );
        })}
      </ul>
      <div className="sticky bottom-4 mt-5 flex flex-wrap items-center justify-between gap-3 rounded-full bg-ink py-2.5 pl-6 pr-2.5 text-white">
        <span>{ids.length} of {rows.length} selected</span>
        <button className="btn bg-lime text-ink hover:bg-[#d6f778]" disabled={busy || ids.length === 0}
          onClick={async () => { setBusy(true); try { await onSign(ids); } finally { setBusy(false); } }}>
          Sign {ids.length || ""} as no referable DR
        </button>
      </div>
    </>
  );
}

export default function Worklist() {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("urgent");
  const [wl, error, , reloadGliding] = useApi(() => api.get<WL>("/api/worklist"));
  const [msg, setMsg] = useState<string | null>(null);
  const rows = wl?.tabs[tab] ?? [];

  async function batchSign(ids: number[]) {
    try {
      const r = await api.post<{ signed: number[] }>("/api/worklist/batch-sign", { screening_ids: ids });
      setMsg(`Signed ${r.signed.length} normal reports. These patients come back for screening in 12 months.`);
      await reloadGliding();
    } catch (e) {
      setMsg((e as Error).message);
    }
  }

  return (
    <div>
      <PageHeader title="Reading worklist" subtitle="Most urgent first, then longest wait. Every result needs your signature." />
      <ErrorNote error={error} />
      {msg && <div role="status" className="rise mb-4 rounded-2xl bg-ink px-5 py-3 text-white">{msg}</div>}
      <div className="mb-3 flex flex-wrap gap-2" role="tablist">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={`min-h-11 rounded-full px-5 ${tab === t.key ? "bg-ink text-white" : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"}`}>
            {t.label} <span className="ml-1 tabular-nums">{wl?.counts[t.key] ?? 0}</span>
          </button>
        ))}
      </div>
      <p className="mb-4 text-sm text-slate-600">{TABS.find((t) => t.key === tab)!.hint}</p>
      {!wl ? null : rows.length === 0 ? <Empty>Nothing is waiting here.</Empty>
        : tab === "normal" ? <Normals rows={rows} onSign={batchSign} /> : <Rows key={tab} rows={rows} />}
    </div>
  );
}
