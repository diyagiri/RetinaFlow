import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type ModelInfo, type Role } from "../api";
import { Logo } from "../components/ui";
import EyeStage from "../home/EyeStage";
import FocusDemo from "../home/FocusDemo";
import People from "../home/People";
import SignsExplorer from "../home/SignsExplorer";
import "../home/home.css";

const FACTS = [
  { n: "4.9%", t: "of 366,528 Irish screening appointments were technical failures, so the patient was called back.", src: "Clinical Ophthalmology, 2024", url: "https://www.dovepress.com/addressing-technical-failures-in-a-diabetic-retinopathy-screening-prog-peer-reviewed-fulltext-article-OPTH" },
  { n: "12%", t: "came in for follow-up when a specialist read their photos days later. With AI results the same day, 35.5% did.", src: "Clinical Ophthalmology, 2023", url: "https://pubmed.ncbi.nlm.nih.gov/38026608/" },
  { n: "52%", t: "is the median share of patients who reach eye care after a diagnosis, in a review of 46 US studies.", src: "BMJ Open", url: "https://bmjopen.bmj.com/content/16/6/e117683" },
];

const TOUR: { step: string; to: string; role: Role }[] = [
  { step: "As Priya, add a poor photo and see the retake prompt.", to: "/capture", role: "technician" },
  { step: "As Dr. Rao, open the top urgent case and drag across a photo to see the heatmap.", to: "/worklist", role: "doctor" },
  { step: "Sign it, then read the report the patient receives.", to: "/worklist", role: "doctor" },
  { step: "As Anil, find the new referral and send a reminder.", to: "/referrals", role: "coordinator" },
  { step: "See how many referred patients reached the clinic.", to: "/dashboard", role: "coordinator" },
];

export default function Welcome({ model, onPickRole }: { model: ModelInfo | null; onPickRole: (r: Role, go?: boolean) => void }) {
  const [resetting, setResetting] = useState(false);
  const [resetMsg, setResetMsg] = useState("");

  async function reset() {
    setResetting(true);
    try {
      await api.post("/api/demo/reset");
      setResetMsg("Done. A fresh clinic day is ready.");
    } catch (e) {
      setResetMsg(`Reset failed: ${(e as Error).message}`);
    } finally {
      setResetting(false);
    }
  }

  return (
    <div className="home">
      <EyeStage
        nav={
          <nav className="home-nav" aria-label="Home">
            <a href="#top" className="home-brand"><Logo /> RetinaFlow</a>
            <div>
              <a href="#problem">The problem</a>
              <a href="#how">How it works</a>
              <a href="#tour">Guided tour</a>
            </div>
            <a href="#people" className="home-open">Open the app</a>
          </nav>
        }
        action={<button type="button" className="home-cta" onClick={() => onPickRole("doctor")}>Start as Dr. Rao</button>}
      />
      <SignsExplorer />

      <section id="problem" className="facts-section">
        <h2>AI can already grade these photos. Patients are lost around the grading.</h2>
        <div className="facts-row">
          {FACTS.map((f) => (
            <div key={f.n}>
              <p className="facts-n">{f.n}</p>
              <p>{f.t} <a href={f.url} target="_blank" rel="noreferrer">{f.src}</a></p>
            </div>
          ))}
        </div>
      </section>

      <FocusDemo />
      <People onPick={onPickRole} />

      <section id="tour" className="tour-section">
        <header>
          <h2>See it all in two minutes</h2>
          <div className="tour-reset">
            <button type="button" onClick={reset} disabled={resetting}>{resetting ? "Resetting…" : "Reset demo data"}</button>
            <p role="status">{resetMsg}</p>
          </div>
        </header>
        <ol>
          {TOUR.map((t) => (
            <li key={t.step}><Link to={t.to} onClick={() => onPickRole(t.role, false)}>{t.step}</Link></li>
          ))}
        </ol>
      </section>

      <footer className="home-foot">
        <div className="home-foot-text">
          <p>A portfolio prototype. Patients are synthetic, the hospital is simulated, and it is not a medical device.{model && <> AI engine: {model.name}.</>}</p>
          <p>Eye photo: <a href="https://unsplash.com/photos/a-close-up-of-an-eye-with-a-black-background-2wDxCCw83HM" target="_blank" rel="noreferrer">Anastasiya Badun, Unsplash</a>. Retina photos and specialist markings: <a href="https://doi.org/10.3390/data3030025" target="_blank" rel="noreferrer">IDRiD dataset</a>, CC BY 4.0, cropped.</p>
        </div>
        <p className="home-ghost" aria-hidden="true">RetinaFlow</p>
      </footer>
    </div>
  );
}
