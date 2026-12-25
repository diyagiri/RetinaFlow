/**
 * Draws the home page eye: a real iris photo (unwrapped to polar coordinates so the pupil can open and
 * close) with a real retina photo behind the pupil. One full-screen quad, drawn only when something moves.
 */
export type EyeFrame = {
  center: [number, number]; // css px
  eyeR: number;
  pupilR: number;
  retinaR: number;
  retinaOpacity: number;
  gaze: [number, number]; // css px the pupil is shifted by
};

const VERT = `#version 300 es
in vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }`;

const FRAG = `#version 300 es
precision highp float;
uniform sampler2D uIris, uRetina;
uniform vec2 uCenter, uGaze, uIrisSize;
uniform float uH, uEye, uPupil, uRetinaR, uRetinaOp, uPx;
out vec4 frag;
const float TAU = 6.2831853;

float box(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - r; }

void main() {
  vec2 d = vec2(gl_FragCoord.x, uH - gl_FragCoord.y) - uCenter;
  float r = length(d);
  // cheap exit outside the eye, apart from its soft shadow
  float t = r / uEye;
  if (t > 1.35) { frag = vec4(0.); return; }

  // the pupil leads the gaze, the rim stays put
  vec2 q = d - uGaze * (1. - smoothstep(0., 1., t));
  float rq = length(q);
  float v = clamp((rq - uPupil) / max(uEye - uPupil, 1.), 0., 1.);
  float a = atan(q.y, q.x) / TAU;
  float lod = log2(max(max(uIrisSize.x / (TAU * max(rq, 1.)), uIrisSize.y / max(uEye - uPupil, 1.)), 1.));
  vec3 iris = textureLod(uIris, vec2(a, v * .985 + .008), max(lod - .35, 0.)).rgb;
  iris = pow(iris, vec3(.86)) * 1.12;
  iris *= 1. - .88 * pow(smoothstep(.76, 1., v), 1.5);            // limbus
  iris *= mix(1.12, .82, smoothstep(-1., 1., d.y / uEye));         // light from above

  // retina seen through the pupil
  vec2 ruv = d / (uRetinaR * 2.) + .5;
  vec3 ret = vec3(0.);
  if (all(greaterThan(ruv, vec2(0.))) && all(lessThan(ruv, vec2(1.)))) ret = texture(uRetina, ruv).rgb * uRetinaOp;
  float edge = max(uEye * .022, 2. * uPx);
  float inPupil = 1. - smoothstep(uPupil - edge * .4, uPupil + edge, rq);
  vec3 col = mix(iris, max(ret, vec3(10., 13., 17.) / 255.), inPupil); // the page's ink colour

  // cornea: a soft window reflection and a thin sky rim, both fade as we move inside
  float glass = 1. - smoothstep(0., .5, uRetinaOp);
  vec2 g = d / uEye; g -= vec2(.33, -.4);
  g = mat2(.94, .34, -.34, .94) * g;
  float win = (1. - smoothstep(-.012, .02, box(g, vec2(.115, .085), .035))) * (.62 + .9 * -g.y);
  win *= smoothstep(.004, .012, abs(g.x + .012));
  col += vec3(.86, .94, 1.) * win * .62 * glass;
  float rim = smoothstep(.8, .97, t) * (1. - smoothstep(.97, 1., t)) * smoothstep(.1, 1., -(d.y + d.x * .5) / uEye);
  col += vec3(.45, .68, .9) * rim * .5 * glass;

  float alpha = 1. - smoothstep(1. - .028, 1., t);
  float shadow = .42 * pow(1. - smoothstep(.9, 1.35, length(d - vec2(0., uEye * .06)) / uEye), 2.) * (1. - alpha);
  frag = vec4(col * alpha, alpha + shadow);
}`;

async function loadImage(src: string): Promise<HTMLImageElement> {
  const img = new Image();
  img.src = src;
  await img.decode();
  return img;
}

export async function createEyeRenderer(canvas: HTMLCanvasElement, irisSrc: string, retinaSrc: string) {
  const [iris, retina] = await Promise.all([loadImage(irisSrc), loadImage(retinaSrc)]);
  const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false });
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

  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

  [iris, retina].forEach((img, i) => {
    gl.activeTexture(gl.TEXTURE0 + i);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, img);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, i === 0 ? gl.REPEAT : gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  });

  const u = (name: string) => gl.getUniformLocation(program, name);
  const U = {
    center: u("uCenter"), gaze: u("uGaze"), h: u("uH"), eye: u("uEye"), pupil: u("uPupil"),
    retinaR: u("uRetinaR"), retinaOp: u("uRetinaOp"), px: u("uPx"),
  };
  gl.uniform1i(u("uIris"), 0);
  gl.uniform1i(u("uRetina"), 1);
  gl.uniform2f(u("uIrisSize"), iris.naturalWidth, iris.naturalHeight);

  let dpr = 1;
  return {
    resize(w: number, h: number) {
      // cap the pixel count so laptops without a graphics card stay smooth
      dpr = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(3_200_000 / Math.max(w * h, 1)));
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      gl.viewport(0, 0, canvas.width, canvas.height);
    },
    draw(f: EyeFrame) {
      gl.uniform2f(U.center, f.center[0] * dpr, f.center[1] * dpr);
      gl.uniform2f(U.gaze, f.gaze[0] * dpr, f.gaze[1] * dpr);
      gl.uniform1f(U.h, canvas.height);
      gl.uniform1f(U.eye, f.eyeR * dpr);
      gl.uniform1f(U.pupil, f.pupilR * dpr);
      gl.uniform1f(U.retinaR, f.retinaR * dpr);
      gl.uniform1f(U.retinaOp, f.retinaOpacity);
      gl.uniform1f(U.px, 1);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
  };
}
