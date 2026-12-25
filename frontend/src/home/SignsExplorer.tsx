import { useState } from "react";
import photo from "../assets/home/retina-signs.webp";
import { SIGNS, type SignKey } from "./signs";

const ITEMS: { key: SignKey; name: string; what: string }[] = [
  { key: "ma", name: "Microaneurysms", what: "Tiny bulges in the vessels, often the first sign" },
  { key: "he", name: "Haemorrhages", what: "Blood that has leaked into the retina" },
  { key: "ex", name: "Hard exudates", what: "Fatty deposits left by leaking vessels" },
  { key: "cw", name: "Cotton wool spots", what: "Patches of nerve layer short of blood" },
];

export default function SignsExplorer() {
  const [sign, setSign] = useState<SignKey>("ex");
  const { areas, path } = SIGNS[sign];
  return (
    <section className="signs-section">
      <div className="signs-inner">
        <div className="signs-photo">
          <img src={photo} alt="Retina photo of an eye with diabetic retinopathy" loading="lazy" width={1400} height={1400} />
          <svg key={sign} viewBox="0 0 1000 1000" aria-hidden="true">
            <path className="signs-dim" fillRule="evenodd" d={`M500 8A492 492 0 1 1 499.9 8Z${path}`} />
            <path className="signs-line" d={path} />
          </svg>
        </div>
        <div className="signs-copy">
          <h2>What the doctor is looking for</h2>
          <div className="signs-list">
            {ITEMS.map((s) => (
              <button key={s.key} type="button" aria-pressed={sign === s.key} onClick={() => setSign(s.key)} onPointerEnter={(e) => e.pointerType === "mouse" && setSign(s.key)}>
                <span>{s.name}</span>
                <small>{s.what}</small>
              </button>
            ))}
          </div>
          <p className="signs-note">
            {areas === 1 ? "1 area" : `${areas} areas`} marked on this photo by eye specialists, not by the AI.
          </p>
        </div>
      </div>
    </section>
  );
}
