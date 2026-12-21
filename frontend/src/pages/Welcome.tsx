import { useState } from "react";
import { Link } from "react-router-dom";
import { api, ROLES, type ModelInfo, type Role } from "../api";

const CARDS: { role: Role; does: string; job: string }[] = [
  { role: "technician", job: "Gets usable photos the first time", does: "Takes photos; RetinaFlow checks quality in seconds and asks for a retake before the patient leaves." },
  { role: "doctor", job: "Reads the sick patients first", does: "Sees a worklist sorted by urgency, reviews AI heatmaps and signs a pre-filled report in one click." },
  { role: "coordinator", job: "Gets every positive patient to the clinic", does: "Tracks each referral until the patient is seen, with automatic reminders and overdue alerts." },
  { role: "it", job: "No double entry", does: "Watches DICOM images arrive from the camera and signed FHIR reports go to the hospital record." },
];

const TOUR = [
  { step: "As Priya, open a waiting patient and add photos. Try a poor photo to see the retake prompt.", to: "/capture", role: "technician" as Role },
  { step: "As Dr. Rao, open the top Urgent case, toggle the heatmap and sign.", to: "/worklist", role: "doctor" as Role },
  { step: "Open the patient report and the phone panel to see what the patient receives.", to: "/worklist", role: "doctor" as Role },
  { step: "As Anil, find the new referral and send a reminder.", to: "/referrals", role: "coordinator" as Role },
  { step: "See the program outcomes, then the FHIR message sent to the hospital record.", to: "/dashboard", role: "coordinator" as Role },
];

export default function Welcome({ model, onPickRole }: { model: ModelInfo | null; onPickRole: (r: Role) => void }) {
  const [resetting, setResetting] = useState(false);
  const [resetMsg, setResetMsg] = useState("");

  async function reset() {
    setResetting(true);
    try {
      await api.post("/api/demo/reset");
      setResetMsg("Demo data reset: a fresh clinic day is ready.");
    } catch (e) {
      setResetMsg(`Reset failed: ${(e as Error).message}`);
    } finally {
      setResetting(false);
    }
  }

  return (
    <div className="space-y-8">
      <section className="card overflow-hidden">
        <div className="grid gap-6 p-8 md:grid-cols-[1.4fr_1fr]">
          <div>
            <p className="label">{model?.site ?? "Simulated district hospital"}</p>
            <h1 className="mt-2 text-3xl font-semibold leading-tight text-slate-900">
              From eye photo to completed eye-clinic visit, with fewer lost patients and less specialist time.
            </h1>
            <p className="mt-3 text-slate-600">
              Diabetic retinopathy is preventable blindness, and AI can already grade it. Patients are lost in the workflow
              around the grading: unusable photos found days later, unsorted reading queues and referrals nobody tracks.
              RetinaFlow runs that workflow.
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              <button className="btn-primary" onClick={() => onPickRole("doctor")}>Start as Dr. Rao</button>
              <button className="btn-secondary" onClick={reset} disabled={resetting}>{resetting ? "Resetting…" : "Reset demo data"}</button>
            </div>
            {resetMsg && <p className="mt-2 text-sm text-slate-600">{resetMsg}</p>}
          </div>
          <div className="rounded-xl bg-slate-50 p-5 text-sm">
            <p className="label mb-2">2-minute guided tour</p>
            <ol className="space-y-2">
              {TOUR.map((t, i) => (
                <li key={i} className="flex gap-2">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-700 text-xs text-white">{i + 1}</span>
                  <Link to={t.to} onClick={() => onPickRole(t.role)} className="text-slate-700 hover:text-brand-800 hover:underline">{t.step}</Link>
                </li>
              ))}
            </ol>
            <p className="mt-4 text-xs text-slate-500">
              AI engine: <span className="font-medium text-slate-700">{model ? model.name : "loading…"}</span>
            </p>
          </div>
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-sm font-semibold text-slate-700">Try it as</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {CARDS.map((c) => (
            <button key={c.role} onClick={() => onPickRole(c.role)} className="card p-5 text-left transition hover:border-brand-600 hover:shadow">
              <p className="text-base font-semibold text-slate-900">{ROLES[c.role].person}</p>
              <p className="text-xs text-slate-500">{ROLES[c.role].title}</p>
              <p className="mt-3 text-sm font-medium text-brand-800">{c.job}</p>
              <p className="mt-1 text-sm text-slate-600">{c.does}</p>
            </button>
          ))}
        </div>
      </section>

      <section className="grid gap-4 text-sm md:grid-cols-3">
        {[
          ["4.9%", "of screenings in Ireland's national program were technical failures, found after the patient left (Clinical Ophthalmology 2024)."],
          ["35.5% vs 12.0%", "follow-up after a positive screen with same-visit AI results vs human reading days later (PubMed 38026608)."],
          ["52%", "median linkage to eye care after a DR diagnosis across 46 US studies (BMJ Open review)."],
        ].map(([n, t]) => (
          <div key={n} className="card p-5">
            <p className="text-2xl font-semibold text-slate-900">{n}</p>
            <p className="mt-1 text-slate-600">{t}</p>
          </div>
        ))}
      </section>
    </div>
  );
}
