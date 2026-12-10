// El recorte siempre dentro de la foto, como en Lightroom («Restringir a imagen»): al girar, enderezar o
// corregir la perspectiva, las esquinas del recorte nunca caen en lo negro de fuera.
import { frameSize, params, type Settings } from "./params";

export type Rect = { l: number; t: number; r: number; b: number };
// un poquito de tolerancia (≈ 2 píxeles del RAW): fuera del borde la textura repite el último píxel, no sale negro,
// y así el redondeo del recorte guardado no lo vuelve «fuera de la foto»
const EPS = 5e-4;

// Un punto del cuadro de salida (0-1, sin recorte) → el punto de la foto de donde sale (antes de voltear o girar
// 90°, que no cambian si cae dentro). Lo mismo que el comienzo del shader y que sourcePoint.
function mapper(s: Settings, wo: number, ho: number) {
  const P = params(s);
  const M = Math.max(wo, ho), c = Math.cos(P.rot), sn = Math.sin(P.rot);
  return (u: number, v: number): [number, number] => {
    let x = (u - 0.5) * (wo / M) / P.scale, y = (v - 0.5) * (ho / M) / P.scale;
    const x1 = c * x + sn * y, y1 = -sn * x + c * y;
    x = x1 * (1 + 0.6 * P.vert * y1);
    y = y1 * (1 + 0.6 * P.horiz * x1);
    const f = 1 + 0.12 * P.dist * 4 * (x * x + y * y);
    return [x * f * M / wo + 0.5, y * f * M / ho + 0.5];
  };
}

type Test = (c: Rect) => boolean;

// Cuánto se sale el recorte c de la foto (0 si cabe; si no, lo más que se sale una esquina o un lado, en 0-1 de
// la foto). También cuenta salirse del cuadro.
export function violation(s: Settings, wo: number, ho: number): (c: Rect) => number {
  const map = mapper(s, wo, ho);
  const out = (u: number, v: number) => {
    const [x, y] = map(u, v);
    return Math.max(0, -x, x - 1, -y, y - 1);
  };
  return (c) => {
    const mx = (c.l + c.r) / 2, my = (c.t + c.b) / 2;
    return Math.max(out(c.l, c.t), out(c.r, c.t), out(c.r, c.b), out(c.l, c.b), out(mx, c.t), out(mx, c.b), out(c.l, my), out(c.r, my),
      -c.l, -c.t, c.r - 1, c.b - 1, 0);
  };
}

// ¿El recorte c (en 0-1 del cuadro de salida) cae entero dentro de la foto con estos ajustes?
export function tester(s: Settings, wo: number, ho: number): Test {
  const map = mapper(s, wo, ho);
  const ok = (u: number, v: number) => {
    const [x, y] = map(u, v);
    return x >= -EPS && x <= 1 + EPS && y >= -EPS && y <= 1 + EPS;
  };
  return (c) => {
    const mx = (c.l + c.r) / 2, my = (c.t + c.b) / 2;
    // las esquinas y la mitad de cada lado (con perspectiva los lados ya no son rectos)
    return ok(c.l, c.t) && ok(c.r, c.t) && ok(c.r, c.b) && ok(c.l, c.b) && ok(mx, c.t) && ok(mx, c.b) && ok(c.l, my) && ok(c.r, my);
  };
}

const lerp = (a: Rect, b: Rect, t: number): Rect =>
  ({ l: a.l + (b.l - a.l) * t, t: a.t + (b.t - a.t) * t, r: a.r + (b.r - a.r) * t, b: a.b + (b.b - a.b) * t });

// Lo más lejos que se puede ir de `from` hacia `to` sin salirse de la foto.
export function toward(test: Test, from: Rect, to: Rect): Rect {
  if (test(to)) return to;
  if (!test(from)) from = fitInside(test, from);           // ya estaba fuera: se parte del más grande que cabe
  let lo = 0, hi = 1;
  for (let i = 0; i < 16; i++) { const m = (lo + hi) / 2; if (test(lerp(from, to, m))) lo = m; else hi = m; }
  return lerp(from, to, lo);
}

// El recorte más grande con el centro y la proporción de `c` que cabe en la foto (como el de Lightroom al girar:
// se achica desde el centro). Si ni el centro cabe, lo acerca al centro de la foto.
export function fitInside(test: Test, c: Rect): Rect {
  if (test(c)) return c;
  let cx = (c.l + c.r) / 2, cy = (c.t + c.b) / 2;
  const hw = (c.r - c.l) / 2, hh = (c.b - c.t) / 2;
  const at = (x: number, y: number, k: number): Rect => ({ l: x - hw * k, t: y - hh * k, r: x + hw * k, b: y + hh * k });
  if (!test(at(cx, cy, 1e-3))) {
    let lo = 0, hi = 1;           // cuánto acercarlo al centro
    for (let i = 0; i < 16; i++) {
      const m = (lo + hi) / 2;
      if (test(at(cx + (0.5 - cx) * m, cy + (0.5 - cy) * m, 1e-3))) hi = m; else lo = m;
    }
    cx += (0.5 - cx) * hi; cy += (0.5 - cy) * hi;
  }
  let lo = 0, hi = 1;
  for (let i = 0; i < 18; i++) { const m = (lo + hi) / 2; if (test(at(cx, cy, m))) lo = m; else hi = m; }
  return at(cx, cy, lo);
}

export const sameRect = (a: Rect, b: Rect) =>
  Math.abs(a.l - b.l) + Math.abs(a.t - b.t) + Math.abs(a.r - b.r) + Math.abs(a.b - b.b) < 1e-5;

export const cropOf = (s: Settings): Rect => {
  const g = s.geometry;
  return { l: g.crop_l ?? 0, t: g.crop_t ?? 0, r: g.crop_r ?? 1, b: g.crop_b ?? 1 };
};

// El tamaño del cuadro de salida (lo pone el visor) y el último recorte que hiciste a mano: al enderezar se parte
// de él, así que si vuelves el ángulo a 0 el recorte recupera su tamaño.
let dims = (_s: Settings) => ({ w: 0, h: 0 });
export const setDims = (fn: (s: Settings) => { w: number; h: number }) => { dims = fn; };
let base: Rect | null = null;
export const forgetBase = () => { base = null; };

const WARP = (s: Settings) => {
  const g = s.geometry;
  return [g.rotate, g.vertical, g.horizontal, g.scale, s.optics?.distortion ?? 0];
};

// Después de cada cambio: si cambió el giro, la perspectiva, la escala o la distorsión, el recorte se ajusta para
// quedar dentro de la foto; si cambiaste el recorte, ese es el nuevo punto de partida.
export function keepInside(prev: Settings, next: Settings) {
  const { w, h } = dims(next);
  if (!w || !h) return;
  const a = WARP(prev), b = WARP(next);
  const warped = a.some((v, i) => v !== b[i]);
  const was = cropOf(prev), now = cropOf(next);
  if (!warped) {
    if (!sameRect(was, now)) base = now;
    return;
  }
  if (!sameRect(was, now)) base = now;       // giro y recorte a la vez (restablecer): manda el recorte nuevo
  base ??= was;
  const fit = fitInside(tester(next, w, h), base);
  const g = next.geometry;
  g.crop_l = +fit.l.toFixed(5); g.crop_t = +fit.t.toFixed(5); g.crop_r = +fit.r.toFixed(5); g.crop_b = +fit.b.toFixed(5);
}

// El cuadro de salida entero (girado 90° si toca, sin recortar) para una foto de w × h.
export const fullFrame = (s: Settings, w: number, h: number) => {
  const f = frameSize(s, w, h);
  return { w: f.wo, h: f.ho };
};

// Mover la foto debajo del recorte, como Lightroom: si a donde la llevas el recorte se saldría (por ejemplo contra
// el borde inclinado de una foto enderezada), se desliza por ese borde en vez de quedarse quieta. Parte siempre de
// donde está ahora (`from`) y busca el lugar más cerca de donde quieres llevarla sin salirse más de lo que ya se
// sale ahora (un recorte justo en el borde puede salirse una fracción de píxel): nunca salta hacia atrás ni se
// traba. Es una búsqueda por pasos en 16 direcciones que se van achicando (el lugar válido es convexo).
export function slide(viol: (c: Rect) => number, from: Rect, to: Rect, aspect = 1): Rect {
  const limit = Math.max(viol(from), EPS);
  const ok = (c: Rect) => viol(c) <= limit;
  if (ok(to)) return to;
  const at = (c: Rect, dx: number, dy: number): Rect => ({ l: c.l + dx, t: c.t + dy, r: c.r + dx, b: c.b + dy });
  // distancias en la misma escala en x y en y (el cuadro no es cuadrado)
  const dist = (c: Rect) => Math.hypot((c.l - to.l) * aspect, c.t - to.t);
  let pos = from;
  { // primero, en línea recta lo que se pueda
    let lo = 0, hi = 1;
    const lerpTo = (k: number) => at(from, (to.l - from.l) * k, (to.t - from.t) * k);
    for (let i = 0; i < 16; i++) { const m = (lo + hi) / 2; if (ok(lerpTo(m))) lo = m; else hi = m; }
    pos = lerpTo(lo);
  }
  let d = dist(pos), h = Math.max(d, 1e-3);
  const dirs = Array.from({ length: 16 }, (_, k) => [Math.cos((k * Math.PI) / 8), Math.sin((k * Math.PI) / 8)]);
  for (let it = 0; it < 80 && h > 2e-5; it++) {
    let best: Rect | null = null, bd = d;
    for (const [cx, cy] of dirs) {
      const c = at(pos, (h * cx) / aspect, h * cy);
      if (!ok(c)) continue;
      const dc = dist(c);
      if (dc < bd - 1e-9) { best = c; bd = dc; }
    }
    if (best) { pos = best; d = bd; } else h /= 2;
  }
  return pos;
}
