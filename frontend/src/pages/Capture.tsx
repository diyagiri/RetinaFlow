import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, waited, type Case, type ImageRow, type Patient } from "../api";
import { CategoryBadge, Empty, ErrorNote, PageHeader, QualityBadge, useApi } from "../components/ui";

type Today = { pending: Case[]; sent_today: number };

const ADVICE: Record<string, string> = {
  "Retake: blurred": "Ask the patient to keep still and refocus, then retake.",
  "Retake: too dark": "Dilate the pupil or dim the room, then retake.",
  "Retake: overexposed": "Lower the flash intensity, then retake.",
  "Retake: poor field": "Centre the macula in the frame, then retake.",
  "Retake: low quality (AI)": "The AI cannot grade this photo reliably. Retake once more.",
  "Possible cataract": "A retake will not help. Send for grading; the patient will be referred for an eye exam.",
};

function EyeSlot({ c, eye, onChange }: { c: Case; eye: "L" | "R"; onChange: () => void }) {
  const img = c.images.find((i) => i.eye === eye && i.accepted);
  const attempts = c.images.filter((i) => i.eye === eye).length;
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function run(p: Promise<ImageRow>) {
    setBusy(true);
    setErr(null);
    try {
      await p;
      onChange();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function upload(file: File) {
    const fd = new FormData();
    fd.append("eye", eye);
    fd.append("file", file);
    run(api.post<ImageRow>(`/api/screenings/${c.id}/images`, fd));
  }

  return (
    <div className="card p-4">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="font-medium">{eye === "R" ? "Right eye" : "Left eye"}</h3>
        {img && <QualityBadge label={img.quality_label} />}
      </div>
      <div className="flex aspect-square items-center justify-center overflow-hidden rounded-lg bg-slate-900">
        {busy ? <p className="text-sm text-slate-300">Checking quality…</p>
          : img ? <img src={img.url} alt={`${eye} eye fundus`} className="h-full w-full object-contain" />
            : <p className="px-6 text-center text-sm text-slate-400">No photo yet</p>}
      </div>
      {img && img.quality_label !== "Good" && (
        <p className="mt-2 rounded-md bg-amber-50 p-2 text-sm text-amber-900">{ADVICE[img.quality_label] ?? "Retake the photo."}</p>
      )}
      <ErrorNote error={err} />
      <div className="mt-3 flex flex-wrap gap-2">
        <input ref={input} type="file" accept="image/*" capture="environment" className="hidden"
          onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        <button className="btn-primary" disabled={busy} onClick={() => input.current?.click()}>
          {img ? "Retake" : "Upload or take photo"}
        </button>
        <button className="btn-secondary" disabled={busy} onClick={() => run(api.post(`/api/screenings/${c.id}/sample-photo?eye=${eye}&kind=good`))}>
          Use sample photo
        </button>
        <button className="btn-secondary" disabled={busy} onClick={() => run(api.post(`/api/screenings/${c.id}/sample-photo?eye=${eye}&kind=poor`))}>
          Sample poor photo
        </button>
      </div>
      {attempts > 1 && <p className="mt-2 text-xs text-slate-500">{attempts} photos taken for this eye; the latest is used.</p>}
    </div>
  );
}

export default function Capture() {
  const [today, error, reload] = useApi(() => api.get<Today>("/api/capture/today"));
  const [selected, setSelected] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<Patient[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const current = today?.pending.find((c) => c.id === selected) ?? today?.pending[0] ?? null;

  async function send() {
    if (!current) return;
    setBusy(true);
    try {
      const r = await api.post<Case>(`/api/screenings/${current.id}/submit`);
      setMsg(`${r.patient.name} sent to grading. AI triage: ${r.ai_category}.`);
      setSelected(null);
      reload();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function findPatient(q: string) {
    setSearch(q);
    setResults(q.length >= 2 ? await api.get<Patient[]>(`/api/patients?q=${encodeURIComponent(q)}`) : []);
  }

  async function walkIn(p: Patient) {
    const c = await api.post<Case>("/api/screenings", { patient_id: p.id });
    setSearch("");
    setResults([]);
    setSelected(c.id);
    reload();
  }

  async function camera() {
    setBusy(true);
    try {
      const r = await api.post<{ sent: number }>("/api/integration/replay-camera?n=3");
      setMsg(`Camera simulator sent ${r.sent} patients' photos as DICOM; they are now on Dr. Rao's worklist.`);
      reload();
    } finally {
      setBusy(false);
    }
  }

  const ready = current && current.images.some((i) => i.accepted);
  return (
    <div>
      <PageHeader title="Today's screening list" subtitle={`Orders from the hospital record system and walk-ins · ${today?.sent_today ?? 0} sent to grading today`}>
        <button className="btn-secondary" onClick={camera} disabled={busy}>Simulate fundus camera (DICOM)</button>
      </PageHeader>
      <ErrorNote error={error} />
      {msg && (
        <div className="mb-4 flex items-center justify-between rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-800 ring-1 ring-brand-100">
          {msg}
          <button className="underline" onClick={() => navigate("/worklist")}>Open worklist</button>
        </div>
      )}
      <div className="grid gap-5 lg:grid-cols-[320px_1fr]">
        <aside className="space-y-3">
          <div className="card p-3">
            <label className="label" htmlFor="walkin">Walk-in patient</label>
            <input id="walkin" value={search} onChange={(e) => findPatient(e.target.value)} placeholder="Search name or MRN"
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm" />
            {results.map((p) => (
              <button key={p.id} onClick={() => walkIn(p)} className="mt-1 block w-full rounded px-2 py-1 text-left text-sm hover:bg-slate-100">
                {p.name} <span className="text-slate-500">{p.mrn}</span>
              </button>
            ))}
          </div>
          <div className="card divide-y divide-slate-100">
            {today?.pending.length === 0 && <div className="p-4"><Empty>Everyone on today's list has been photographed.</Empty></div>}
            {today?.pending.map((c) => (
              <button key={c.id} onClick={() => setSelected(c.id)}
                className={`block w-full px-4 py-3 text-left ${current?.id === c.id ? "bg-brand-50" : "hover:bg-slate-50"}`}>
                <div className="flex items-center justify-between">
                  <span className="font-medium">{c.patient.name}</span>
                  <span className="text-xs text-slate-500">{waited(c.waiting_minutes)}</span>
                </div>
                <div className="text-xs text-slate-500">
                  {c.patient.mrn} · {c.patient.age} {c.patient.sex} · {c.source === "order" ? "EHR order" : "walk-in"}
                  {c.images.filter((i) => i.accepted).length > 0 && ` · ${c.images.filter((i) => i.accepted).length}/2 photos`}
                </div>
              </button>
            ))}
          </div>
        </aside>
        {current ? (
          <section>
            <div className="card mb-4 flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <p className="text-lg font-semibold">{current.patient.name}</p>
                <p className="text-sm text-slate-600">
                  {current.patient.mrn} · {current.patient.age} years · Type 2 diabetes for {current.patient.diabetes_years} years
                  {current.patient.hba1c && ` · HbA1c ${current.patient.hba1c}%`}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {current.ai_category && <CategoryBadge cat={current.ai_category} />}
                <button className="btn-primary" disabled={!ready || busy} onClick={send}>Send to grading</button>
              </div>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <EyeSlot c={current} eye="R" onChange={reload} />
              <EyeSlot c={current} eye="L" onChange={reload} />
            </div>
          </section>
        ) : (
          <Empty>No patient selected.</Empty>
        )}
      </div>
    </div>
  );
}
