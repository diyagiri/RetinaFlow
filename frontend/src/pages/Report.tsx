import { Link, useParams } from "react-router-dom";
import { api, fmtDate, GRADES, URGENCY_LABEL, type Case } from "../api";
import PhonePanel from "../components/PhonePanel";
import { ErrorNote, UrgencyPill, useApi } from "../components/ui";

const PLAIN = [
  "No signs of diabetic eye disease were found.",
  "Very early, mild changes were found. These do not need treatment now.",
  "Changes were found that need a check by an eye specialist.",
  "Serious changes were found. You need to see an eye specialist soon.",
  "Advanced changes were found that can harm your sight. You need to see an eye specialist urgently.",
];

export default function Report() {
  const { id } = useParams();
  const [c, error] = useApi(() => api.get<Case>(`/api/screenings/${id}`), [id]);
  if (error) return <ErrorNote error={error} />;
  if (!c) return <p className="text-sm text-slate-500">Loading…</p>;
  if (!c.signed) return <p className="text-sm">This report is available after the doctor signs. <Link className="text-brand-700 underline" to={`/case/${c.id}`}>Open the case</Link></p>;
  const s = c.signed;
  const grades = [s.final_grade_right, s.final_grade_left].filter((g): g is number => g !== null);
  const worst = grades.length ? Math.max(...grades) : null;
  const plain = s.final_ungradable || worst === null
    ? "The photos of your eyes were not clear enough to check. This often happens with cataract. Please see an eye specialist for a full examination."
    : PLAIN[worst] + (s.final_dme ? " There may be swelling at the centre of the retina (macular edema)." : "");

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <Link to="/worklist" className="text-sm text-brand-700 hover:underline">← Worklist</Link>
          <div className="flex gap-2">
            <a className="btn-primary" href={s.report_url} target="_blank" rel="noreferrer">Download PDF</a>
            {c.referral && <Link className="btn-secondary" to="/referrals">Referral: {c.referral.column}</Link>}
          </div>
        </div>
        <article className="card overflow-hidden">
          <div className="flex items-center justify-between bg-brand-700 px-6 py-3 text-white">
            <span className="font-semibold">Diabetic eye screening report</span>
            <span className="text-xs opacity-90">Synthetic patient · prototype</span>
          </div>
          <div className="space-y-5 p-6">
            <div>
              <p className="text-lg font-semibold">{c.patient.name}</p>
              <p className="text-sm text-slate-600">MRN {c.patient.mrn} · Age {c.patient.age} · Screened {fmtDate(c.captured_at)} · Signed by {s.by}</p>
            </div>
            <div className="flex items-center gap-3 rounded-lg bg-slate-50 p-4">
              <UrgencyPill u={s.referral_urgency} />
              <span className="text-lg font-semibold">Next step: {URGENCY_LABEL[s.referral_urgency]}</span>
            </div>
            <div>
              <h2 className="label mb-1">What we found</h2>
              <p className="text-base">{plain}</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              {(["R", "L"] as const).map((eye) => {
                const img = c.images.find((i) => i.eye === eye && i.accepted);
                const g = eye === "R" ? s.final_grade_right : s.final_grade_left;
                return (
                  <figure key={eye}>
                    {img && <img src={img.url} alt={`${eye} eye`} className="aspect-square w-full rounded-lg bg-slate-900 object-contain" />}
                    <figcaption className="mt-1 text-sm"><span className="font-medium">{eye === "R" ? "Right" : "Left"} eye:</span> {g === null ? "ungradable" : `${GRADES[g]} (ICDR ${g})`}</figcaption>
                  </figure>
                );
              })}
            </div>
            <p className="text-sm">Macular edema suspected: <span className="font-medium">{s.final_dme ? "Yes" : "No"}</span>
              {!s.agreed_with_ai && s.override_reason && <span className="ml-2 text-slate-500">(doctor changed the AI suggestion: {s.override_reason})</span>}</p>
            <p className="text-xs text-slate-500">Graded with AI decision support and confirmed by an eye doctor.</p>
          </div>
        </article>
      </div>
      <div>
        <h2 className="mb-2 text-sm font-semibold text-slate-700">What {c.patient.name.split(" ")[0]} receives</h2>
        <PhonePanel patientId={c.patient.id} />
      </div>
    </div>
  );
}
