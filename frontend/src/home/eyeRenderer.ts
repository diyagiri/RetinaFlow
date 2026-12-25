/**
 * Draws the home page eye: a real iris photo whose pupil can open, with a real retina photo behind it.
 *
 * The opening is done by moving the points of a ring-shaped mesh, so each pixel costs one texture read.
 * That keeps it smooth on laptops without a graphics card, where every pixel is computed on the processor.
 */
export type EyeFrame = {
  center: [number, number]; // css px
  eyeR: number;
  pupilR: number;
  retinaR: number;
  retinaOpacity: number;
  gaze: [number, number]; // css px the pupil is shifted by
};

const PUPIL = 0.2807; // pupil radius in the photo, as a share of the iris radius
const INK = [10 / 255, 13 / 255, 17 / 255]; // the page's ink colour
const SEGMENTS = 128;

// `at.x` is the angle; `at.y` runs from the inside of a ring (0) to its outside (1)
const VERT = `#version 300 es
in vec2 at;
uniform vec2 uView, uCenter, uGaze;
uniform float uEye, uPupil, uRetina;
uniform highp int uPart;
out vec2 vUv; out float vEdge;
void main() {
  vec2 dir = vec2(cos(at.x), sin(at.x));
  float r = 0., keep = 0.;
  vUv = vec2(0.); vEdge = at.y;
  if (uPart == 0) { r = uEye * mix(.86, 1.36, at.y); }                          // soft shadow
  if (uPart == 1) { r = (uPupil + uEye * .03) * at.y; keep = 1.; }              // pupil
  if (uPart == 2) { r = min(uPupil, uRetina) * at.y; vUv = dir * r / (2. * uRetina) + .5; }
  if (uPart == 3) {                                                             // iris
    r = mix(uPupil, uEye, at.y);
    vUv = dir * mix(${PUPIL}, 1., at.y) * .5 + .5;
    keep = 1. - at.y * at.y * (3. - 2. * at.y);
  }
  vec2 px = uCenter + dir * r + uGaze * keep;
  if (uPart == 0) px.y += uEye * .06;
  gl_Position = vec4(px.x / uView.x * 2. - 1., 1. - px.y / uView.y * 2., 0., 1.);
}`;

const FRAG = `#version 300 es
precision mediump float;
uniform sampler2D uPhoto;
uniform vec3 uInk;
uniform float uFade;
uniform highp int uPart;
in vec2 vUv; in float vEdge;
out vec4 frag;
void main() {
  if (uPart == 0) { float a = 1. - vEdge; frag = vec4(.06, .07, .16, 1.) * (a * a * .5); return; }
  if (uPart == 1) { frag = vec4(uInk, 1.); return; }
  vec3 c = texture(uPhoto, vUv).rgb;
  if (uPart == 2) { frag = vec4(max(c * uFade, uInk), 1.); return; }
  float rim = max(vEdge - .8, 0.) * 5.;
  c *= 1. - .72 * rim * rim; // the iris darkens towards its rim
  float a = min(vEdge * 28., 1.) * min((1. - vEdge) * 40., 1.);
  frag = vec4(c * a, a);
}`;

async function load(src: string): Promise<ImageBitmap> {
  const res = await fetch(src);
  return createImageBitmap(await res.blob()); // decoded off the main thread
}

const pause = () => new Promise<void>((done) => {
  if ("requestIdleCallback" in window) requestIdleCallback(() => done(), { timeout: 3000 });
  else setTimeout(done, 500);
});

export async function createEyeRenderer(canvas: HTMLCanvasElement, irisSrc: string, iris4kSrc: string, retinaSrc: string) {
  const [iris, retina] = await Promise.all([load(irisSrc), load(retinaSrc)]);
  const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, powerPreference: "high-performance" });
  if (!gl) throw new Error("WebGL2 is not available");

  const program = gl.createProgram()!;
  for (const [type, src] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]] as const) {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    gl.attachShader(program, s);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? "Shader failed");
  gl.useProgram(program);

  // one strip per ring, so the straight mesh edges follow the curved stretch closely
  const RINGS = 10;
  const points: number[] = [];
  for (let k = 0; k < RINGS; k++) {
    for (let i = 0; i < SEGMENTS; i++) {
      const [a, b] = [(i / SEGMENTS) * Math.PI * 2, ((i + 1) / SEGMENTS) * Math.PI * 2];
      const [n, f] = [k / RINGS, (k + 1) / RINGS];
      points.push(a, n, a, f, b, n, b, n, a, f, b, f);
    }
  }
  const count = points.length / 2;
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(points), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(program, "at");
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

  function texture(img: ImageBitmap) {
    const t = gl!.createTexture();
    gl!.bindTexture(gl!.TEXTURE_2D, t);
    gl!.texImage2D(gl!.TEXTURE_2D, 0, gl!.RGBA, gl!.RGBA, gl!.UNSIGNED_BYTE, img);
    gl!.generateMipmap(gl!.TEXTURE_2D);
    gl!.texParameteri(gl!.TEXTURE_2D, gl!.TEXTURE_MIN_FILTER, gl!.LINEAR_MIPMAP_LINEAR);
    gl!.texParameteri(gl!.TEXTURE_2D, gl!.TEXTURE_WRAP_S, gl!.CLAMP_TO_EDGE);
    gl!.texParameteri(gl!.TEXTURE_2D, gl!.TEXTURE_WRAP_T, gl!.CLAMP_TO_EDGE);
    img.close();
    return t;
  }
  let irisTex = texture(iris);
  const retinaTex = texture(retina);

  const u = (name: string) => gl.getUniformLocation(program, name);
  const U = {
    view: u("uView"), center: u("uCenter"), gaze: u("uGaze"), eye: u("uEye"), pupil: u("uPupil"),
    retina: u("uRetina"), fade: u("uFade"), part: u("uPart"),
  };
  gl.uniform3fv(u("uInk"), INK);

  let css: [number, number] = [1, 1];
  let sharp = 1; // drawing pixels per css pixel when still
  let scale = 1;

  function size() {
    const w = Math.round(css[0] * scale), h = Math.round(css[1] * scale);
    if (canvas.width === w && canvas.height === h) return;
    canvas.width = w;
    canvas.height = h;
    gl!.viewport(0, 0, w, h);
  }
  function part(n: number, tex?: WebGLTexture | null) {
    gl!.uniform1i(U.part, n);
    if (tex) gl!.bindTexture(gl!.TEXTURE_2D, tex);
    gl!.drawArrays(gl!.TRIANGLES, 0, count);
  }

  return {
    /** Swap in the 4K photo once the page is idle. Skipped where the processor does the drawing. */
    async sharpen() {
      const info = gl.getExtension("WEBGL_debug_renderer_info");
      const name = info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : "";
      if (/swiftshader|llvmpipe|basic render/i.test(name) || gl.getParameter(gl.MAX_TEXTURE_SIZE) < 4096) return false;
      await pause();
      const big = await load(iris4kSrc);
      await pause();
      const old = irisTex;
      irisTex = texture(big);
      gl.deleteTexture(old);
      return true;
    },
    resize(w: number, h: number) {
      css = [w, h];
      sharp = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(6_000_000 / Math.max(w * h, 1)));
      scale = Math.min(scale, sharp);
    },
    /** `detail` 1 is full sharpness; lower values draw fewer pixels while the page is moving. */
    draw(f: EyeFrame, detail: number) {
      scale = sharp * detail;
      size();
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(U.view, css[0], css[1]);
      gl.uniform2f(U.center, f.center[0], f.center[1]);
      gl.uniform2f(U.gaze, f.gaze[0], f.gaze[1]);
      gl.uniform1f(U.eye, f.eyeR);
      gl.uniform1f(U.pupil, f.pupilR);
      gl.uniform1f(U.retina, f.retinaR);
      gl.uniform1f(U.fade, f.retinaOpacity);
      const corner = Math.hypot(Math.max(f.center[0], css[0] - f.center[0]), Math.max(f.center[1], css[1] - f.center[1]));
      if (f.eyeR * 0.86 < corner) part(0);
      part(1);
      if (f.retinaOpacity > 0) part(2, retinaTex);
      if (f.pupilR < corner) part(3, irisTex);
    },
  };
}
