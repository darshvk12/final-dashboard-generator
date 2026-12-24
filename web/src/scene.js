/* The whole idea in one scene: a storm of spreadsheet cells (0) settles into a sheet (1), the wrong ones are
   corrected (2), the rows stack into a 3D chart (3) and that turns into the dashboard's flat chart (4).
   One instanced box, animated in the vertex shader. No library. */

// Sales by month and category of server/samples/sample_sales.csv after cleaning, in dollars.
const SALES = [[592, 94, 149, 14], [4849, 1961, 61, 130], [7015, 1700, 504, 255], [11446, 1455, 1108, 403], [9646, 2999, 722, 317], [18203, 4464, 1355, 422], [17649, 5400, 1028, 560], [24257, 4761, 1617, 250], [24072, 7913, 1657, 1057], [27456, 8918, 2838, 1100], [47129, 10692, 2923, 983], [57229, 16072, 4033, 1750], [40622, 11003, 2751, 1065], [43807, 9763, 2086, 1388], [47952, 12486, 3550, 1153], [58372, 12852, 3600, 1331], [54896, 15560, 3559, 1602], [70380, 13466, 3843, 1747], [58825, 16852, 3904, 1633], [63134, 14201, 3426, 1392], [41279, 8879, 3709, 1117], [35315, 6015, 1349, 989], [28052, 6559, 961, 450], [9445, 2891, 759, 344]];
const WRONG = [['25/01/24', '25 Jan 2024'], ['NORTH', 'North'], ['$1,240.00', '1,240'], ['N/A', 'empty'], ['  south', 'South'], ['1.240,50', '1,240.5'], ['#REF!', 'empty'], ['($85.20)', '-85.2'], ['west ', 'West'], ['31-12-23', '31 Dec 2023'], ['$ 640', '640'], ['-', 'empty'], ['Furnture', 'Furniture'], ['TOTAL', 'Total'], ['1,815.00$', '1,815'], ['eAsT', 'East']];
const RIGHT = ['North', '1,320', 'Online', 'Desk Lamp', '985.5', 'Store', '28 Jan 2024', 'East', '41.37', 'Furniture', '760', 'Partner', 'USB Hub', '167.34', 'SO-11629', 'Home', '4', 'West', '26 Jan 2024', '212.9', 'Bookshelf', 'South', 'SO-10102', '58.12', 'Webcam', '2', 'Electronics', '1,046', '3 Apr 2023', '19.95', 'Pen Pack', '332.7', 'SO-10877', 'Wall Clock', '12', 'Stationery', '74.6', 'Office Chair', '17 Sep 2023', '508', 'Monitor Arm', '1', '96.4', 'SO-12031', 'Notebook', '2,140', '9 Jun 2024', '33.8'];

const VERT = `#version 300 es
precision highp float;
in vec3 aPos, aNor;
in vec4 aSeed, aSheet, aSky, aFlat;
uniform mat4 uVP;
uniform float uP, uT, uIntro, uTall, uSkyTall;
uniform vec2 uMouse;
uniform vec3 uEye;
out vec2 vUv; out float vShade, vFace, vBad, vFixed, vGlow, vText, vDist; flat out float vLabel; out vec3 vSeries;
const float TAU = 6.28318;
float ease(float x) { x = clamp(x, 0., 1.); return x * x * x * (x * (x * 6. - 15.) + 10.); }
float part(float p, float d, float s) { return ease(p * (1. + s) - d * s); }
vec3 turn(vec3 v, vec3 k, float a) { return v * cos(a) + cross(k, v) * sin(a) + k * dot(k, v) * (1. - cos(a)); }
vec3 series(float s, float flatten) {
  if (s < .5) return vec3(0., .29, .2);
  if (s < 1.5) return vec3(1., .82, .25);
  if (s < 2.5) return mix(vec3(1.), vec3(.25, .44, .88), flatten);
  return vec3(1., .38, .22);
}
void main() {
  float flag = aSheet.w;
  float t1 = part(uP, aSeed.w, .9), t3 = part(uP - 2., aSky.y * .6 + aSeed.x * .4, .9), t4 = part(uP - 3., aFlat.z, 1.2);
  float scan = mix(-30., 30., clamp((uP - 1.) / .92, 0., 1.));
  float fixedNow = uP <= 1. ? 0. : smoothstep(0., 2.6, scan - aSheet.x);
  if (uP >= 1.92) fixedNow = 1.;
  float bad = flag > .5 && flag < 1.5 ? 1. : 0., gone = flag > 1.5 ? 1. : 0.;

  float r = 3.5 + 19. * sqrt(aSeed.x);
  float a = aSeed.y * TAU + uT * (.12 + 1.5 / r);
  vec3 storm = vec3(cos(a) * r, (aSeed.z - .5) * 27. + sin(uT * .5 + aSeed.w * TAU) * 1.4, sin(a) * r * .85 - 3.);
  float burst = ease(uIntro);
  storm *= mix(.03, 1., burst);

  vec3 sheet = vec3(aSheet.xy, 0.);
  sheet.y += aSheet.z * ease((uP - 1.75) * 5.);
  sheet.z += exp(-pow((scan - aSheet.x) * .55, 2.)) * 1.1 * step(1.001, uP) * step(uP, 1.95);
  float fall = gone * fixedNow;
  sheet += vec3(0., -14. * fall * fall, 7. * fall);
  vec3 sky = vec3(aSky.x, aSky.y * 157. * .1 * uSkyTall - 6., aSky.z);
  vec3 plain = vec3(aFlat.x, aFlat.y * uTall, 0.);

  vec3 at = mix(storm, sheet, t1);
  at = mix(at, sky, t3) + (aSeed.xyz - .5) * vec3(16., 10., 22.) * sin(3.14159 * t3);
  at = mix(at, plain, t4) + vec3(0., 0., (aSeed.x) * 6.) * sin(3.14159 * t4);

  vec3 size = mix(vec3(2., .5, .05) * (.55 + aSeed.w * .95), vec3(2., .5, .05), t1);
  size = mix(size, vec3(1.15, .1 * uSkyTall, 1.7), t3);
  size = mix(size, vec3(1.36, .0752 * uTall, .4), t4);
  size *= 1. - gone * max(fall, step(1.95, uP));

  vec3 axis = normalize(aSeed.xyz - .5 + vec3(.01));
  float spin = (1. - t1) * (2.6 * sin(uT * (.25 + aSeed.x * .5) + aSeed.z * TAU) + (1. - burst) * 9.);
  float flip = bad * TAU * .5 * 2. * fixedNow * (1. - t3) + fall * 3. + sin(3.14159 * t3) * (aSeed.y - .5) * 9.;
  vec3 v = turn(turn(aPos * size, vec3(1., 0., 0.), flip), axis, spin);
  vec3 n = turn(turn(aNor, vec3(1., 0., 0.), flip), axis, spin);
  vec3 world = at + v;
  vec4 c = uVP * vec4(world, 1.);
  vec2 away = c.xy / c.w - uMouse;
  c.xy += normalize(away + .0001) * exp(-dot(away, away) * 7.) * .2 * c.w * (1. - t1) * burst;
  gl_Position = c;

  vUv = vec2(aNor.z < 0. ? .5 - aPos.x : aPos.x + .5, .5 - aPos.y);
  vShade = .86 + .2 * dot(normalize(n), normalize(vec3(.35, .75, .6)));
  vFace = abs(aNor.z);
  vBad = max(bad, gone); vFixed = fixedNow; vText = 1. - clamp(t3 * 2.5, 0., 1.);
  vGlow = exp(-pow((scan - aSheet.x) * .8, 2.)) * step(1.001, uP) * step(uP, 1.95);
  vLabel = aFlat.w + (fixedNow > .5 ? 64. : 0.);
  vSeries = mix(vec3(-1.), series(aSky.w, t4), 1.);
  vDist = distance(world, uEye);
}`;

const FRAG = `#version 300 es
precision highp float;
in vec2 vUv; in float vShade, vFace, vBad, vFixed, vGlow, vText, vDist; flat in float vLabel; in vec3 vSeries;
uniform sampler2D uAtlas; uniform vec3 uBg; uniform float uFar, uP;
out vec4 o;
void main() {
  vec3 ink = vec3(.05, .125, .1);
  vec3 wrong = vec3(.86, .15, .06), right = vec3(.72, .96, .84);
  vec3 base = mix(vec3(1.), mix(wrong, right, step(.5, vFixed)), vBad);
  vec3 word = mix(ink, mix(vec3(1.), vec3(0., .34, .22), step(.5, vFixed)), vBad);
  vec2 at = (vec2(mod(vLabel, 8.), floor(vLabel / 8.)) + vUv) / vec2(8., 16.);
  float mask = texture(uAtlas, at).r * vFace * vText;
  float edge = smoothstep(0., .02, vUv.x) * smoothstep(0., .02, 1. - vUv.x) * smoothstep(0., .07, vUv.y) * smoothstep(0., .07, 1. - vUv.y);
  vec3 cell = mix(mix(base * .86, base, edge), word, mask);
  cell = mix(cell, vec3(.1, .86, .55), vGlow * .65 * (1. - mask) * mix(1., step(.5, vFixed), vBad));
  vec3 block = vSeries * mix(.9, 1., smoothstep(0., .25, vUv.y));
  vec3 col = mix(block, cell, vText) * vShade * 1.02;
  o = vec4(mix(min(col, 1.), uBg, clamp((vDist - uFar) / (uFar * 1.1), 0., .86)), 1.);
}`;

const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
const WORLD = ['#ff5a36', '#ffd9c7', '#e4f6ec', '#19cf87', '#dff6ea'].map(hex);
// Eye, target, how much a narrow screen moves the camera back, distance where cells start to fade.
const CAM = [[[0, 0, 25], [0, 0, 0], .1, 16], [[-15, -13, 23], [1, 1, 0], .3, 30], [[9, -5, 25], [2, 0, 0], .3, 34], [[27, 13, 33], [0, 1, 0], .8, 62], [[0, 9, 44], [0, 9, 0], 1, 90]];

const sub = (a, b) => a.map((x, i) => x - b[i]);
const norm = (a) => { const l = Math.hypot(...a) || 1; return a.map((x) => x / l); };
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const lerp = (a, b, t) => (Array.isArray(a) ? a.map((x, i) => x + (b[i] - x) * t) : a + (b - a) * t);
const smooth = (t) => t * t * (3 - 2 * t);

function camera(eye, target, aspect) {
  const f = 1 / Math.tan((40 * Math.PI) / 360);
  const z = norm(sub(eye, target)); const x = norm(cross([0, 1, 0], z)); const y = cross(z, x);
  const [near, far] = [0.5, 400];
  const [A, B] = [(far + near) / (near - far), (2 * far * near) / (near - far)];
  const t = [-dot(x, eye), -dot(y, eye), -dot(z, eye)];
  const m = new Float32Array(16);
  for (let c = 0; c < 3; c++) { m[c * 4] = (f / aspect) * x[c]; m[c * 4 + 1] = f * y[c]; m[c * 4 + 2] = A * z[c]; m[c * 4 + 3] = -z[c]; }
  m[12] = (f / aspect) * t[0]; m[13] = f * t[1]; m[14] = A * t[2] + B; m[15] = -t[2];
  return m;
}

function build(unit) {
  const rows = [];
  let seed = 7;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  SALES.forEach((month, m) => {
    let base = 0;
    month.forEach((v, s) => {
      const n = Math.round(v / unit);
      for (let k = 0; k < n; k++) rows.push({ sky: [(m - 11.5) * 1.5, (k * unit) / 450 / 157, (s - 1.5) * 2.7, s], flat: [(m - 11.5) * 1.78, ((base + k) * unit) / 450 * 0.075, m / 24] });
      base += n;
    });
  });
  // Shuffled so neighbouring cells don't land in the same bar.
  for (let i = rows.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [rows[i], rows[j]] = [rows[j], rows[i]]; }
  const cols = unit > 450 ? 26 : 38;
  const lost = cols * 2; // two repeated rows that get removed
  const total = rows.length + lost;
  const lines = Math.ceil(total / cols);
  const dead = [Math.floor(lines / 2) - 4, Math.floor(lines / 2) + 4];
  const data = new Float32Array(total * 16);
  let next = 0;
  for (let i = 0; i < total; i++) {
    const [c, l] = [i % cols, Math.floor(i / cols)];
    const gone = dead.includes(l);
    const r = gone ? { sky: [0, 0, 0, 0], flat: [0, 0, 0] } : rows[next++] || { sky: [0, 0, 0, 0], flat: [0, 0, 0] };
    const bad = !gone && rnd() < 0.15;
    const label = bad ? Math.floor(rnd() * 16) : 16 + Math.floor(rnd() * 48);
    data.set([rnd(), rnd(), rnd(), rnd(), (c - (cols - 1) / 2) * 2.08, ((lines - 1) / 2 - l) * 0.57, dead.filter((x) => x < l).length * 0.57, gone ? 2 : bad ? 1 : 0, ...r.sky, ...r.flat, label], i * 16);
  }
  return { data, total };
}

function box() {
  const out = [];
  [[0, 1, 2, 1], [0, 1, 2, -1], [1, 2, 0, 1], [1, 2, 0, -1], [2, 0, 1, 1], [2, 0, 1, -1]].forEach(([u, v, w, s]) => {
    [[-1, -1], [1, -1], [1, 1], [-1, -1], [1, 1], [-1, 1]].forEach(([a, b]) => {
      const p = [0, 0, 0]; const n = [0, 0, 0];
      p[u] = a / 2; p[v] = b / 2; p[w] = s / 2; n[w] = s;
      out.push(...p, ...n);
    });
  });
  return new Float32Array(out);
}

function atlas() {
  const c = document.createElement('canvas');
  c.width = 2048; c.height = 1024;
  const g = c.getContext('2d');
  g.fillStyle = '#000'; g.fillRect(0, 0, 2048, 1024);
  g.fillStyle = '#fff'; g.textBaseline = 'middle'; g.font = '600 34px "Archivo Variable", sans-serif';
  for (let i = 0; i < 128; i++) {
    const k = i % 64;
    const text = k < 16 ? WRONG[k][i < 64 ? 0 : 1] : RIGHT[k - 16];
    g.fillText(text, (i % 8) * 256 + 18, Math.floor(i / 8) * 64 + 34, 224);
  }
  return c;
}

/** Runs the scene on a canvas. `where(seconds)` gives the step to show, `onFrame({ p, rect })` follows along. Returns stop(). */
export function runCells(canvas, where, onFrame = () => {}) {
  const quiet = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const gl = canvas.getContext('webgl2', { antialias: true, alpha: false, powerPreference: 'high-performance' });
  const small = Math.min(window.innerWidth, window.innerHeight) < 640;
  let prog; let u; let count = 0;
  if (gl) {
    prog = gl.createProgram();
    [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]].forEach(([type, src]) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s)); gl.attachShader(prog, s); });
    gl.linkProgram(prog); gl.useProgram(prog);
    u = Object.fromEntries(['uVP', 'uP', 'uT', 'uIntro', 'uTall', 'uSkyTall', 'uMouse', 'uEye', 'uBg', 'uFar', 'uAtlas'].map((n) => [n, gl.getUniformLocation(prog, n)]));
    const { data, total } = build(small ? 900 : 450);
    count = total;
    const attr = (name, size, stride, offset, each) => { const l = gl.getAttribLocation(prog, name); if (l < 0) return; gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, size, gl.FLOAT, false, stride * 4, offset * 4); gl.vertexAttribDivisor(l, each); };
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, box(), gl.STATIC_DRAW);
    attr('aPos', 3, 6, 0, 0); attr('aNor', 3, 6, 3, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    attr('aSeed', 4, 16, 0, 1); attr('aSheet', 4, 16, 4, 1); attr('aSky', 4, 16, 8, 1); attr('aFlat', 4, 16, 12, 1);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    const paint = () => { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, atlas()); gl.generateMipmap(gl.TEXTURE_2D); };
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    const sharp = gl.getExtension('EXT_texture_filter_anisotropic');
    if (sharp) gl.texParameteri(gl.TEXTURE_2D, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 8);
    paint();
    document.fonts?.load('600 34px "Archivo Variable"').then(() => !gl.isContextLost() && paint(), () => {});
    gl.enable(gl.DEPTH_TEST);
  }

  let raf = 0; let last = 0; let time = 0; let p = null; let intro = quiet ? 1 : 0; let seen = true; let density = Math.min(window.devicePixelRatio || 1, 1.75); let slow = 0;
  const mouse = [9, 9]; const look = [0, 0]; const aim = [0, 0];
  const move = (e) => { const r = canvas.getBoundingClientRect(); mouse[0] = ((e.clientX - r.left) / r.width) * 2 - 1; mouse[1] = 1 - ((e.clientY - r.top) / r.height) * 2; if (e.pointerType === 'mouse' && !quiet) { aim[0] = mouse[0]; aim[1] = mouse[1]; } };
  const frame = (now) => {
    raf = seen && !document.hidden ? requestAnimationFrame(frame) : 0;
    const gap = last ? (now - last) / 1000 : 0.016; last = now;
    const dt = Math.min(gap, 0.05);
    time += dt; intro = Math.min(1, intro + Math.min(gap, 1) / 1.7);
    const goal = where(time);
    if (p === null) p = goal;
    p = quiet ? Math.round(goal) : Math.abs(goal - p) < 0.0005 ? goal : p + (goal - p) * (1 - Math.exp(-Math.min(gap, 0.3) * 8));
    // A slow device gets fewer pixels rather than fewer frames.
    if (gap > 0.026 && gap < 0.2) { if (++slow > 45 && density > 0.8) { density = Math.max(0.75, density * 0.75); slow = 0; } } else slow = Math.max(0, slow - 1);
    const [w, h] = [canvas.clientWidth, canvas.clientHeight];
    if (!w || !h) return;
    const aspect = w / h;
    const wide = Math.max(1, 1.45 / aspect);
    let rect = null;
    if (gl && !gl.isContextLost()) {
      const [pw, ph] = [Math.round(w * density), Math.round(h * density)];
      if (canvas.width !== pw || canvas.height !== ph) { canvas.width = pw; canvas.height = ph; }
      const i = Math.min(3, Math.floor(p)); const t = smooth(p - i);
      const [a, b] = [CAM[i], CAM[i + 1]];
      const key = (c) => { const back = 1 + (wide - 1) * c[2]; const goalY = c === CAM[4] ? c[1].map((x) => x * wide) : c[1]; return [goalY.map((x, k) => x + (c[0][k] - c[1][k]) * back), goalY]; };
      const [ka, kb] = [key(a), key(b)];
      let eye = lerp(ka[0], kb[0], t); const target = lerp(ka[1], kb[1], t);
      look[0] += (aim[0] - look[0]) * dt * 3; look[1] += (aim[1] - look[1]) * dt * 3;
      const loose = 1 - smooth(Math.max(0, Math.min(1, p - 3)));
      eye = [eye[0] + look[0] * 3 * loose + (quiet ? 0 : Math.sin(time * 0.2)) * loose, eye[1] + look[1] * 2 * loose, eye[2]];
      const vp = camera(eye, target, aspect);
      const bg = lerp(WORLD[i], WORLD[i + 1], t);
      gl.viewport(0, 0, pw, ph); gl.clearColor(...bg, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.uniformMatrix4fv(u.uVP, false, vp); gl.uniform1f(u.uP, p); gl.uniform1f(u.uT, quiet ? 3 : time); gl.uniform1f(u.uIntro, intro);
      gl.uniform1f(u.uTall, wide); gl.uniform1f(u.uSkyTall, Math.sqrt(wide)); gl.uniform2f(u.uMouse, ...mouse); gl.uniform3f(u.uEye, ...eye); gl.uniform3f(u.uBg, ...bg); gl.uniform1f(u.uFar, lerp(a[3], b[3], t) * (1 + (wide - 1) * 0.8 * Math.min(1, p / 3)));
      gl.drawArraysInstanced(gl.TRIANGLES, 0, 36, count);
      const flat = (x, y) => { const q = vp[3] * x + vp[7] * y + vp[15]; return [((vp[0] * x + vp[4] * y + vp[12]) / q * 0.5 + 0.5) * w, (0.5 - (vp[1] * x + vp[5] * y + vp[13]) / q * 0.5) * h]; };
      if (p > 3) { const [l, base] = flat(-21.4, 0); const [r, top] = flat(21.4, 15 * wide); rect = { l, r, top, base }; }
    }
    onFrame({ p, rect });
  };
  const wake = () => { if (!raf && seen && !document.hidden) { last = 0; raf = requestAnimationFrame(frame); } };
  const eyeOn = new IntersectionObserver(([e]) => { seen = e.isIntersecting; wake(); });
  eyeOn.observe(canvas);
  window.addEventListener('pointermove', move, { passive: true });
  document.addEventListener('visibilitychange', wake);
  wake();
  return () => {
    cancelAnimationFrame(raf); raf = 0; seen = false;
    eyeOn.disconnect(); window.removeEventListener('pointermove', move); document.removeEventListener('visibilitychange', wake);
    gl?.getExtension('WEBGL_lose_context')?.loseContext();
  };
}
