import { useEffect, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { cropOf, fitInside, slide, tester, toward, violation, type Rect } from "../gl/cropfit";
import { useDevelop } from "../store/develop";
import { useEdit, type Overlay } from "../store/edit";

type Mode = "move" | "rotate" | "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";
const MIN = 0.03;
const MAX_ROT = 45;

// Encaja una caja de proporción `ratio` (en píxeles) dentro de rect, centrada.
export function fitAspect(c: Rect, ratio: number, wo: number, ho: number): Rect {
  if (ratio <= 0) return c;
  const cx = (c.l + c.r) / 2, cy = (c.t + c.b) / 2;
  let w = (c.r - c.l) * wo, h = (c.b - c.t) * ho;
  if (w / h > ratio) w = h * ratio; else h = w / ratio;
  let l = cx - w / wo / 2, t = cy - h / ho / 2;
  l = Math.min(Math.max(l, 0), 1 - w / wo);
  t = Math.min(Math.max(t, 0), 1 - h / ho);
  return { l, t, r: l + w / wo, b: t + h / ho };
}

// Del recuadro que se ve al recorte nuevo, suave (como Lightroom al soltar una esquina).
function glide(from: Rect, to: Rect) {
  const t0 = performance.now(), T = 240;
  const step = (now: number) => {
    const k = Math.min(1, (now - t0) / T), e = 1 - (1 - k) ** 3;
    if (k >= 1) { useEdit.setState({ cropView: null }); return; }
    useEdit.setState({ cropView: { l: from.l + (to.l - from.l) * e, t: from.t + (to.t - from.t) * e,
      r: from.r + (to.r - from.r) * e, b: from.b + (to.b - from.b) * e } });
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

type Drag = { mode: Mode; x: number; y: number; start: Rect; box: { width: number; height: number }; rot: number; a0: number };

// El recorte, como el de Lightroom:
// - el recorte llena el visor y la foto de alrededor se ve oscura;
// - las esquinas y los bordes cambian el tamaño (con la proporción elegida); al soltar, el visor se acomoda;
// - arrastrar dentro mueve la foto debajo del recorte;
// - arrastrar por fuera gira la foto (endereza), con una cuadrícula fina para alinear;
// - el recorte nunca se sale de la foto: al girar se achica lo justo, sin esquinas negras.
export function CropOverlay({ box, wo, ho }: { box: { x: number; y: number; width: number; height: number }; wo: number; ho: number }) {
  const settings = useDevelop((s) => s.settings);
  const change = useDevelop((s) => s.change);
  const commit = useDevelop((s) => s.commit);
  const aspect = useEdit((s) => s.aspect);
  const overlay = useEdit((s) => s.overlay);
  const layer = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);

  // al entrar: un recorte viejo que se sale de la foto (de antes de esta regla) se mete dentro
  useEffect(() => {
    const s = useDevelop.getState().settings;
    if (!s || !wo || !ho) return;
    const test = tester(s, wo, ho), c = cropOf(s);
    if (test(c)) return;
    const f = fitInside(test, c);
    change((x) => Object.assign(x.geometry, { crop_l: +f.l.toFixed(5), crop_t: +f.t.toFixed(5), crop_r: +f.r.toFixed(5), crop_b: +f.b.toFixed(5) }),
      "Recorte dentro de la foto");
    commit("Recorte dentro de la foto");
  }, [wo, ho, change, commit]);

  if (!settings) return null;
  const c = cropOf(settings);
  const ratio = aspect === -1 ? wo / ho : aspect;
  const rot = settings.geometry.rotate ?? 0;

  const set = (n: Rect) => change((s) => {
    Object.assign(s.geometry, { crop_l: +n.l.toFixed(5), crop_t: +n.t.toFixed(5), crop_r: +n.r.toFixed(5), crop_b: +n.b.toFixed(5) });
  }, "Recorte");

  // el ángulo del puntero alrededor del centro del recorte (que está quieto en la pantalla mientras giras)
  const angleAt = (e: RPointerEvent) => {
    const r = layer.current!.getBoundingClientRect();
    const cx = r.left + box.x + ((c.l + c.r) / 2) * box.width, cy = r.top + box.y + ((c.t + c.b) / 2) * box.height;
    return (Math.atan2(e.clientY - cy, e.clientX - cx) * 180) / Math.PI;
  };

  const down = (mode: Mode) => (e: RPointerEvent) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    layer.current?.setPointerCapture(e.pointerId);
    // con las esquinas y los bordes el visor se queda quieto mientras arrastras; se acomoda al soltar
    if (mode !== "move" && mode !== "rotate") useEdit.setState({ cropView: c });
    setDrag({ mode, x: e.clientX, y: e.clientY, start: c, box: { width: box.width, height: box.height }, rot,
      a0: mode === "rotate" ? angleAt(e) : 0 });
  };

  const move = (e: RPointerEvent) => {
    if (!drag) return;
    const s0 = useDevelop.getState().settings;
    if (!s0) return;
    if (drag.mode === "rotate") {
      let d = angleAt(e) - drag.a0;
      if (d > 180) d -= 360; else if (d < -180) d += 360;
      const r = Math.max(-MAX_ROT, Math.min(MAX_ROT, Math.round((drag.rot + d) * 100) / 100));
      change((s) => { s.geometry.rotate = r; }, "Enderezar");          // el recorte se acomoda solo (cropfit)
      return;
    }
    const test = tester(s0, wo, ho);
    const dx = (e.clientX - drag.x) / drag.box.width, dy = (e.clientY - drag.y) / drag.box.height;
    const s = drag.start;
    if (drag.mode === "move") {
      // como en Lightroom: la foto se mueve debajo del recorte (el recorte va al revés)
      const w = s.r - s.l, h = s.b - s.t;
      const at = (l: number, t: number): Rect => ({ l, t, r: l + w, b: t + h });
      const lx = Math.min(Math.max(s.l - dx, 0), 1 - w), ty = Math.min(Math.max(s.t - dy, 0), 1 - h);
      // si choca con el borde (inclinado) de la foto, se desliza por él
      set(slide(violation(s0, wo, ho), cropOf(s0), at(lx, ty), wo / ho));   // desde donde está ahora: sin saltos
      return;
    }
    let n = { ...s };
    if (drag.mode.includes("w")) n.l = Math.min(Math.max(s.l + dx, 0), s.r - MIN);
    if (drag.mode.includes("e")) n.r = Math.max(Math.min(s.r + dx, 1), s.l + MIN);
    if (drag.mode.includes("n")) n.t = Math.min(Math.max(s.t + dy, 0), s.b - MIN);
    if (drag.mode.includes("s")) n.b = Math.max(Math.min(s.b + dy, 1), s.t + MIN);
    if (ratio > 0) { set(toward(test, s, keepRatio(n, drag.mode, ratio, wo, ho))); return; }
    // libre: cada eje por su lado, para que la esquina se deslice por el borde de la foto
    const a = toward(test, s, { ...s, l: n.l, r: n.r });
    set(toward(test, a, { ...a, t: n.t, b: n.b }));
  };

  const up = () => {
    if (!drag) return;
    commit(drag.mode === "rotate" ? "Enderezar" : "Recorte");
    if (drag.mode !== "move" && drag.mode !== "rotate") {
      const now = useDevelop.getState().settings;
      if (now) glide(drag.start, cropOf(now));
    }
    setDrag(null);
  };

  const handles: Mode[] = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];
  const rotating = drag?.mode === "rotate";
  return (
    <div ref={layer} className={`crop-layer${rotating ? " rotating" : ""}`} onPointerDown={down("rotate")}
      onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
      <div className="crop-box" onPointerDown={down("move")} style={{
        left: box.x + c.l * box.width, top: box.y + c.t * box.height,
        width: (c.r - c.l) * box.width, height: (c.b - c.t) * box.height,
      }}>
        <Guide kind={rotating ? "fina" : overlay} />
        {handles.map((h) => <span key={h} className={`crop-h ${h}`} onPointerDown={down(h)} />)}
        {rotating && <div className="crop-angle">{rot.toFixed(1).replace(".", ",")}°</div>}
      </div>
    </div>
  );
}

// Con proporción fija: el lado que se arrastra manda y el otro se ajusta, sin salirse del cuadro.
function keepRatio(n: Rect, mode: Mode, ratio: number, wo: number, ho: number): Rect {
  const w = (n.r - n.l) * wo, h = (n.b - n.t) * ho;
  const byWidth = mode === "e" || mode === "w" || (mode.length === 2 && w / h > ratio);
  let nw = byWidth ? w : h * ratio, nh = byWidth ? w / ratio : h;
  // que quepa
  const maxW = (mode.includes("w") ? n.r : 1 - n.l) * wo, maxH = (mode.includes("n") ? n.b : 1 - n.t) * ho;
  const k = Math.min(1, maxW / nw, maxH / nh);
  nw *= k; nh *= k;
  const out = { ...n };
  if (mode.includes("w")) out.l = n.r - nw / wo; else out.r = n.l + nw / wo;
  if (mode.includes("n")) out.t = n.b - nh / ho;
  else if (mode.includes("s") || mode === "e" || mode === "w") {
    if (mode === "e" || mode === "w") {           // borde lateral: crece desde el centro vertical
      const cy = (n.t + n.b) / 2;
      out.t = Math.max(0, Math.min(cy - nh / ho / 2, 1 - nh / ho)); out.b = out.t + nh / ho;
      return out;
    }
    out.b = n.t + nh / ho;
  }
  if (mode === "n" || mode === "s") {             // borde de arriba o abajo: crece desde el centro horizontal
    const cx = (n.l + n.r) / 2;
    out.l = Math.max(0, Math.min(cx - nw / wo / 2, 1 - nw / wo)); out.r = out.l + nw / wo;
    if (mode === "s") out.b = n.t + nh / ho; else out.t = n.b - nh / ho;
  }
  return out;
}

// La guía dentro del recorte (Superposición de recorte). Girando: una cuadrícula fina para alinear el horizonte.
function Guide({ kind }: { kind: Overlay | "fina" }) {
  if (kind === "ninguna") return null;
  const lines: [number, number, number, number][] = [];
  const v = (x: number) => lines.push([x, 0, x, 100]), h = (y: number) => lines.push([0, y, 100, y]);
  if (kind === "tercios") [100 / 3, 200 / 3].forEach((x) => { v(x); h(x); });
  else if (kind === "aurea") [38.2, 61.8].forEach((x) => { v(x); h(x); });
  else if (kind === "cuadricula") for (let i = 1; i < 6; i++) { v((i * 100) / 6); h((i * 100) / 6); }
  else if (kind === "fina") { for (let i = 1; i < 12; i++) v((i * 100) / 12); for (let i = 1; i < 8; i++) h((i * 100) / 8); }
  else if (kind === "diagonal") lines.push([0, 0, 100, 100], [100, 0, 0, 100]);
  return (
    <svg className="crop-guide" viewBox="0 0 100 100" preserveAspectRatio="none">
      {lines.map(([x1, y1, x2, y2], i) => <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} />)}
    </svg>
  );
}
