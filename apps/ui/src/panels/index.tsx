// Paneles del lado derecho de Revelar, organizados como Lightroom: Editar (Luz, Color, Efectos, Detalle,
// Óptica, Calibración), Geometría e Historial. Los rangos y valores por defecto salen del motor (/api/schema).
import { useAutoDialog } from "../components/AutoDialog";
import { fitInside, tester } from "../gl/cropfit";
import { useEffect, useRef, useState, type ReactNode, type PointerEvent as RPointerEvent } from "react";
import { Slider } from "../components/Slider";
import { IcAutoStraight, IcChevron, IcTrash, IcEye, IcEyeOff, IcFlipH, IcFlipV, IcLock, IcOrient, IcReset, IcResetArc, IcRotL, IcRotR,
  IcUnlock } from "../components/Icons";
import { api, type AiStatus } from "../api/client";
import { curveLut, hsv2rgb, points, profile, treatment, zone, type Pts, type Settings, type Spot } from "../gl/params";
import { GROUPS, groupChanged, resetGroup } from "../gl/groups";
import { fmt, useDevelop } from "../store/develop";
import { ASPECTS, OVERLAYS, useEdit, type Overlay } from "../store/edit";
import { fitAspect } from "../components/CropOverlay";
import { frameDims, frameFull } from "../components/Viewer";
import { flipPhoto, setCrop, turnPhoto } from "../store/geometry";

type PanelId = keyof Settings;

const TRACKS: Record<string, string> = {
  temp: "linear-gradient(90deg,#3d7bd9,#cfcfcf,#e3b33a)",
  tint: "linear-gradient(90deg,#4fb04f,#cfcfcf,#c94fc9)",
  red_hue: "linear-gradient(90deg,#d04080,#d04040,#d09040)",
  green_hue: "linear-gradient(90deg,#b0c040,#40c040,#40c0a0)",
  blue_hue: "linear-gradient(90deg,#40b0c0,#4060d0,#9040d0)",
};

// Un deslizador de los ajustes: S("basic", "exposure", "Exposición")
function useS() {
  const schema = useDevelop((s) => s.schema)!;
  const settings = useDevelop((s) => s.settings)!;
  const change = useDevelop((s) => s.change);
  return (panel: PanelId, key: string, label?: string, more?: ReactNode, unit?: string) => {
    const d = schema.panels.find((p) => p.id === panel)!.sliders.find((x) => x.key === key)!;
    const name = label ?? d.label;
    return (
      <Slider key={`${panel}.${key}`} label={name} value={(settings[panel] as Record<string, number>)[key]}
        min={d.min} max={d.max} step={d.step} def={d.default} track={TRACKS[key]} more={more} unit={unit}
        onChange={(v) => change((s) => { (s[panel] as Record<string, number>)[key] = v; }, `${name} ${fmt(v, d.step)}`)} />
    );
  };
}

function Segmented<T extends string>({ value, options, onChange }: { value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <div className="segmented">
      {options.map(([v, label]) => (
        <button key={v} className={v === value ? "on" : ""} onClick={() => onChange(v)}>{label}</button>
      ))}
    </div>
  );
}

// Un grupo plegable con el ojo (apagarlo para comparar) y restablecer, como los de Lightroom.
function Group({ id, open: initial = false, children }: { id: string; open?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(initial);
  const { settings, schema, change, commit } = useDevelop();
  const { hidden, toggleHidden } = useEdit();
  const changed = groupChanged(settings!, schema!.defaults, id);
  const off = hidden.includes(id);
  const title = GROUPS[id].title;
  return (
    <section className={`group ${open ? "open" : ""} ${off ? "off" : ""}`}>
      <div className="group-head">
        <button className="group-title" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className="chev"><IcChevron /></span>{title}
        </button>
        {changed && (
          <button className="icon-btn reset" title={`Restablecer ${title}`}
            onClick={() => { change((s) => resetGroup(s, schema!.defaults, id), ""); commit(`Restablecer ${title}`); }}>
            <IcReset />
          </button>
        )}
        <button className={`icon-btn eye ${off ? "on" : ""} ${changed ? "" : "dim"}`} onClick={() => toggleHidden(id)}
          title={off ? `Mostrar ${title}` : `Ver sin ${title}`}>
          {off ? <IcEyeOff /> : <IcEye />}
        </button>
      </div>
      {open && <div className="group-body">{children}</div>}
    </section>
  );
}

// Un bloque desplegable dentro de un grupo (Curva, Mezcla de colores, Gradación de color).
function Sub({ title, children }: { title: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`sub ${open ? "open" : ""}`}>
      <button className="sub-head" onClick={() => setOpen(!open)}><span className="chev"><IcChevron /></span>{title}</button>
      {open && <div className="sub-body">{children}</div>}
    </div>
  );
}

// Editor de la curva por puntos: clic para agregar, arrastrar para mover, doble clic para quitar.
function PointCurve({ channel }: { channel: "rgb" | "r" | "g" | "b" }) {
  const settings = useDevelop((s) => s.settings)!;
  const change = useDevelop((s) => s.change);
  const pts = points(settings)[channel];
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const S = 220;
  const color = { rgb: "#ddd", r: "#e05050", g: "#50c060", b: "#5080e0" }[channel];
  const lut = curveLut(pts);
  const path = lut.map((y, i) => `${i ? "L" : "M"}${(i / 255) * S},${S - y * S}`).join("");
  const setPts = (next: Pts) => change((s) => { points(s)[channel] = next; }, "Curva de tonos");
  const at = (e: { clientX: number; clientY: number }) => {
    const r = svg.current!.getBoundingClientRect();
    return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, 1 - (e.clientY - r.top) / r.height))] as [number, number];
  };
  const down = (e: RPointerEvent) => {
    const [x, y] = at(e);
    let i = pts.findIndex(([px, py]) => Math.abs(px - x) < 0.04 && Math.abs(py - y) < 0.06);
    if (i < 0) {
      const next = [...pts, [x, y] as [number, number]].sort((a, b) => a[0] - b[0]);
      i = next.findIndex((p) => p[0] === x && p[1] === y);
      setPts(next);
    }
    setDrag(i);
    (e.target as Element).setPointerCapture(e.pointerId);
  };
  const move = (e: RPointerEvent) => {
    if (drag === null) return;
    let [x, y] = at(e);
    const lo = drag === 0 ? 0 : pts[drag - 1][0] + 0.01;
    const hi = drag === pts.length - 1 ? 1 : pts[drag + 1][0] - 0.01;
    if (drag === 0) x = Math.min(x, hi);
    else if (drag === pts.length - 1) x = Math.max(x, lo);
    else x = Math.min(hi, Math.max(lo, x));
    const next = pts.map((p, j) => (j === drag ? [x, y] : p)) as Pts;
    setPts(next);
  };
  const remove = (e: React.MouseEvent) => {
    const [x, y] = at(e);
    const i = pts.findIndex(([px, py]) => Math.abs(px - x) < 0.04 && Math.abs(py - y) < 0.06);
    if (i > 0 && i < pts.length - 1) setPts(pts.filter((_, j) => j !== i));
  };
  return (
    <svg ref={svg} className="curve" viewBox={`0 0 ${S} ${S}`} onPointerDown={down} onPointerMove={move}
      onPointerUp={() => setDrag(null)} onDoubleClick={remove}>
      {[1, 2, 3].map((k) => (
        <g key={k} stroke="#333" strokeWidth={1}>
          <line x1={(k * S) / 4} y1={0} x2={(k * S) / 4} y2={S} />
          <line x1={0} y1={(k * S) / 4} x2={S} y2={(k * S) / 4} />
        </g>
      ))}
      <line x1={0} y1={S} x2={S} y2={0} stroke="#444" strokeDasharray="3 3" />
      <path d={path} fill="none" stroke={color} strokeWidth={1.6} />
      {pts.map(([x, y], i) => (
        <circle key={i} cx={x * S} cy={S - y * S} r={4.5} fill={drag === i ? color : "#1b1b1d"} stroke={color} strokeWidth={1.5} />
      ))}
    </svg>
  );
}

// Rueda de color: el ángulo es el tono y la distancia al centro, la saturación.
function Wheel({ hue, sat, onChange }: { hue: number; sat: number; onChange: (h: number, s: number) => void }) {
  const ref = useRef<SVGSVGElement>(null);
  const R = 70;
  const set = (e: { clientX: number; clientY: number }) => {
    const r = ref.current!.getBoundingClientRect();
    // la rueda va en el sentido del reloj desde la derecha (como el degradado cónico): y hacia abajo
    const x = (e.clientX - r.left) / r.width * 2 - 1, y = (e.clientY - r.top) / r.height * 2 - 1;
    const h = ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
    onChange(Math.round(h), Math.round(Math.min(1, Math.hypot(x, y)) * 100));
  };
  const a = (hue * Math.PI) / 180, d = (sat / 100) * R;
  const stops = Array.from({ length: 13 }, (_, i) => {
    const c = hsv2rgb(i * 30, 1, 1).map((v) => Math.round(v * 255));
    return `rgb(${c.join(",")}) ${i * 30}deg`;
  }).join(",");
  return (
    <div className="wheel-wrap">
      <div className="wheel" style={{ background: `radial-gradient(circle, #777 0%, transparent 70%), conic-gradient(from 90deg, ${stops})` }} />
      <svg ref={ref} viewBox={`${-R} ${-R} ${2 * R} ${2 * R}`} className="wheel-svg"
        onPointerDown={(e) => { (e.target as Element).setPointerCapture(e.pointerId); set(e); }}
        onPointerMove={(e) => e.buttons && set(e)}
        onDoubleClick={() => onChange(0, 0)}>
        <circle cx={0} cy={0} r={R - 1} fill="none" stroke="#000" strokeOpacity={0.3} />
        <circle cx={Math.cos(a) * d} cy={Math.sin(a) * d} r={5} fill="none" stroke="#fff" strokeWidth={2} />
      </svg>
    </div>
  );
}

function CurveBlock() {
  const S = useS();
  const [ch, setCh] = useState<"rgb" | "r" | "g" | "b">("rgb");
  const change = useDevelop((s) => s.change);
  return (
    <>
      <div className="row">
        <Segmented value={ch} options={[["rgb", "RGB"], ["r", "R"], ["g", "G"], ["b", "B"]]} onChange={setCh} />
        <button className="icon-btn" title="Curva recta" onClick={() => change((s) => { points(s)[ch] = [[0, 0], [1, 1]]; }, "Curva recta")}><IcReset /></button>
      </div>
      <PointCurve channel={ch} />
      <p className="hint">Clic agrega un punto · arrastra para moverlo · doble clic lo quita</p>
      {S("curve", "highlights")}{S("curve", "lights")}{S("curve", "darks")}{S("curve", "shadows")}
      {S("curve", "split1", "División de sombras")}{S("curve", "split2", "División de medios")}{S("curve", "split3", "División de luces")}
    </>
  );
}

function HslBlock() {
  const schema = useDevelop((s) => s.schema)!;
  const settings = useDevelop((s) => s.settings)!;
  const change = useDevelop((s) => s.change);
  const [mode, setMode] = useState<"hue" | "sat" | "lum">("hue");
  const name = { hue: "Tono", sat: "Saturación", lum: "Luminancia" }[mode];
  return (
    <>
      <Segmented value={mode} options={[["hue", "Tono"], ["sat", "Saturación"], ["lum", "Luminancia"]]} onChange={setMode} />
      {schema.hsl_colors.map((c, i) => {
        const css = (h: number, s = 80, l = 50) => `hsl(${h} ${s}% ${l}%)`;
        const track = mode === "hue" ? `linear-gradient(90deg,${css(c.hue - 30)},${css(c.hue)},${css(c.hue + 30)})`
          : mode === "sat" ? `linear-gradient(90deg,${css(c.hue, 0)},${css(c.hue, 90)})`
          : `linear-gradient(90deg,${css(c.hue, 70, 15)},${css(c.hue, 70, 50)},${css(c.hue, 70, 85)})`;
        return (
          <Slider key={c.key} label={c.label} value={settings.hsl[mode][i]} min={-100} max={100} step={1} def={0} track={track}
            onChange={(v) => change((s) => { s.hsl[mode][i] = v; }, `${name} ${c.label.toLowerCase()} ${fmt(v)}`)} />
        );
      })}
    </>
  );
}

function GradingBlock() {
  const S = useS();
  const schema = useDevelop((s) => s.schema)!;
  const settings = useDevelop((s) => s.settings)!;
  const change = useDevelop((s) => s.change);
  const [z, setZ] = useState("shadows");
  const label = schema.grading_zones.find((g) => g.key === z)!.label;
  const zz = zone(settings, z);
  const ch = (fn: (o: { hue: number; sat: number; lum: number }) => void) =>
    change((st) => fn(zone(st, z)), `Gradación ${label.toLowerCase()}`);
  return (
    <>
      <Segmented value={z} options={schema.grading_zones.map((g) => [g.key, g.label] as [string, string])} onChange={setZ} />
      <Wheel hue={zz.hue} sat={zz.sat} onChange={(h, s) => ch((o) => { o.hue = h; o.sat = s; })} />
      <Slider label="Tono" value={zz.hue} min={0} max={360} step={1} def={0} unit="°"
        track="linear-gradient(90deg,red,yellow,lime,cyan,blue,magenta,red)" onChange={(v) => ch((o) => { o.hue = v; })} />
      <Slider label="Saturación" value={zz.sat} min={0} max={100} step={1} def={0} onChange={(v) => ch((o) => { o.sat = v; })} />
      <Slider label="Luminancia" value={zz.lum} min={-100} max={100} step={1} def={0} onChange={(v) => ch((o) => { o.lum = v; })} />
      {S("grading", "blending")}{S("grading", "balance")}
    </>
  );
}

// Perfil, color o blanco y negro, y ✦ Auto: arriba de todo, como en Lightroom.
function Top() {
  const settings = useDevelop((s) => s.settings)!;
  const { change, commit, autoBusy } = useDevelop();
  const setChoice = (k: "treatment" | "profile", v: string, label: string) => {
    change((s) => { (s.basic as Record<string, unknown>)[k] = v; }, label);
    commit(label);
  };
  return (
    <div className="edit-top">
      <div className="row">
        <Segmented value={treatment(settings)} options={[["color", "Color"], ["bw", "Blanco y negro"]]}
          onChange={(v) => setChoice("treatment", v, v === "bw" ? "Blanco y negro" : "Color")} />
        <button className={`auto ${autoBusy ? "busy" : ""}`} disabled={autoBusy} onClick={() => useAutoDialog.getState().show()} title="✦ Auto: esta foto o una tanda entera, con ruido y enderezar (⇧A: directo a esta foto)">
          {autoBusy ? <><span className="spin" />Ajustando…</> : "✦ Auto"}</button>
      </div>
      <div className="row profile">
        <span>Perfil</span>
        <select value={profile(settings)} onChange={(e) => setChoice("profile", e.target.value, `Perfil ${e.target.value === "uku" ? "Uku Color" : "Lineal"}`)}>
          <option value="uku">Uku Color</option>
          <option value="lineal">Lineal (sin curva)</option>
        </select>
      </div>
    </div>
  );
}

export function EditPanel() {
  const S = useS();
  return (
    <>
      <Top />
      <Group id="luz" open>
        {S("basic", "exposure", "Exposición")}{S("basic", "contrast")}{S("basic", "highlights")}
        {S("basic", "shadows")}{S("basic", "whites")}{S("basic", "blacks")}
        <Sub title="Curva"><CurveBlock /></Sub>
      </Group>
      <Group id="color" open>
        {S("basic", "temp")}{S("basic", "tint")}{S("basic", "vibrance")}{S("basic", "saturation")}
        <Sub title="Mezcla de colores"><HslBlock /></Sub>
        <Sub title="Gradación de color"><GradingBlock /></Sub>
      </Group>
      <Group id="efectos">
        {S("basic", "texture")}{S("basic", "clarity")}{S("basic", "dehaze", "Borrar neblina")}
        {S("effects", "vignette", "Viñeta", <>{S("effects", "vig_mid", "Punto medio")}{S("effects", "vig_round", "Redondez")}{S("effects", "vig_feather", "Desvanecer")}</>)}
        {S("effects", "grain", "Granulado", <>{S("effects", "grain_size", "Tamaño")}{S("effects", "grain_rough", "Aspereza")}</>)}
      </Group>
      <Group id="detalle">
        {S("detail", "sharpen", "Enfoque", <>{S("detail", "radius", "Radio")}{S("detail", "sharp_detail", "Detalle")}{S("detail", "masking", "Máscara")}</>)}
        {S("detail", "nr_luma", "Reducción de ruido", <>{S("detail", "nr_luma_detail", "Detalle")}</>)}
        {S("detail", "nr_color", "Ruido de color", <>{S("detail", "nr_color_detail", "Detalle")}</>)}
      </Group>
      <Group id="optica">
        {S("optics", "distortion", "Distorsión")}
        {S("optics", "vignetting", "Viñeta del lente", <>{S("optics", "vign_mid", "Punto medio")}</>)}
        {S("optics", "ca_red", "Aberración rojo / cian")}{S("optics", "ca_blue", "Aberración azul / amarillo")}
      </Group>
      <Group id="calibracion">
        {S("calibration", "red_hue", "Rojo · tono")}{S("calibration", "red_sat", "Rojo · saturación")}
        {S("calibration", "green_hue", "Verde · tono")}{S("calibration", "green_sat", "Verde · saturación")}
        {S("calibration", "blue_hue", "Azul · tono")}{S("calibration", "blue_sat", "Azul · saturación")}
      </Group>
    </>
  );
}

export function GeometryPanel() {
  const S = useS();
  const settings = useDevelop((s) => s.settings)!;
  const path = useDevelop((s) => s.path);
  const { change, commit } = useDevelop();
  const { aspect, setAspect, overlay, setOverlay } = useEdit();
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const g = settings.geometry;
  const crop = { l: g.crop_l ?? 0, t: g.crop_t ?? 0, r: g.crop_r ?? 1, b: g.crop_b ?? 1 };
  const touched = crop.l > 0 || crop.t > 0 || crop.r < 1 || crop.b < 1 || !!g.rotate || !!g.turn || !!g.flip_h || !!g.flip_v;
  const locked = aspect !== 0;
  const custom = locked && !ASPECTS.some(([, v]) => Math.abs(v - aspect) < 1e-4);

  // recortar a la proporción `a` (ancho / alto; -1 = la de la foto), centrado y dentro de la foto
  const applyAspect = (a: number, label: string) => {
    setAspect(a);
    const f = frameDims();
    if (!a || !f.w) return;
    const ratio = a === -1 ? f.w / f.h : a;
    setCrop(fitInside(tester(settings, f.w, f.h), fitAspect(crop, ratio, f.w, f.h)), label);
  };
  // el candado: cerrado = se mantiene la proporción que tiene el recorte ahora
  const toggleLock = () => {
    if (locked) { setAspect(0); return; }
    const f = frameDims();
    if (f.w) setAspect(((crop.r - crop.l) * f.w) / ((crop.b - crop.t) * f.h));
  };
  // vertical ↔ horizontal, como la flecha de Lightroom
  const swap = () => {
    const f = frameDims();
    if (!f.w) return;
    const w = (crop.r - crop.l) * f.w, h = (crop.b - crop.t) * f.h;
    if (locked) { applyAspect(1 / (aspect === -1 ? f.w / f.h : aspect), "Cambiar orientación"); return; }
    const cx = (crop.l + crop.r) / 2, cy = (crop.t + crop.b) / 2;
    let nw = h / f.w, nh = w / f.h;
    const k = Math.min(1, 1 / nw, 1 / nh);
    nw *= k; nh *= k;
    const l = Math.min(Math.max(cx - nw / 2, 0), 1 - nw), t = Math.min(Math.max(cy - nh / 2, 0), 1 - nh);
    setCrop(fitInside(tester(settings, f.w, f.h), { l, t, r: l + nw, b: t + nh }), "Cambiar orientación");
  };
  const autoLevel = async () => {
    if (!path || busy) return;
    setBusy(true); setNote(null);
    try {
      const r = await api.straighten(path);
      if (r.rotate === null) { setNote("No encontré un horizonte o una línea clara para enderezar."); return; }
      // con un solo volteo la foto se ve al espejo, así que el giro va al revés
      const rot = !!g.flip_h !== !!g.flip_v ? -r.rotate : r.rotate;
      change((s) => { s.geometry.rotate = rot; }, "Enderezar auto");
      commit("Enderezar auto");
      if (Math.abs(rot - (g.rotate ?? 0)) < 0.05) setNote("Ya estaba derecha.");
    } catch (e) {
      setNote((e as Error).message);
    } finally { setBusy(false); }
  };
  const resetAll = () => {
    change((s) => Object.assign(s.geometry, { crop_l: 0, crop_t: 0, crop_r: 1, crop_b: 1, rotate: 0, turn: 0, flip_h: 0, flip_v: 0 }),
      "Restablecer recorte");
    commit("Restablecer recorte");
    setAspect(0); setNote(null);
  };
  const rot = g.rotate ?? 0;
  const setRot = (v: number) => change((s) => { s.geometry.rotate = v; }, `Enderezar ${fmt(v, 0.1)}`);

  return (
    <>
      <section className="crop-panel">
        <div className="crop-head">
          <h3>Recortar y girar</h3>
          <button className="icon-btn" onClick={autoLevel} disabled={busy} title="Enderezar automático (busca el horizonte)"><IcAutoStraight /></button>
          <button className="icon-btn" onClick={resetAll} disabled={!touched} title="Restablecer recorte, giro y volteo"><IcResetArc /></button>
        </div>

        <div className="crop-row">
          <span className="crop-lbl">Aspecto</span>
          <label className="flat-select">
            <select value={custom ? "c" : aspect} onChange={(e) => e.target.value !== "c" && applyAspect(+e.target.value, "Proporción del recorte")}>
              {ASPECTS.map(([name, v]) => <option key={name} value={v}>{name}</option>)}
              {custom && <option value="c">Personalizado</option>}
            </select>
            <IcChevron />
          </label>
          <span className="grow" />
          <button className="icon-btn big" onClick={swap} title="Cambiar orientación (vertical ↔ horizontal)"><IcOrient /></button>
          <button className={`icon-btn big ${locked ? "on" : ""}`} onClick={toggleLock}
            title={locked ? "Proporción fija: clic para soltarla" : "Proporción libre: clic para fijar la de ahora"}>
            {locked ? <IcLock /> : <IcUnlock />}
          </button>
        </div>

        <div className="straighten slider">
          <div className="straighten-top">
            <label onDoubleClick={() => { setRot(0); commit("Enderezar 0"); }} title="Doble clic: 0">Enderezar</label>
            <button className="auto-chip" onClick={autoLevel} disabled={busy}>{busy ? "…" : "AUTO"}</button>
            <span className="val">{rot === 0 ? "0" : `${rot > 0 ? "+" : "−"}${Math.abs(rot).toFixed(1).replace(".", ",")}°`}</span>
          </div>
          <input type="range" min={-45} max={45} step={0.1} value={rot}
            style={{ ["--track" as string]: (() => {
              const a = Math.min(50, 50 + rot / 0.9), b = Math.max(50, 50 + rot / 0.9);
              return `linear-gradient(90deg, #47494f ${a}%, #d9d9dc ${a}%, #d9d9dc ${b}%, #47494f ${b}%)`;
            })() }}
            onChange={(e) => setRot(parseFloat(e.target.value))}
            onPointerUp={() => commit("Enderezar")}
            onDoubleClick={() => { setRot(0); commit("Enderezar 0"); }} />
          {note && <p className="hint">{note}</p>}
        </div>

        <div className="crop-row">
          <span className="crop-lbl">Superposición de recorte</span>
          <label className="flat-select">
            <select value={overlay} onChange={(e) => setOverlay(e.target.value as Overlay)}>
              {OVERLAYS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
            </select>
            <IcChevron />
          </label>
        </div>

        <hr />
        <div className="crop-row">
          <span className="crop-lbl">Rotar y voltear</span>
          <span className="grow" />
          <button className="icon-btn big" onClick={() => turnPhoto(1)} title="Girar a la derecha (⌘])"><IcRotR /></button>
          <button className="icon-btn big" onClick={() => turnPhoto(-1)} title="Girar a la izquierda (⌘[)"><IcRotL /></button>
          <button className={`icon-btn big ${g.flip_h ? "on" : ""}`} onClick={() => flipPhoto("h")} title="Voltear horizontal"><IcFlipH /></button>
          <button className={`icon-btn big ${g.flip_v ? "on" : ""}`} onClick={() => flipPhoto("v")} title="Voltear vertical"><IcFlipV /></button>
        </div>
        <p className="hint">En la foto: arrastra las esquinas para recortar, dentro para mover y por fuera para enderezar.
          Enter para terminar.</p>
      </section>
      <Group id="geometria">
        {S("geometry", "vertical", "Vertical")}{S("geometry", "horizontal", "Horizontal")}{S("geometry", "scale", "Escala", undefined, " %")}
      </Group>
    </>
  );
}

// El pincel corrector, como en Photoshop y Lightroom: Corregir (busca de dónde copiar y empata el tono) o Clonar
// (copia tal cual desde donde hiciste ⌥ clic). Con un trazo elegido, los controles cambian ese trazo.
export function HealPanel() {
  const spots = useDevelop((s) => s.settings?.retouch) ?? [];
  const full = useDevelop((s) => s.path) ? frameFull() : 0;
  const { change, commit } = useDevelop();
  const { brush, setBrush, spot: sel, setSpot, setCloneFrom } = useEdit();
  const sp: Spot | null = sel !== null ? spots[sel] ?? null : null;
  const size = sp && full ? Math.round(sp.r * 2 * full) : brush.size;
  const feather = sp ? sp.feather : brush.feather;
  const opacity = sp ? sp.opacity : brush.opacity;
  const mode = sp ? sp.mode : brush.mode;
  // con un trazo elegido se cambia el trazo; si no, el pincel
  const set = (k: "size" | "feather" | "opacity" | "mode", v: number | Spot["mode"], label: string) => {
    if (k !== "mode" || !sp) setBrush({ [k]: v });
    if (k === "mode" && !sp) setCloneFrom(null);
    if (!sp || sel === null) return;
    change((s) => {
      const x = s.retouch?.[sel];
      if (!x) return;
      if (k === "size") x.r = +((v as number) / 2 / (full || 1)).toFixed(6);
      else if (k === "mode") x.mode = v as Spot["mode"];
      else x[k] = v as number;
    }, label);
    if (k === "mode") commit(label);
  };
  const remove = (all: boolean) => {
    const label = all ? "Borrar las correcciones" : "Borrar corrección";
    change((s) => { s.retouch = all ? [] : (s.retouch ?? []).filter((_, i) => i !== sel); }, label);
    commit(label);
    setSpot(null);
  };
  const n = spots.length;
  return (
    <section className="crop-panel heal-panel">
      <div className="crop-head">
        <h3>Pincel corrector</h3>
        <button className="icon-btn" onClick={() => remove(true)} disabled={!n} title="Borrar todas las correcciones"><IcResetArc /></button>
      </div>
      <Segmented value={mode} options={[["heal", "Corregir"], ["clone", "Clonar"], ["ai", "✦ Quitar IA"]]}
        onChange={(v) => set("mode", v, v === "clone" ? "Cambiar a clonar" : v === "ai" ? "Cambiar a quitar con IA" : "Cambiar a corregir")} />
      {mode === "ai" && <AiSetup />}
      <Slider label="Tamaño" value={size} min={4} max={1500} step={1} def={60} unit=" px"
        onChange={(v) => set("size", v, `Tamaño ${Math.round(v)}`)} />
      <Slider label="Desvanecer" value={feather} min={0} max={100} step={1} def={50}
        onChange={(v) => set("feather", v, `Desvanecer ${Math.round(v)}`)} />
      <Slider label="Opacidad" value={opacity} min={1} max={100} step={1} def={100}
        onChange={(v) => set("opacity", v, `Opacidad ${Math.round(v)}`)} />
      <div className="crop-row">
        <span className="crop-lbl">{n ? `${n} ${n === 1 ? "corrección" : "correcciones"}` : "Sin correcciones"}
          {sp && ` · editando la ${sel! + 1}`}</span>
        <span className="grow" />
        {sp && <button className="icon-btn big" onClick={() => remove(false)} title="Borrar esta corrección (Supr)"><IcTrash /></button>}
      </div>
      <p className="hint">
        {mode === "clone"
          ? <>Haz <b>⌥ clic</b> donde quieres copiar y pinta encima de lo que quieres tapar.</>
          : mode === "ai"
            ? <>Pinta sobre lo que quieres quitar (una persona, un letrero, un logo, un cable): la IA reconstruye lo
              que hay detrás mirando alrededor. Tarda unos segundos. Pinta un poco más grande que el objeto.</>
            : <>Pinta sobre la mancha, el polvo o el cable: Uku busca de dónde copiar y empata el tono.</>}
        {mode !== "ai" && " Arrastra el círculo del origen para cambiarlo."}{" "}<b>[</b> y <b>]</b> cambian el tamaño, <b>espacio</b> y
        arrastrar mueve la foto, <b>Supr</b> borra la elegida.
      </p>
    </section>
  );
}

// Quitar con IA necesita PyTorch y el modelo LaMa: si faltan, se instalan una vez desde aquí.
function AiSetup() {
  const [st, setSt] = useState<AiStatus | null>(null);
  useEffect(() => {
    let alive = true, timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      const x = await api.aiStatus().catch(() => null);
      if (!alive) return;
      setSt(x);
      if (x && x.setup.status === "instalando") timer = setTimeout(poll, 700);
    };
    void poll();
    return () => { alive = false; clearTimeout(timer); };
  }, []);
  if (!st || st.ready) return null;
  const busy = st.setup.status === "instalando";
  const mb = (b: number) => Math.round(b / 1e6);
  const start = async () => { setSt(await api.aiSetup()); setTimeout(async () => setSt(await api.aiStatus()), 300); };
  return (
    <div className="ai-setup">
      {busy ? (
        <>
          <p><span className="spin" /> Preparando la IA: {st.setup.step || "…"}</p>
          {st.download.status === "bajando" && (
            <div className="progress"><i style={{ width: `${(st.download.done / st.download.total) * 100}%` }} /></div>
          )}
          {st.download.status === "bajando" && <p className="hint">{mb(st.download.done)} de {mb(st.download.total)} MB</p>}
          <PollWhile on={busy} refresh={async () => setSt(await api.aiStatus())} />
        </>
      ) : (
        <>
          <p>Para quitar con IA hace falta preparar la IA una sola vez: {!st.torch && "instalar PyTorch (unos 400 MB) y "}
            bajar el modelo LaMa ({mb(st.size)} MB). Todo queda en esta Mac.</p>
          {st.setup.error && <p className="warn">{st.setup.error}</p>}
          <button className="accent wide" onClick={() => void start()}>Preparar la IA</button>
        </>
      )}
    </div>
  );
}

function PollWhile({ on, refresh }: { on: boolean; refresh: () => Promise<void> }) {
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => void refresh(), 700);
    return () => clearInterval(t);
  }, [on, refresh]);
  return null;
}

export function HistoryPanel() {
  const { history, index, jump } = useDevelop();
  return (
    <div className="history-wrap">
      <h4>Historial</h4>
      <ol className="history">
        {history.map((h, i) => ({ h, i })).reverse().map(({ h, i }) => (
          <li key={i}>
            <button className={i === index ? "on" : i > index ? "future" : ""} onClick={() => jump(i)}>{h.label}</button>
          </li>
        ))}
      </ol>
    </div>
  );
}
