import { useState, type CSSProperties } from "react";
import retina from "../assets/home/retina-healthy.webp";

/**
 * [blur as a share of the photo's width, sharpness], measured by running the app's own photo check
 * (backend/app/ai/quality.py) on this photo at 21 blur levels. Below 9 the check says "Retake: blurred".
 */
const STEPS: [number, number][] = [
  [0.01, 1.6], [0.00893, 1.7], [0.00793, 1.7], [0.00699, 1.8], [0.00612, 1.9], [0.00531, 2.1], [0.00456, 2.2],
  [0.00388, 2.4], [0.00325, 2.6], [0.00268, 3.4], [0.00218, 3.9], [0.00173, 6.3], [0.00133, 7.6], [0.00099, 11.9],
  [0.00071, 19.3], [0.00047, 22.3], [0.00029, 22.4], [0.00015, 22.4], [0.00006, 22.4], [0.00001, 22.4], [0, 22.4],
];
const NEEDED = 9;

export default function FocusDemo() {
  const [step, setStep] = useState(3);
  const [blur, sharpness] = STEPS[step];
  const good = sharpness >= NEEDED;
  return (
    <section id="how" className="focus-section">
      <div className="focus-panel">
        <div className="focus-photo" style={{ "--blur": blur } as CSSProperties}>
          <img src={retina} alt={good ? "Retina photo in focus" : "Retina photo out of focus"} loading="lazy" width={1800} height={1800} />
        </div>
        <div className="focus-copy">
          <h2>Catch the bad photo while the patient is still in the chair</h2>
          <div className="focus-verdict" aria-live="polite">
            <p className="focus-word">{good ? "Good" : "Retake"}</p>
            <p>{good ? "Sharp enough to grade. Send it to the doctor." : "Blurred. Ask the patient to keep still and refocus."}</p>
          </div>
          <label htmlFor="focus">Focus the camera</label>
          <input id="focus" type="range" min={0} max={STEPS.length - 1} value={step} onChange={(e) => setStep(Number(e.target.value))}
            aria-valuetext={`${good ? "Good" : "Retake: blurred"}, sharpness ${sharpness}`}
            style={{ "--fill": `${(step / (STEPS.length - 1)) * 100}%` } as CSSProperties} />
          <p className="focus-reading">Sharpness {sharpness.toFixed(1)}, and the check needs {NEEDED}. These are the app’s own readings for this photo.</p>
        </div>
      </div>
    </section>
  );
}
