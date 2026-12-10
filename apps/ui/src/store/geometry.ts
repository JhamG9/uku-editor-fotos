// Girar 90° y voltear: un cambio de un golpe que va enseguida al historial. El recorte gira con la foto.
import type { Settings } from "../gl/params";
import { useDevelop } from "./develop";

type Geo = Settings["geometry"];

function now(fn: (ge: Geo) => void, label: string) {
  const { change, commit, settings } = useDevelop.getState();
  if (!settings) return;
  change((s) => fn(s.geometry), label);
  commit(label);
}

export function turnPhoto(dir: 1 | -1) {
  now((ge) => {
    const [l, t, r, b] = [ge.crop_l ?? 0, ge.crop_t ?? 0, ge.crop_r ?? 1, ge.crop_b ?? 1];
    // con un solo volteo, el giro de la foto va al revés para que en pantalla gire hacia donde se pidió
    const flipped = !!ge.flip_h !== !!ge.flip_v;
    ge.turn = ((((ge.turn ?? 0) + (flipped ? -dir : dir)) % 4) + 4) % 4;
    Object.assign(ge, dir === 1 ? { crop_l: 1 - b, crop_t: l, crop_r: 1 - t, crop_b: r }
      : { crop_l: t, crop_t: 1 - r, crop_r: b, crop_b: 1 - l });
  }, dir === 1 ? "Girar a la derecha" : "Girar a la izquierda");
}

export function flipPhoto(axis: "h" | "v") {
  now((ge) => {
    if (axis === "h") { ge.flip_h = ge.flip_h ? 0 : 1; [ge.crop_l, ge.crop_r] = [1 - (ge.crop_r ?? 1), 1 - (ge.crop_l ?? 0)]; }
    else { ge.flip_v = ge.flip_v ? 0 : 1; [ge.crop_t, ge.crop_b] = [1 - (ge.crop_b ?? 1), 1 - (ge.crop_t ?? 0)]; }
  }, axis === "h" ? "Voltear horizontal" : "Voltear vertical");
}

export function setCrop(c: { l: number; t: number; r: number; b: number }, label: string) {
  now((ge) => Object.assign(ge, { crop_l: c.l, crop_t: c.t, crop_r: c.r, crop_b: c.b }), label);
}
