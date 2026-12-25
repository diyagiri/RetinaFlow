import { useContext, useEffect, useMemo, useState, type PointerEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, fmtDate, GRADES, referralUrgency, URGENCY_LABEL, type Case, type ImageRow, type Summary, years } from "../api";
import { AiTag, CategoryBadge, ErrorNote, ProbBar, QualityBadge, UrgencyPill, useApi } from "../components/ui";
import { SwitchRole } from "../role";

const eyeName = (eye: "L" | "R") => (eye === "R" ? "Right eye" : "Left eye");

/** The photo, with the AI heatmap revealed left of the line. `wipe` is shared, so both eyes move together. */
function EyePanel({ img, eye, wipe, onWipe }: { img?: ImageRow; eye: "L" | "R"; wipe: number; onWipe: (v: number) => void }) {
  const [zoom, setZoom] = useState(false);
  if (!img) return <div className="card flex aspect-square items-center justify-center text-sm text-slate-600">No {eyeName(eye).toLowerCase()} photo</div>;
  const follow = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    onWipe(Math.round(Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) * 100));
  };
  const layers = (
    <>
      <img src={img.url} alt={`${eyeName(eye)} photo`} draggable={false} className="absolute inset-0 h-full w-full object-contain" />
      <img src={img.heatmap_url} alt="" draggable={false} className="absolute inset-0 h-full w-full object-contain" style={{ clipPath: `inset(0 ${100 - wipe}% 0 0)` }} />
      {wipe > 0 && wipe < 100 && <span className="wipe-line absolute inset-y-0 w-0.5 -translate-x-1/2 bg-lime" style={{ left: `${wipe}%` }} />}
    </>
  );
  return (
    <section aria-label={eyeName(eye)}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="font-medium">{eyeName(eye)}</h2>
        <div className="flex items-center gap-3">
          <QualityBadge label={img.quality_label} />
          <button className="min-h-8 text-sm underline underline-offset-4" onClick={() => setZoom(true)} aria-label={`Enlarge ${eyeName(eye).toLowerCase()}`}>Enlarge</button>
        </div>
      </div>
      <div className="relative aspect-square cursor-ew-resize touch-pan-y select-none overflow-hidden rounded-2xl bg-black"
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); follow(e); }}
        onPointerMove={(e) => e.buttons === 1 && follow(e)}>
        {layers}
      </div>
      {zoom && (
        <div role="dialog" aria-label={`${eyeName(eye)}, enlarged`} className="fixed inset-0 z-40 flex items-center justify-center bg-black/90 p-6"
          onClick={() => setZoom(false)} onKeyDown={(e) => e.key === "Escape" && setZoom(false)}>
          <div className="relative aspect-square h-full max-w-full">{layers}</div>
          <button autoFocus className="btn-secondary absolute right-6 top-6">Close</button>
        </div>
      )}
    </section>
  );
}

function AiFindings({ img }: { img?: ImageRow }) {
  if (!img) return <div />;
  const ai = img.ai;
  return (
    <div className="card p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xl font-light">{ai.quality.gradable ? ai.grade_name : "Not gradable"}</span><AiTag />
      </div>
      {ai.quality.gradable && (
        <>
          <ProbBar probs={ai.grade_probs} labels={GRADES} />
          <dl className="mt-4 grid grid-cols-3 gap-2 text-sm">
            <div><dt className="text-slate-600">Referable</dt><dd className="text-xl font-light">{Math.round(ai.p_referable * 100)}%</dd></div>
            <div><dt className="text-slate-600">Macular edema</dt><dd className="text-xl font-light">{["None", "Possible", "Likely"][ai.dme_risk]}</dd></div>
            <div><dt className="text-slate-600">Confidence</dt><dd className="text-xl font-light">{Math.round(ai.confidence * 100)}%{ai.uncertain && ", unsure"}</dd></div>
          </dl>
        </>
      )}
    </div>
  );
}

/** What one signature set off, ticked off one after another. */
function Signed({ c }: { c: Case }) {
  const switchRole = useContext(SwitchRole);
  const [next, setNext] = useState<{ id: number; label: string } | null>(null);
  useEffect(() => {
    api.get<{ tabs: Record<"urgent" | "review", Summary[]> }>("/api/worklist").then(({ tabs }) => {
      if (tabs.urgent[0]) setNext({ id: tabs.urgent[0].id, label: "Next urgent case" });
      else if (tabs.review[0]) setNext({ id: tabs.review[0].id, label: "Next case to review" });
    }).catch(() => {});
  }, []);
  const s = c.signed!;
  const steps = [
    { name: "Report", text: "PDF ready to print" },
    { name: "Patient message", text: "Shown on the demo phone" },
    c.referral ? { name: "Referral", text: `On Anil's board: ${s.referral_label.toLowerCase()}` } : { name: "Rescreening", text: "No referral needed. Back in 12 months" },
    { name: "Hospital record", text: "Logged as a FHIR message" },
  ];
  return (
    <div>
      <p className="text-sm text-slate-600">{c.patient.mrn} · signed by {s.by}</p>
      <h1 className="text-5xl font-light tracking-tight">Signed: {c.patient.name}</h1>
      <ol className="mt-8 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {steps.map((x, i) => (
          <li key={x.name} className="card rise flex min-h-48 flex-col p-5" style={{ animationDelay: `${i * 0.25}s` }}>
            <svg viewBox="0 0 34 34" className="h-10 w-10" aria-hidden="true">
              <circle cx="17" cy="17" r="17" className="fill-ink" />
              <path d="M10 17.5l5 5 9-10" fill="none" strokeWidth="2.4" className="tick stroke-lime" style={{ animationDelay: `${i * 0.25 + 0.25}s` }} />
            </svg>
            <p className="mt-auto text-xl font-light">{x.name}</p>
            <p className="text-sm text-slate-600">{x.text}</p>
          </li>
        ))}
      </ol>
      <div className="mt-8 flex flex-wrap gap-3">
        <Link className="btn min-h-12 bg-lime px-6 text-base text-ink hover:bg-[#d6f778]" to={next ? `/case/${next.id}` : "/worklist"}>{next?.label ?? "Back to worklist"}</Link>
        {c.referral && <button className="btn-secondary min-h-12 px-6 text-base" onClick={() => switchRole("coordinator")}>Follow the referral as Anil</button>}
        <Link className="btn-secondary min-h-12 px-6 text-base" to={`/report/${c.id}`}>Open the report</Link>
      </div>
    </div>
  );
}

export default function CaseReview() {
  const { id } = useParams();
  return <CaseScreen key={id} id={id!} />;
}

function CaseScreen({ id }: { id: string }) {
  const [justSigned, setJustSigned] = useState<Case | null>(null);
  const [wipe, setWipe] = useState(50);
  const [c, error, reload] = useApi(() => api.get<Case>(`/api/screenings/${id}`), [id]);
  const [right, setRight] = useState<number | null>(null);
  const [left, setLeft] = useState<number | null>(null);
  const [dme, setDme] = useState(false);
  const [ungradable, setUngradable] = useState(false);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (c?.prefilled) {
      setRight(c.prefilled.final_grade_right);
      setLeft(c.prefilled.final_grade_left);
      setDme(c.prefilled.final_dme);
      setUngradable(c.prefilled.final_ungradable);
    }
  }, [c]);

  const changed = !!c?.prefilled && (right !== c.prefilled.final_grade_right || left !== c.prefilled.final_grade_left
    || dme !== c.prefilled.final_dme || ungradable !== c.prefilled.final_ungradable);
  const worst = useMemo(() => {
    const g = [right, left].filter((x): x is number => x !== null);
    return g.length ? Math.max(...g) : null;
  }, [right, left]);
  const urgency = referralUrgency(worst, dme, ungradable || worst === null);

  if (error) return <ErrorNote error={error} />;
  if (justSigned) return <Signed c={justSigned} />;
  if (!c) return <p className="text-sm text-slate-500">Loading…</p>;
  const img = (e: "L" | "R") => c.images.find((i) => i.eye === e && i.accepted);

  async function sign() {
    setBusy(true);
    setErr(null);
    try {
      setJustSigned(await api.post<Case>(`/api/screenings/${c!.id}/sign`, changed
        ? { agree: false, final_grade_right: right, final_grade_left: left, final_dme: dme, final_ungradable: ungradable, override_reason: reason, note }
        : { agree: true, note }));
      scrollTo(0, 0);
    } catch (e) {
      setErr((e as Error).message);
      reload();
    } finally {
      setBusy(false);
    }
  }

  const gradeSelect = (value: number | null, set: (v: number | null) => void, suggested: number | null | undefined, label: string) => (
    <label className="block text-sm">
      <span className="label">{label}</span>
      {c.prefilled && value !== suggested && (
        <span className="rise mt-1 block text-slate-600">AI said <s>{suggested === null || suggested === undefined ? "ungradable" : `${suggested} · ${GRADES[suggested]}`}</s></span>
      )}
      <select value={value ?? ""} onChange={(e) => set(e.target.value === "" ? null : Number(e.target.value))}
        className="mt-1 w-full rounded-xl border border-slate-400 bg-white px-3 py-2">
        <option value="">Ungradable / no photo</option>
        {GRADES.map((g, i) => <option key={g} value={i}>{i} · {g}</option>)}
      </select>
    </label>
  );

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/worklist" className="text-sm text-brand-700 hover:underline">← Worklist</Link>
          <h1 className="text-4xl font-light tracking-tight">{c.patient.name}</h1>
          <p className="text-sm text-slate-600">
            {c.patient.mrn} · {c.patient.age} years · {c.patient.sex} · Type 2 diabetes {years(c.patient.diabetes_years)}
            {c.patient.hba1c && ` · HbA1c ${c.patient.hba1c}%`} · photographed {fmtDate(c.captured_at, true)}
          </p>
        </div>
        <CategoryBadge cat={c.ai_category} />
      </div>

      <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
        <div className="min-w-0">
          <div className="grid gap-4 sm:grid-cols-2">
            <EyePanel img={img("R")} eye="R" wipe={wipe} onWipe={setWipe} />
            <EyePanel img={img("L")} eye="L" wipe={wipe} onWipe={setWipe} />
          </div>
          <label className="mt-4 block" htmlFor="wipe">Drag across a photo to see where the AI looked, in both eyes</label>
          <input id="wipe" type="range" min={0} max={100} value={wipe} onChange={(e) => setWipe(Number(e.target.value))}
            aria-valuetext={`Heatmap covers ${wipe}% of each photo`} className="h-8 w-full accent-brand-700" />
          <p className="mb-4 text-sm text-slate-600">
            {c.images[0]?.ai.mode === "demo" ? "Demo heatmap: it marks dark and bright spots by local contrast. It is not a model explanation."
              : "The heatmap shows which areas pushed the model towards a referral."}
          </p>
          <div className="grid gap-4 sm:grid-cols-2"><AiFindings img={img("R")} /><AiFindings img={img("L")} /></div>
        </div>

        <aside className="card h-fit p-5 lg:sticky lg:top-20">
          {c.signed ? (
            <div className="space-y-2 text-sm">
              <p className="font-semibold">Signed by {c.signed.by}, {fmtDate(c.signed.at, true)}</p>
              <p>Follow-up: <UrgencyPill u={c.signed.referral_urgency} /></p>
              <Link className="btn-primary" to={`/report/${c.id}`}>Open patient report</Link>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-2xl font-light">Report</h2>
                <span className="text-xs text-slate-500">{changed ? "Edited by you" : <>Pre-filled from <AiTag /></>}</span>
              </div>
              {gradeSelect(right, setRight, c.prefilled?.final_grade_right, "Right eye grade")}
              {gradeSelect(left, setLeft, c.prefilled?.final_grade_left, "Left eye grade")}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={dme} onChange={(e) => setDme(e.target.checked)} /> Macular edema suspected</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={ungradable} onChange={(e) => setUngradable(e.target.checked)} /> Photos ungradable: refer for eye exam</label>
              <div className="rounded-lg bg-slate-50 p-3 text-sm">
                <span className="label">Follow-up</span>
                <div className="mt-1 flex items-center gap-2"><span key={urgency} className="rise flex items-center gap-2"><UrgencyPill u={urgency} /> {URGENCY_LABEL[urgency]}</span></div>
              </div>
              {changed && (
                <label className="rise block text-sm">
                  <span className="font-medium">Why did you change it? Needed to sign</span>
                  <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2}
                    className="mt-1 w-full rounded-xl border border-slate-400 bg-white px-3 py-2" placeholder="e.g. haemorrhages in the inferior arcade" />
                </label>
              )}
              <label className="block text-sm">
                <span className="label">Note (optional)</span>
                <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} className="mt-1 w-full rounded-xl border border-slate-400 bg-white px-3 py-2" />
              </label>
              <ErrorNote error={err} />
              <button className="btn-primary w-full" disabled={busy || (changed && !reason.trim())} onClick={sign}>
                {changed ? "Sign with my changes" : "Agree and sign"}
              </button>
              <p className="text-xs text-slate-500">Signing creates the patient report, a referral if needed, the SMS to the patient and a FHIR report to the hospital record.</p>
            </div>
          )}
          {c.previous.length > 0 && (
            <div className="mt-4 border-t border-slate-100 pt-3 text-sm">
              <p className="label mb-1">Previous screenings</p>
              {c.previous.map((p) => <p key={p.id}>{fmtDate(p.signed_at)}: {p.worst_grade === null ? "ungradable" : GRADES[p.worst_grade]}</p>)}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
