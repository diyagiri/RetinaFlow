import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import iris from "../assets/home/iris.webp";
import iris4k from "../assets/home/iris-4k.webp";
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
    let alive = true, raf = 0, w = 0, h = 0, base = 0, cy = 0, retinaR = 0;
    let p = -1, last = 0, detail = 1, pace = 16, settle = 0, drawn = "";
    const gaze = { x: 0, y: 0, tx: 0, ty: 0 };
    // Only transform and opacity change while scrolling, so the browser never has to lay out or repaint the text.
    const el = (q: string) => st.querySelector<HTMLElement>(q)!;
    const [holo, dark, first, over, second, foot, labels] = [".eye-holo", ".eye-dark", "h1 span:first-child", ".eye-title-over span", "h1 span:last-child", ".eye-foot", ".eye-labels"].map(el);
    const lines = [...st.querySelectorAll<HTMLElement>(".eye-label i")];

    function target() {
      const r = sec.getBoundingClientRect();
      return clamp(-r.top / Math.max(r.height - h, 1));
    }

    function frame(now: number, still = false) {
      raf = 0;
      const gap = now - last;
      last = now;
      const goal = target();
      // ease by elapsed time, not by frame count, so a slow laptop does not lag behind the scroll
      const ease = (ms: number) => 1 - Math.exp(-Math.min(gap, 200) / ms);
      p = p < 0 || reduced.matches || Math.abs(goal - p) < 0.0004 ? goal : mix(p, goal, ease(55));
      gaze.x = mix(gaze.x, gaze.tx, ease(170));
      gaze.y = mix(gaze.y, gaze.ty, ease(170));

      const open = smooth(clamp(p / 0.36));
      const dive = clamp((p - 0.34) / 0.32);
      const inside = smooth(clamp((p - 0.7) / 0.18));
      const words = 1 - smooth(clamp((p - 0.12) / 0.22));
      const reach = Math.hypot(w, h) * 0.62;
      const eyeR = mix(base * (1 + 0.14 * open), reach * 1.5, dive ** 3);
      const pupilR = eyeR * mix(mix(0.2807, 0.64, open), 0.96, smooth(dive));

      const moving = Math.abs(goal - p) > 0.0004 || Math.hypot(gaze.tx - gaze.x, gaze.ty - gaze.y) > 0.004;
      const eye = {
        center: [w / 2, cy] as [number, number], eyeR, pupilR,
        retinaR: mix(base * 0.8, retinaR, smooth(dive)),
        retinaOpacity: smooth(clamp((p - 0.08) / 0.34)),
        gaze: [gaze.x * base * 0.075 * (1 - dive), gaze.y * base * 0.06 * (1 - dive)] as [number, number],
      };
      // draw fewer pixels while moving if this machine cannot keep up, and full detail as soon as it rests
      if (gap < 100 && !still) pace = mix(pace, gap, 0.15);
      if (pace > 21 && detail > 0.4) { detail = Math.max(0.4, detail * 0.85); pace = 17; }
      const use = still ? 1 : detail;
      const key = JSON.stringify(eye) + use;
      if (renderer && key !== drawn) { renderer.draw(eye, use); drawn = key; }

      first.style.transform = over.style.transform = `translate3d(${-14 * open}vw, 0, 0)`;
      second.style.transform = `translate3d(${14 * open}vw, 0, 0)`;
      first.style.opacity = over.style.opacity = second.style.opacity = foot.style.opacity = String(words);
      holo.style.transform = `translate3d(${-gaze.x * 14}px, ${-gaze.y * 10 - p * h * 0.12}px, 0)`;
      dark.style.opacity = String(smooth(clamp((p - (renderer ? 0.58 : 0.48)) / 0.12)));
      st.style.setProperty("--swap", dark.style.opacity);
      labels.style.opacity = String(inside);
      for (const l of lines) l.style.transform = `scaleX(${inside})`;
      st.dataset.inside = inside > 0.5 ? "yes" : "no";
      // the menu turns white where the black pupil is behind it: the middle first, then the corners
      const covers = (x: number) => (renderer ? pupilR > Math.hypot(x, cy - 40) : p > 0.56);
      st.dataset.middle = covers(0) ? "dark" : "light";
      st.dataset.corners = covers(w * 0.32) ? "dark" : "light";

      if (moving) wake();
      clearTimeout(settle);
      if (use < 1) settle = window.setTimeout(() => { if (alive && !raf) frame(performance.now(), true); }, 140);
    }
    const wake = () => { if (!raf && alive) raf = requestAnimationFrame((t) => frame(t)); };

    function resize() {
      w = st.clientWidth;
      h = st.clientHeight;
      const phone = w < 768;
      base = phone ? Math.min(w * 0.43, h * 0.27) : Math.min(h * 0.4, w * 0.28);
      cy = h * (phone ? 0.47 : 0.52);
      retinaR = phone ? w * 0.46 : Math.min(h * 0.43, w * 0.31);
      st.style.setProperty("--retina", `${retinaR}px`);
      st.style.setProperty("--eye", `${base}px`);
      st.style.setProperty("--cy", `${cy}px`);
      renderer?.resize(w, h);
      drawn = "";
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
        const r = await createEyeRenderer(cv, iris, iris4k, retina);
        if (!alive) return;
        renderer = r;
        resize();
        frame(performance.now(), true);
        setMode("gl");
        if (await r.sharpen() && alive) { drawn = ""; wake(); }
      } catch (e) {
        console.warn("The eye is shown without its animation:", e);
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
      clearTimeout(settle);
      ro.disconnect();
      cv.removeEventListener("webglcontextlost", lost);
      window.removeEventListener("scroll", wake);
      st.removeEventListener("pointermove", look);
      // the canvas element is reused when React re-runs effects, so the context is left to be collected
    };
  }, []);

  return (
    <section ref={section} id="top" className="eye-section" aria-label="From photo to clinic">
      <div ref={stage} className="eye-stage" data-mode={mode} data-inside="no" data-middle="light" data-corners="light">
        <div className="eye-holo" aria-hidden="true" />
        <div className="eye-dark" aria-hidden="true" />
        <h1 className="eye-title">
          <span>From photo</span> <span>to clinic</span>
        </h1>
        <img className="eye-still" src={irisStill} alt="" width={1100} height={1100} />
        <img className="eye-retina" src={retina} alt="" width={1800} height={1800} />
        <canvas ref={canvas} className="eye-canvas" role="img" aria-label="Close-up photo of a silver-blue iris. Scrolling moves through the pupil to a photo of a healthy retina." />

        {/* the same words again in white, seen only where they cross the eye */}
        <div className="eye-title eye-title-over" aria-hidden="true"><span>From photo</span></div>

        <div className="eye-labels">
          {LABELS.map((l) => (
            <div key={l.title} className={`eye-label eye-label-${l.side}`} style={{ "--x": l.x, "--y": l.y } as CSSProperties}>
              <i aria-hidden="true" /><b aria-hidden="true" />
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
