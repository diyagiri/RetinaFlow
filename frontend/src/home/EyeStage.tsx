import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import irisPolar from "../assets/home/iris-polar.webp";
import irisStill from "../assets/home/iris-still.webp";
import retina from "../assets/home/retina-healthy.webp";
import { createEyeRenderer } from "./eyeRenderer";

const clamp = (v: number) => Math.min(1, Math.max(0, v));
const smooth = (v: number) => v * v * (3 - 2 * v);
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** Points on the retina photo, as a share of its width and height. */
const LABELS = [
  { x: 0.5, y: 0.145, side: "right", title: "Blood vessels", text: "Smooth, with no leaks" },
  { x: 0.613, y: 0.6, side: "right", title: "Macula", text: "Your sharpest sight" },
  { x: 0.143, y: 0.476, side: "left", title: "Optic disc", text: "Where the nerve leaves" },
] as const;

/**
 * The opening of the home page. The section is tall and its content sticks, so scrolling opens the pupil,
 * passes through it and lands on the retina. With reduced motion, or without WebGL2, it cross-fades instead.
 */
export default function EyeStage({ nav, action }: { nav: ReactNode; action: ReactNode }) {
  const section = useRef<HTMLElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [mode, setMode] = useState<"loading" | "gl" | "simple">("loading");

  useEffect(() => {
    const sec = section.current!, st = stage.current!, cv = canvas.current!;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    let renderer: Awaited<ReturnType<typeof createEyeRenderer>> | null = null;
    let alive = true, raf = 0, w = 0, h = 0;
    let p = -1;
    const gaze = { x: 0, y: 0, tx: 0, ty: 0 };

    function target() {
      const r = sec.getBoundingClientRect();
      return clamp(-r.top / Math.max(r.height - h, 1));
    }

    function frame() {
      raf = 0;
      const goal = target();
      p = p < 0 || reduced.matches ? goal : Math.abs(goal - p) < 0.0004 ? goal : mix(p, goal, 0.16);
      gaze.x = mix(gaze.x, gaze.tx, 0.09);
      gaze.y = mix(gaze.y, gaze.ty, 0.09);

      const open = smooth(clamp(p / 0.36));
      const dive = clamp((p - 0.34) / 0.32);
      const inside = smooth(clamp((p - 0.7) / 0.18));
      const phone = w < 768;
      const base = phone ? Math.min(w * 0.43, h * 0.27) : Math.min(h * 0.385, w * 0.27);
      const cy = h * (phone ? 0.47 : 0.5);
      const retinaR = phone ? w * 0.46 : Math.min(h * 0.44, w * 0.31);
      const reach = Math.hypot(w, h) * 0.62;
      const eyeR = mix(base * (1 + 0.14 * open), reach * 1.5, dive ** 3);
      const pupilR = eyeR * mix(mix(0.3, 0.64, open), 0.96, smooth(dive));

      st.style.setProperty("--open", String(open));
      st.style.setProperty("--words", String(1 - smooth(clamp((p - 0.12) / 0.26))));
      st.style.setProperty("--dark", String(smooth(clamp((p - 0.48) / 0.18))));
      st.style.setProperty("--inside", String(inside));
      st.style.setProperty("--retina", `${retinaR}px`);
      st.style.setProperty("--eye", `${base}px`);
      st.style.setProperty("--cy", `${cy}px`);
      st.dataset.inside = inside > 0.5 ? "yes" : "no";

      renderer?.draw({
        center: [w / 2, cy], eyeR, pupilR,
        retinaR: mix(base * 0.8, retinaR, smooth(dive)),
        retinaOpacity: smooth(clamp((p - 0.08) / 0.34)),
        gaze: [gaze.x * base * 0.075 * (1 - dive), gaze.y * base * 0.06 * (1 - dive)],
      });
      if (Math.abs(goal - p) > 0.0004 || Math.hypot(gaze.tx - gaze.x, gaze.ty - gaze.y) > 0.004) wake();
    }
    const wake = () => { if (!raf && alive) raf = requestAnimationFrame(frame); };

    function resize() {
      w = st.clientWidth;
      h = st.clientHeight;
      renderer?.resize(w, h);
      wake();
    }
    function look(e: PointerEvent) {
      if (reduced.matches || e.pointerType === "touch") return;
      gaze.tx = (e.clientX / w) * 2 - 1;
      gaze.ty = (e.clientY / h) * 2 - 1;
      wake();
    }

    async function start() {
      if (reduced.matches) return setMode("simple");
      try {
        const r = await createEyeRenderer(cv, irisPolar, retina);
        if (!alive) return;
        renderer = r;
        resize();
        frame();
        setMode("gl");
      } catch {
        if (alive) setMode("simple");
      }
    }

    const ro = new ResizeObserver(resize);
    ro.observe(st);
    resize();
    start();
    const lost = (e: Event) => { e.preventDefault(); renderer = null; setMode("simple"); };
    cv.addEventListener("webglcontextlost", lost);
    window.addEventListener("scroll", wake, { passive: true });
    st.addEventListener("pointermove", look);
    return () => {
      alive = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      cv.removeEventListener("webglcontextlost", lost);
      window.removeEventListener("scroll", wake);
      st.removeEventListener("pointermove", look);
      // the canvas element is reused when React re-runs effects, so the context is left to be collected
    };
  }, []);

  return (
    <section ref={section} id="top" className="eye-section" aria-label="From photo to clinic">
      <div ref={stage} className="eye-stage" data-mode={mode} data-inside="no">
        <div className="eye-grid" aria-hidden="true" />
        <div className="eye-dark" aria-hidden="true" />
        <h1 className="eye-title">
          <span>From photo</span> <span>to clinic</span>
        </h1>
        <img className="eye-still" src={irisStill} alt="" width={1100} height={1100} />
        <img className="eye-retina" src={retina} alt="" width={1800} height={1800} />
        <canvas ref={canvas} className="eye-canvas" role="img" aria-label="Close-up photo of a brown iris. Scrolling moves through the pupil to a photo of a healthy retina." />

        <div className="eye-labels">
          {LABELS.map((l) => (
            <div key={l.title} className={`eye-label eye-label-${l.side}`} style={{ "--x": l.x, "--y": l.y } as CSSProperties}>
              <i aria-hidden="true" />
              <p><strong>{l.title}</strong>{l.text}</p>
            </div>
          ))}
          <div className="eye-inside">
            <h2>A healthy retina</h2>
            <p>The pupil is the window a fundus camera looks through. Diabetes can damage what is behind it long before sight changes.</p>
          </div>
        </div>

        {nav}
        <div className="eye-foot">
          <div className="eye-pitch">
            <p>Diabetic eye screening that follows every patient until they are seen.</p>
            {action}
          </div>
          <p className="eye-hint">Scroll to look inside</p>
        </div>
      </div>
    </section>
  );
}
