import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, fmtDate, GRADES, referralUrgency, URGENCY_LABEL, type Case, type ImageRow } from "../api";
import { AiTag, CategoryBadge, ErrorNote, ProbBar, QualityBadge, UrgencyPill, useApi } from "../components/ui";

function EyePanel({ img, eye }: { img?: ImageRow; eye: "L" | "R" }) {
  const [heat, setHeat] = useState(false);
  const [zoom, setZoom] = useState(false);
  if (!img) return <div className="card flex aspect-square items-center justify-center text-sm text-slate-500">No {eye === "R" ? "right" : "left"} eye photo</div>;
  const ai = img.ai;
  const src = heat ? img.heatmap_url : img.url;
  return (
    <div className="card p-4">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="font-medium">{eye === "R" ? "Right eye" : "Left eye"}</h3>
        <div className="flex items-center gap-2">
          <QualityBadge label={img.quality_label} />
          <label className="flex items-center gap-1 text-xs text-slate-600">
            <input type="checkbox" checked={heat} onChange={(e) => setHeat(e.target.checked)} /> Heatmap
          </label>
        </div>
      </div>
      <button onClick={() => setZoom(true)} className="block w-full overflow-hidden rounded-lg bg-slate-900" aria-label="Zoom image">
        <img src={src} alt={`${eye} eye fundus${heat ? " with AI heatmap" : ""}`} className="aspect-square w-full object-contain" />
      </button>
      {zoom && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/80 p-6" onClick={() => setZoom(false)}>
          <img src={src} alt="" className="max-h-full max-w-full rounded" />
        </div>
      )}
      <div className="mt-3 space-y-2 text-sm">
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-2"><AiTag /> <span className="font-semibold">{ai.quality.gradable ? ai.grade_name : "Not gradable"}</span></span>
          <CategoryBadge cat={ai.category} />
        </div>
        {ai.quality.gradable && (
          <>
            <ProbBar probs={ai.grade_probs} labels={GRADES} />
            <div className="grid grid-cols-3 gap-2 pt-1 text-xs">
              <div className="rounded bg-slate-50 p-2"><div className="text-slate-500">Referable</div><div className="font-semibold">{Math.round(ai.p_referable * 100)}%</div></div>
              <div className="rounded bg-slate-50 p-2"><div className="text-slate-500">Macular edema</div><div className="font-semibold">{["None", "Possible", "Likely"][ai.dme_risk]}</div></div>
              <div className="rounded bg-slate-50 p-2"><div className="text-slate-500">Confidence</div><div className="font-semibold">{Math.round(ai.confidence * 100)}%{ai.uncertain && " · unsure"}</div></div>
            </div>
          </>
        )}
        {heat && <p className="text-xs text-slate-500">{ai.mode === "demo" ? "Demo heatmap: highlights dark and bright spots by local contrast, not a model explanation." : "Class activation map of the referable-DR head: where the model looked."}</p>}
      </div>
    </div>
  );
}

export default function CaseReview() {
  const { id } = useParams();
  const navigate = useNavigate();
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
  if (!c) return <p className="text-sm text-slate-500">Loading…</p>;
  const img = (e: "L" | "R") => c.images.find((i) => i.eye === e && i.accepted);

  async function sign() {
    setBusy(true);
    setErr(null);
    try {
      await api.post(`/api/screenings/${c!.id}/sign`, changed
        ? { agree: false, final_grade_right: right, final_grade_left: left, final_dme: dme, final_ungradable: ungradable, override_reason: reason, note }
        : { agree: true, note });
      navigate(`/report/${c!.id}`);
    } catch (e) {
      setErr((e as Error).message);
      reload();
    } finally {
      setBusy(false);
    }
  }

  const gradeSelect = (value: number | null, set: (v: number | null) => void, label: string) => (
    <label className="block text-sm">
      <span className="label">{label}</span>
      <select value={value ?? ""} onChange={(e) => set(e.target.value === "" ? null : Number(e.target.value))}
        className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5">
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
          <h1 className="text-xl font-semibold">{c.patient.name}</h1>
          <p className="text-sm text-slate-600">
            {c.patient.mrn} · {c.patient.age} years · {c.patient.sex} · Type 2 diabetes {c.patient.diabetes_years} years
            {c.patient.hba1c && ` · HbA1c ${c.patient.hba1c}%`} · photographed {fmtDate(c.captured_at, true)}
          </p>
        </div>
        <CategoryBadge cat={c.ai_category} />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr_360px]">
        <EyePanel img={img("R")} eye="R" />
        <EyePanel img={img("L")} eye="L" />

        <aside className="card h-fit p-4">
          {c.signed ? (
            <div className="space-y-2 text-sm">
              <p className="font-semibold">Signed by {c.signed.by}, {fmtDate(c.signed.at, true)}</p>
              <p>Follow-up: <UrgencyPill u={c.signed.referral_urgency} /></p>
              <Link className="btn-primary" to={`/report/${c.id}`}>Open patient report</Link>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold">Report</h2>
                <span className="text-xs text-slate-500">{changed ? "Edited by you" : <>Pre-filled from <AiTag /></>}</span>
              </div>
              {gradeSelect(right, setRight, "Right eye grade")}
              {gradeSelect(left, setLeft, "Left eye grade")}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={dme} onChange={(e) => setDme(e.target.checked)} /> Macular edema suspected</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={ungradable} onChange={(e) => setUngradable(e.target.checked)} /> Photos ungradable: refer for eye exam</label>
              <div className="rounded-lg bg-slate-50 p-3 text-sm">
                <span className="label">Follow-up</span>
                <div className="mt-1 flex items-center gap-2"><UrgencyPill u={urgency} /> {URGENCY_LABEL[urgency]}</div>
              </div>
              {changed && (
                <label className="block text-sm">
                  <span className="label text-red-700">Reason for changing the AI suggestion (required)</span>
                  <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2}
                    className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5" placeholder="e.g. haemorrhages in the inferior arcade" />
                </label>
              )}
              <label className="block text-sm">
                <span className="label">Note (optional)</span>
                <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5" />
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
