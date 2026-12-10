// Los grupos del panel Editar (como Lightroom) y qué ajustes toca cada uno. El ojo de un grupo lo apaga
// para comparar: se dibuja con esos ajustes en su valor por defecto, sin tocar la receta.
import type { Settings } from "./params";

type Part = { panel: keyof Settings; keys?: string[] };   // sin keys: el panel entero

export const GROUPS: Record<string, { title: string; parts: Part[] }> = {
  luz: { title: "Luz", parts: [{ panel: "basic", keys: ["exposure", "contrast", "highlights", "shadows", "whites", "blacks"] }, { panel: "curve" }] },
  color: { title: "Color", parts: [{ panel: "basic", keys: ["temp", "tint", "vibrance", "saturation", "treatment"] }, { panel: "hsl" }, { panel: "grading" }] },
  efectos: { title: "Efectos", parts: [{ panel: "basic", keys: ["texture", "clarity", "dehaze"] }, { panel: "effects" }] },
  detalle: { title: "Detalle", parts: [{ panel: "detail" }] },
  optica: { title: "Óptica", parts: [{ panel: "optics" }] },
  calibracion: { title: "Calibración", parts: [{ panel: "calibration" }] },
  recorte: { title: "Recortar y girar", parts: [{ panel: "geometry", keys: ["crop_l", "crop_t", "crop_r", "crop_b", "turn", "flip_h", "flip_v"] }] },
  geometria: { title: "Geometría", parts: [{ panel: "geometry", keys: ["rotate", "vertical", "horizontal", "scale"] }] },
};

const pick = (s: Settings, p: Part) => {
  const v = s[p.panel] as Record<string, unknown>;
  return JSON.stringify(p.keys ? p.keys.map((k) => v[k]) : v);
};

export const groupChanged = (s: Settings, d: Settings, g: string) => GROUPS[g].parts.some((p) => pick(s, p) !== pick(d, p));

export function resetGroup(s: Settings, d: Settings, g: string) {
  for (const p of GROUPS[g].parts) {
    const to = s[p.panel] as Record<string, unknown>, from = structuredClone(d[p.panel]) as Record<string, unknown>;
    if (p.keys) for (const k of p.keys) to[k] = from[k];
    else (s as Record<string, unknown>)[p.panel] = from;
  }
}

export function effective(s: Settings, d: Settings, hidden: string[]): Settings {
  if (!hidden.length) return s;
  const out = structuredClone(s);
  for (const g of hidden) resetGroup(out, d, g);
  return out;
}
