import { useContext, useRef, useState } from "react";
import { api, waited, type Case, type Category, type ImageRow, type Patient, years } from "../api";
import { Empty, ErrorNote, PageHeader, useApi } from "../components/ui";
import { glide } from "../glide";
import { SwitchRole } from "../role";

type Today = { pending: Case[]; sent_today: number };

const ADVICE: Record<string, string> = {
  "Retake: blurred": "Ask the patient to keep still and refocus, then retake.",
  "Retake: too dark": "Dilate the pupil or dim the room, then retake.",
  "Retake: overexposed": "Lower the flash intensity, then retake.",
  "Retake: poor field": "Centre the macula in the frame, then retake.",
  "Retake: low quality (AI)": "The AI cannot grade this photo reliably. Retake once more.",
  "Possible cataract": "A retake will not help. Send for grading; the patient will be referred for an eye exam.",
};

const RING_MS = 900;
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const latest = (c: Case, eye: "L" | "R") => c.images.find((i) => i.eye === eye && i.accepted);
/** Dr. Rao can use it: a good photo, or a cataract that no retake will fix. */
const usable = (i?: ImageRow) => !!i && (i.quality_label === "Good" || i.quality_label.startsWith("Possible cataract"));

function EyeSlot({ c, eye, onChange }: { c: Case; eye: "L" | "R"; onChange: () => void }) {
  const saved = latest(c, eye);
  const attempts = c.images.filter((i) => i.eye === eye).length;
  const input = useRef<HTMLInputElement>(null);
  const [phase, setPhase] = useState<"idle" | "sending" | "ring">("idle");
  const [fresh, setFresh] = useState<ImageRow | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const img = fresh ?? saved;
  const busy = phase !== "idle";
  const good = !busy && img?.quality_label === "Good";
  const name = eye === "R" ? "Right eye" : "Left eye";

  async function run(p: Promise<ImageRow>) {
    setPhase("sending");
    setErr(null);
    try {
      setFresh(await p);
      setPhase("ring");
      await wait(RING_MS);
      onChange();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setPhase("idle");
    }
  }

  function upload(file: File) {
    const fd = new FormData();
    fd.append("eye", eye);
    fd.append("file", file);
    run(api.post<ImageRow>(`/api/screenings/${c.id}/images`, fd));
  }

  const sample = (kind: "good" | "poor") => run(api.post(`/api/screenings/${c.id}/sample-photo?eye=${eye}&kind=${kind}`));

  return (
    <section aria-label={name} className="flex min-w-0 flex-col rounded-2xl bg-mist p-5">
      <h3 className="font-medium">{name}</h3>
      <div className="relative mx-auto my-4 aspect-square w-full max-w-[320px]">
        <div className="absolute inset-[3%] overflow-hidden rounded-full bg-ink">
          {img ? (
            <img src={img.url} alt={`${name} photo`}
              className={`h-full w-full scale-[1.02] object-cover ${busy ? "opacity-70 blur-md" : "blur-0 transition duration-200"}`} />
          ) : (
            <p className="flex h-full items-center justify-center text-sm text-slate-300">{busy ? "" : "No photo yet"}</p>
          )}
        </div>
        <svg viewBox="0 0 100 100" className="absolute inset-0 -rotate-90" aria-hidden="true">
          <circle cx="50" cy="50" r="49" fill="none" pathLength="100" strokeWidth="1.4"
            className={phase === "sending" ? "ring-wait stroke-brand-600" : phase === "ring" ? "ring-close stroke-brand-600"
              : !img ? "stroke-slate-300" : good ? "stroke-green-600" : "stroke-red-600"} />
        </svg>
      </div>
      <div className="min-h-[68px]" aria-live="polite">
        {busy ? <p className="text-lg font-light">Checking the photo</p> : img ? (
          <div className="rise" key={img.id}>
            <p className="text-2xl font-light tracking-tight">{img.quality_label}</p>
            <p className="text-sm text-slate-700">
              {good ? (attempts > 1 ? `${attempts} photos taken, latest used` : "Sharp enough to grade") : ADVICE[img.quality_label] ?? "Retake the photo."}
            </p>
          </div>
        ) : <p className="text-sm text-slate-600">Waiting for a photo</p>}
      </div>
      <ErrorNote error={err} />
      <input ref={input} type="file" accept="image/*" capture="environment" className="hidden" aria-label={`${name} photo file`}
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} />
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <button className={usable(img) ? "btn-secondary" : "btn-primary"} disabled={busy} onClick={() => input.current?.click()}>
          {img ? "Retake" : "Take or upload photo"}
        </button>
        <span className="text-sm text-slate-600">
          Demo:{" "}
          <button className="min-h-8 underline underline-offset-4 hover:text-ink disabled:opacity-50" disabled={busy} onClick={() => sample("good")}>good photo</button>{" or "}
          <button className="min-h-8 underline underline-offset-4 hover:text-ink disabled:opacity-50" disabled={busy} onClick={() => sample("poor")}>poor photo</button>
        </span>
      </div>
    </section>
  );
}

const CATEGORY_WORDS: Record<Category, string> = { urgent: "marked urgent", review: "marked for review", normal: "marked confident normal", ungradable: "marked ungradable" };

/** One patient on the list. Opening the row turns it into the two-eye photo screen, with the name staying in place. */
function PatientRow({ c, open, next, busy, onOpen, onSend, onChange }: {
  c: Case; open: boolean; next: boolean; busy: boolean; onOpen: () => void; onSend: () => void; onChange: () => void;
}) {
  const photos = c.images.filter((i) => i.accepted);
  const ready = photos.some(usable);
  const tried = c.images.length > 1 && photos.length > 0;
  const blue = next && !open;
  return (
    <li style={{ viewTransitionName: `patient-${c.id}` }}
      className={`overflow-hidden rounded-2xl ${blue ? "bg-brand-700 text-white" : "border border-slate-200 bg-white"}`}>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-3">
        <button onClick={onOpen} aria-expanded={open} className="flex min-h-11 min-w-0 flex-1 flex-wrap items-center gap-x-6 gap-y-0.5 text-left">
          <span className={open ? "text-2xl font-light tracking-tight" : "text-lg font-medium"}>{c.patient.name}</span>
          <span className={`text-sm ${blue ? "text-white" : "text-slate-600"}`}>
            {c.patient.mrn} · {c.patient.age} {c.patient.sex}
            {open && ` · Type 2 diabetes for ${years(c.patient.diabetes_years)}`}
            {open && c.patient.hba1c && ` · HbA1c ${c.patient.hba1c}%`}
          </span>
          {!open && (
            <span className={`text-sm sm:ml-auto ${blue ? "text-white" : "text-slate-600"}`}>
              {c.source === "order" ? "Hospital order" : "Walk-in"} · waiting {waited(c.waiting_minutes)}{photos.length > 0 && ` · ${photos.length} of 2 photos`}
            </span>
          )}
        </button>
        {open ? (
          <button className={ready || !tried ? "btn-primary" : "btn-secondary"} disabled={busy || !(ready || tried)} onClick={onSend}>
            {ready || !tried ? "Send to Dr. Rao" : "Send without a good photo"}
          </button>
        ) : (
          <button className={blue ? "btn bg-lime text-ink hover:bg-[#d6f778]" : "btn-secondary"} onClick={onOpen}>Start photos</button>
        )}
      </div>
      {open && (
        <div className="grid gap-4 px-5 pb-5 md:grid-cols-2">
          <EyeSlot c={c} eye="R" onChange={onChange} />
          <EyeSlot c={c} eye="L" onChange={onChange} />
        </div>
      )}
    </li>
  );
}

export default function Capture() {
  const [today, error, reload, reloadGliding] = useApi(() => api.get<Today>("/api/capture/today"));
  const [open, setOpen] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<Patient[]>([]);
  const [msg, setMsg] = useState<{ text: string; sent: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const switchRole = useContext(SwitchRole);
  const pending = today?.pending ?? [];

  async function send(c: Case) {
    setBusy(true);
    try {
      const r = await api.post<Case>(`/api/screenings/${c.id}/submit`);
      setMsg({ text: `${r.patient.name} is on Dr. Rao's worklist, ${CATEGORY_WORDS[r.ai_category ?? "review"]}.`, sent: true });
      await reloadGliding();
      setOpen(null);
      scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setMsg({ text: (e as Error).message, sent: false });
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
    await reloadGliding();
    setOpen(c.id);
  }

  async function camera() {
    setBusy(true);
    try {
      const r = await api.post<{ sent: number }>("/api/integration/replay-camera?n=3");
      setMsg({ text: `The camera simulator sent photos for ${r.sent} patients as DICOM. They are on Dr. Rao's worklist.`, sent: true });
      await reloadGliding();
    } catch (e) {
      setMsg({ text: (e as Error).message, sent: false });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader title="Today's screening list" subtitle={`${pending.length} waiting for photos · ${today?.sent_today ?? 0} sent to Dr. Rao today`}>
        <div className="relative">
          <input value={search} onChange={(e) => findPatient(e.target.value)} placeholder="Add a walk-in: name or MRN" aria-label="Add a walk-in patient by name or MRN"
            className="w-64 rounded-full border border-slate-300 bg-white px-4 py-2 text-sm" />
          {results.length > 0 && (
            <div className="absolute inset-x-0 top-full z-10 mt-1 rounded-2xl border border-slate-200 bg-white p-2 shadow-lg">
              {results.map((p) => (
                <button key={p.id} onClick={() => walkIn(p)} className="block w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-slate-100">
                  {p.name} <span className="text-slate-500">{p.mrn}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <button className="btn-secondary" onClick={camera} disabled={busy}>Simulate fundus camera (DICOM)</button>
      </PageHeader>
      <ErrorNote error={error} />
      {msg && (
        <div role="status" key={msg.text} className="rise mb-3 flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-ink px-5 py-3 text-white">
          {msg.text}
          {msg.sent && <button className="btn bg-lime text-ink hover:bg-[#d6f778]" onClick={() => switchRole("doctor")}>See it as Dr. Rao</button>}
        </div>
      )}
      {today && pending.length === 0 && <Empty>Everyone on today's list has been photographed.</Empty>}
      <ul className="space-y-2.5">
        {pending.map((c, i) => (
          <PatientRow key={c.id} c={c} open={open === c.id} next={i === 0} busy={busy}
            onOpen={() => glide(() => setOpen(open === c.id ? null : c.id))} onSend={() => send(c)} onChange={reload} />
        ))}
      </ul>
    </div>
  );
}
