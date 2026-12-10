// Gemelo de params() y curve_lut() de backend/uku/core/develop.py: de los ajustes a los uniforms del shader.
// Si cambias algo aquí, cámbialo allá (y al revés). La prueba de paridad compara los dos revelados.

export type Pts = [number, number][];
export type Zone = { hue: number; sat: number; lum: number };
// Un trazo del pincel corrector (como en backend/uku/core/retouch.py): en 0-1 de la foto sin girar ni recortar.
export type SpotMode = "heal" | "clone" | "ai";
export type Spot = { mode: SpotMode; pts: [number, number][]; r: number; dx: number; dy: number; feather: number; opacity: number; id?: string };
export type Settings = {
  retouch?: Spot[];
  basic: Record<string, number> & { treatment?: unknown; profile?: unknown };
  curve: Record<string, number> & { points?: unknown };
  hsl: { hue: number[]; sat: number[]; lum: number[] };
  grading: Record<string, number> & Partial<Record<"shadows" | "midtones" | "highlights" | "global", unknown>>;
  detail: Record<string, number>;
  optics: Record<string, number>;
  geometry: Record<string, number>;
  effects: Record<string, number>;
  calibration: Record<string, number>;
};
export const treatment = (s: Settings) => s.basic.treatment as unknown as "color" | "bw";
export const profile = (s: Settings) => s.basic.profile as unknown as "uku" | "lineal";
export const points = (s: Settings) => s.curve.points as unknown as Record<"rgb" | "r" | "g" | "b", Pts>;
export const zone = (s: Settings, z: string) => (s.grading as unknown as Record<string, Zone>)[z];

export const LUMA = [0.2627, 0.678, 0.0593];
export const LUMA709 = [0.2126, 0.7152, 0.0722];
export const REF_EDGE = 2560;
export const LUT_SIZE = 256;
export const ZONES = ["shadows", "midtones", "highlights", "global"] as const;

const dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));

export function hsv2rgb(h: number, s: number, v: number): number[] {
  return [0, 4, 2].map((o) => {
    const k = (((h / 60 + o) % 6) + 6) % 6;
    const c = clamp(Math.abs(k - 3) - 1, 0, 1);
    return v * (1 + (c - 1) * s);
  });
}

export function curveLut(pts: Pts, n = LUT_SIZE): number[] {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const k = xs.length;
  const d: number[] = [];
  for (let i = 0; i < k - 1; i++) d.push((ys[i + 1] - ys[i]) / Math.max(xs[i + 1] - xs[i], 1e-9));
  const m = new Array(k).fill(0);
  m[0] = d[0];
  m[k - 1] = d[k - 2];
  for (let i = 1; i < k - 1; i++) m[i] = d[i - 1] * d[i] > 0 ? (d[i - 1] + d[i]) / 2 : 0;
  for (let i = 0; i < k - 1; i++) {
    if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
    const a = m[i] / d[i], b = m[i + 1] / d[i];
    if (a * a + b * b > 9) {
      const t = 3 / Math.sqrt(a * a + b * b);
      m[i] = t * a * d[i];
      m[i + 1] = t * b * d[i];
    }
  }
  const out: number[] = [];
  let seg = 0;
  for (let j = 0; j < n; j++) {
    const x = j / (n - 1);
    while (seg < k - 2 && x > xs[seg + 1]) seg++;
    const h = Math.max(xs[seg + 1] - xs[seg], 1e-9);
    const t = clamp((x - xs[seg]) / h, 0, 1);
    const t2 = t * t, t3 = t2 * t;
    const y = (2 * t3 - 3 * t2 + 1) * ys[seg] + (t3 - 2 * t2 + t) * h * m[seg]
      + (-2 * t3 + 3 * t2) * ys[seg + 1] + (t3 - t2) * h * m[seg + 1];
    out.push(clamp(y, 0, 1));
  }
  return out;
}

export const isIdentityCurve = (p: Pts) => p.length === 2 && p[0][0] === 0 && p[0][1] === 0 && p[1][0] === 1 && p[1][1] === 1;

// Columnas = adónde va cada primario. Filas normalizadas a 1: el blanco sigue blanco. Devuelve filas.
export function calibrationMatrix(c: Record<string, number>): number[][] {
  const cols = (["red", "green", "blue"] as const).map((name, i) => {
    const h = c[`${name}_hue`] / 100, s = c[`${name}_sat`] / 100;
    const v = [0, 0, 0];
    v[i] = 1;
    v[(i + 1) % 3] += 0.25 * Math.max(h, 0);
    v[(i + 2) % 3] += 0.25 * Math.max(-h, 0);
    const g = dot(v, LUMA);
    return v.map((x) => g + (x - g) * (1 + 0.5 * s));
  });
  const rows = [0, 1, 2].map((r) => [cols[0][r], cols[1][r], cols[2][r]]);
  return rows.map((row) => { const sum = row[0] + row[1] + row[2]; return row.map((x) => x / sum); });
}

export type Params = ReturnType<typeof params>;

export const frameIdentity = (ge: Settings["geometry"]) =>
  !(ge.turn ?? 0) && !ge.flip_h && !ge.flip_v && (ge.crop_l ?? 0) === 0 && (ge.crop_t ?? 0) === 0
  && (ge.crop_r ?? 1) === 1 && (ge.crop_b ?? 1) === 1;

// Tamaño de la salida (girada y recortada) para una foto de w × h: frame() en develop.py, mismo redondeo.
export function frameSize(s: Settings, w: number, h: number) {
  const ge = s.geometry, turn = ((Math.round(ge.turn ?? 0) % 4) + 4) % 4;
  const [wo, ho] = turn % 2 ? [h, w] : [w, h];
  const cw = (ge.crop_r ?? 1) - (ge.crop_l ?? 0), ch = (ge.crop_b ?? 1) - (ge.crop_t ?? 0);
  return { wo, ho, w: Math.max(1, Math.floor(wo * cw + 0.5)), h: Math.max(1, Math.floor(ho * ch + 0.5)) };
}

export function params(s: Settings) {
  const b = s.basic, cu = s.curve, de = s.detail, op = s.optics, ge = s.geometry, ef = s.effects, gr = s.grading;
  const T = b.temp / 100, N = b.tint / 100;
  // pasos de rojo/azul y de verde: fino cerca del centro y, en los extremos, tanto como Lightroom (igual que develop.py)
  const st = 0.5 * T + 0.5 * T ** 3, sn = 0.5 * N + 0.5 * N ** 3;
  let wb = [2 ** st, 2 ** -sn, 2 ** -st];
  const wl = dot(wb, LUMA);
  wb = wb.map((x) => x / wl);
  const ev = 2 ** b.exposure;
  const pts = points(s);
  const lut = new Float32Array(LUT_SIZE * 4);
  (["rgb", "r", "g", "b"] as const).forEach((c, ci) => curveLut(pts[c]).forEach((v, j) => { lut[j * 4 + ci] = v; }));
  const zonesGrade = ZONES.map((z) => {
    const zz = zone(s, z);
    const c = hsv2rgb(zz.hue, 1, 1);
    const l = dot(c, LUMA709);
    return { tint: c.map((x) => (x - l) * zz.sat / 100 * 0.25), lum: zz.lum / 100 * 0.2 };
  });
  const hsl = s.hsl;
  return {
    gain: wb.map((x) => x * ev), ev,
    cal: calibrationMatrix(s.calibration),
    lensV: op.vignetting / 100, lensM: op.vign_mid / 100,
    scale: ge.scale / 100, rot: (ge.rotate * Math.PI) / 180, vert: ge.vertical / 100, horiz: ge.horizontal / 100,
    dist: op.distortion / 100, caR: op.ca_red / 100, caB: op.ca_blue / 100,
    turn: ((Math.round(ge.turn ?? 0) % 4) + 4) % 4, flip: [ge.flip_h ? 1 : 0, ge.flip_v ? 1 : 0],
    crop: [ge.crop_l ?? 0, ge.crop_t ?? 0, ge.crop_r ?? 1, ge.crop_b ?? 1],
    geoIdent: ge.scale === 100 && !ge.rotate && !ge.vertical && !ge.horizontal && !op.distortion && !op.ca_red && !op.ca_blue
      && frameIdentity(ge),
    nrC: de.nr_color / 100, nrCd: de.nr_color_detail / 100, nrL: de.nr_luma / 100, nrLd: de.nr_luma_detail / 100,
    sharp: de.sharpen / 100, sharpMix: clamp((de.radius - 0.5) / 2.5, 0, 1) * 0.5,
    sharpLim: 0.05 + 0.5 * de.sharp_detail / 100, mask: de.masking / 100,
    texture: b.texture / 100, clarity: b.clarity / 100, haze: 0.35 * b.dehaze / 100,
    bp: -0.05 * b.blacks / 100, wp: 1 - 0.25 * b.whites / 100,
    shadows: b.shadows / 100, highlights: b.highlights / 100, contrast: b.contrast / 100,
    profile: profile(s) === "uku" ? 1 : 0,
    zones: [cu.shadows / 100, cu.darks / 100, cu.lights / 100, cu.highlights / 100],
    splits: [cu.split1 / 100, cu.split2 / 100, cu.split3 / 100],
    lut, curveRgb: !isIdentityCurve(pts.rgb), curveCh: !isIdentityCurve(pts.r) || !isIdentityCurve(pts.g) || !isIdentityCurve(pts.b),
    sat: b.saturation / 100, vib: b.vibrance / 100,
    hslH: hsl.hue.map((v) => v / 100), hslS: hsl.sat.map((v) => v / 100), hslL: hsl.lum.map((v) => v / 100),
    hslOn: [...hsl.hue, ...hsl.sat, ...hsl.lum].some((v) => v !== 0),
    bw: treatment(s) === "bw",
    gradeOn: ZONES.some((z) => zone(s, z).sat !== 0 || zone(s, z).lum !== 0),
    zonesGrade,
    gradeSplit: 0.5 - 0.3 * gr.balance / 100, gradeWidth: 0.15 + 0.6 * gr.blending / 100,
    vig: ef.vignette / 100, vigMid: ef.vig_mid / 100, vigRound: ef.vig_round / 100, vigFeather: ef.vig_feather / 100,
    grain: ef.grain / 100, grainSize: ef.grain_size / 100, grainRough: ef.grain_rough / 100,
  };
}

// De un punto de la salida (u, v en 0-1) al punto de la foto de donde sale: lo mismo que el comienzo del shader
// (sin la aberración cromática, que mueve menos de un 0,2 %). Sirve para saber qué pedazo pedir al hacer zoom.
export function sourcePoint(s: Settings, w: number, h: number, u: number, v: number): [number, number] {
  const P = params(s);
  if (P.geoIdent) return [u, v];
  const odd = P.turn % 2 === 1;
  const W = odd ? h : w, H = odd ? w : h, M = Math.max(W, H);
  const uf = P.crop[0] + u * (P.crop[2] - P.crop[0]), vf = P.crop[1] + v * (P.crop[3] - P.crop[1]);
  let x = (uf - 0.5) * (W / M) / P.scale, y = (vf - 0.5) * (H / M) / P.scale;
  const c = Math.cos(P.rot), sn = Math.sin(P.rot);
  const x1 = c * x + sn * y, y1 = -sn * x + c * y;
  x = x1 * (1 + 0.6 * P.vert * y1);
  y = y1 * (1 + 0.6 * P.horiz * x1);
  const f = 1 + 0.12 * P.dist * 4 * (x * x + y * y);
  let qx = x * f * M / W + 0.5, qy = y * f * M / H + 0.5;
  if (P.flip[0]) qx = 1 - qx;
  if (P.flip[1]) qy = 1 - qy;
  if (P.turn === 1) return [qy, 1 - qx];
  if (P.turn === 2) return [1 - qx, 1 - qy];
  if (P.turn === 3) return [1 - qy, qx];
  return [qx, qy];
}

// Al revés que sourcePoint: de un punto de la foto (x, y en 0-1) a dónde se ve en la salida (u, v). Con giros o
// geometría no hay fórmula cerrada: Newton con derivadas numéricas (converge en pocos pasos, es casi afín).
export function outputPoint(s: Settings, w: number, h: number, x: number, y: number): [number, number] {
  if (params(s).geoIdent) return [x, y];
  let u = 0.5, v = 0.5;
  const e = 1e-4;
  for (let i = 0; i < 12; i++) {
    const [fx, fy] = sourcePoint(s, w, h, u, v);
    const rx = fx - x, ry = fy - y;
    if (Math.abs(rx) + Math.abs(ry) < 1e-7) break;
    const [ax, ay] = sourcePoint(s, w, h, u + e, v), [bx, by] = sourcePoint(s, w, h, u, v + e);
    const j11 = (ax - fx) / e, j21 = (ay - fy) / e, j12 = (bx - fx) / e, j22 = (by - fy) / e;
    const det = j11 * j22 - j12 * j21;
    if (Math.abs(det) < 1e-12) break;
    u -= (j22 * rx - j12 * ry) / det;
    v -= (-j21 * rx + j11 * ry) / det;
  }
  return [u, v];
}
