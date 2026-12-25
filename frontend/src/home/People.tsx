import { useState, type ReactNode } from "react";
import { ROLES, type Role } from "../api";
import healthy from "../assets/home/retina-healthy.webp";
import diseased from "../assets/home/retina-signs.webp";
import { SIGNS } from "./signs";

const PEOPLE: { role: Role; does: string; art: ReactNode }[] = [
  {
    role: "technician",
    does: "Checks each photo in seconds and retakes it before the patient leaves.",
    art: <div className="art-split"><img src={healthy} alt="" loading="lazy" /><img src={healthy} alt="" loading="lazy" /></div>,
  },
  {
    role: "doctor",
    does: "Reads the sickest patients first and signs a report that is already filled in.",
    art: (
      <div className="art-read">
        <img src={diseased} alt="" loading="lazy" />
        <svg viewBox="0 0 1000 1000" aria-hidden="true"><path d={SIGNS.cw.path + SIGNS.he.path} /></svg>
      </div>
    ),
  },
  {
    role: "coordinator",
    does: "Follows every referral until the patient reaches the eye clinic.",
    art: <ol className="art-track">{["Referred", "Reminded", "Booked", "Seen"].map((s) => <li key={s}>{s}</li>)}</ol>,
  },
  {
    role: "it",
    does: "Watches photos arrive as DICOM and signed reports leave as HL7 FHIR.",
    art: <div className="art-wire"><p>DICOM</p><i /><b /><i /><p>FHIR</p></div>,
  },
];

export default function People({ onPick }: { onPick: (r: Role) => void }) {
  const [open, setOpen] = useState<Role>("doctor");
  return (
    <section id="people" className="people-section">
      <div className="people-panel">
        <header>
          <h2>One patient, four people</h2>
          <p>Pick someone and use the app from their seat. The patients are synthetic and the hospital is simulated.</p>
        </header>
        <div className="people-row">
          {PEOPLE.map((p) => {
            const active = open === p.role;
            const name = ROLES[p.role].person;
            return (
              <article key={p.role} className="person" data-open={active || undefined} onPointerEnter={(e) => e.pointerType === "mouse" && setOpen(p.role)} onClick={() => setOpen(p.role)}>
                <div className="person-art" aria-hidden="true">{p.art}</div>
                <h3>{name}</h3>
                <p className="person-title">{ROLES[p.role].title}</p>
                <div className="person-more">
                  <p>{p.does}</p>
                  <button type="button" onFocus={() => setOpen(p.role)} onClick={() => onPick(p.role)}>Start as {name}</button>
                </div>
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}
