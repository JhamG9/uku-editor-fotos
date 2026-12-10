import { useEffect, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { api } from "../api/client";
import { outputPoint, sourcePoint, type Settings, type Spot } from "../gl/params";
import { useDevelop } from "../store/develop";
import { useEdit } from "../store/edit";
import { usePhotos } from "../store/photos";

// El pincel corrector sobre la foto, como el Pincel corrector puntual de Photoshop y Eliminar manchas de Lightroom.
// Pintas sobre la mancha y al soltar Uku busca de dónde copiar (Corregir) o copia del origen que elegiste con
// ⌥ clic (Clonar). Cada trazo tiene un punto; el elegido muestra su borde, el de su origen y una flecha, y el
// origen se puede arrastrar. Espacio y arrastrar mueve la foto; la rueda o el pellizco acercan, como siempre.
type Cam = { x0: number; y0: number; iw: number; ih: number; m: number };
type Props = { cam: Cam; dpr: number; w: number; h: number; full: number; pan: (dx: number, dy: number) => void };
type P = [number, number];

export const spotLabel = (m: Spot["mode"]) => (m === "clone" ? "Clonar" : m === "ai" ? "Quitar con IA" : "Corregir");
const newId = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);

export function HealOverlay({ cam, dpr, w, h, full, pan }: Props) {
  const settings = useDevelop((s) => s.settings)!;
  const { brush, spot: sel, setSpot, cloneFrom, cloneOffset, setCloneFrom, setCloneOffset } = useEdit();
  const spots = settings.retouch ?? [];
  const ref = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<P | null>(null);          // el puntero, en px CSS de la capa
  const [stroke, setStroke] = useState<P[] | null>(null);       // el trazo que pintas (0-1 de la foto)
  const [pending, setPending] = useState<Spot | null>(null);    // el trazo buscando su origen (o rellenándose)
  const [error, setError] = useState<string | null>(null);
  const [alt, setAlt] = useState(false);
  const [space, setSpace] = useState(false);
  const act = useRef<
    | { kind: "paint"; pts: P[] }
    | { kind: "pan"; x: number; y: number }
    | { kind: "source"; i: number; start: P; dx: number; dy: number }
    | null
  >(null);
  const L = Math.max(w, h);                                    // lado mayor de la vista previa
  const brushR = brush.size / 2 / full;                        // radio del pincel en 0-1 del lado mayor

  // ⌥ (elegir origen al clonar) y espacio (mover la foto), mientras se mantienen
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      setAlt(e.altKey);
      if (e.key === " " && !(e.target as HTMLElement).matches("input, textarea")) {
        e.preventDefault();
        setSpace(e.type === "keydown");
      }
    };
    const blur = () => { setAlt(false); setSpace(false); };
    window.addEventListener("keydown", k);
    window.addEventListener("keyup", k);
    window.addEventListener("blur", blur);
    return () => { window.removeEventListener("keydown", k); window.removeEventListener("keyup", k); window.removeEventListener("blur", blur); };
  }, []);

  const local = (e: { clientX: number; clientY: number }): P => {
    const r = ref.current!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  const toSrc = (s: Settings, [x, y]: P): P =>
    sourcePoint(s, w, h, (x * dpr - cam.x0) / cam.iw, (y * dpr - cam.y0) / cam.ih);
  const toScreen = (s: Settings, [x, y]: P): P => {
    const [u, v] = outputPoint(s, w, h, x, y);
    return [(cam.x0 + u * cam.iw) / dpr, (cam.y0 + v * cam.ih) / dpr];
  };
  const rCss = (r: number) => (r * L * cam.m) / dpr;
  // distancia entre dos puntos de la foto, en fracción del lado mayor
  const dist = (a: P, b: P) => Math.hypot(((a[0] - b[0]) * w) / L, ((a[1] - b[1]) * h) / L);

  const finish = async (pts: P[]) => {
    const st = useDevelop.getState(), path = usePhotos.getState().photo?.path;
    if (!st.settings || !path) return;
    const before = st.settings.retouch ?? [];
    const sp: Spot = {
      mode: brush.mode, pts: pts.map(([x, y]) => [+x.toFixed(6), +y.toFixed(6)] as P), r: +brushR.toFixed(6),
      dx: 0, dy: 0, feather: brush.feather, opacity: brush.opacity,
    };
    if (sp.mode === "ai") {
      sp.id = newId();
      setPending(sp); setError(null);
      try {
        await api.retouchAi(path, sp, before);
      } catch (e) {
        setError((e as Error).message);
        return;
      } finally { setPending(null); }
      if (usePhotos.getState().photo?.path !== path) return;
      const label = spotLabel(sp.mode);
      useDevelop.getState().change((s) => { s.retouch = [...(s.retouch ?? []), sp]; }, label);
      useDevelop.getState().commit(label);
      setSpot((useDevelop.getState().settings?.retouch ?? []).length - 1);
      return;
    }
    let off: P | null = null;
    if (sp.mode === "clone") {
      const ed = useEdit.getState();
      off = ed.cloneOffset ?? (ed.cloneFrom ? [ed.cloneFrom[0] - pts[0][0], ed.cloneFrom[1] - pts[0][1]] : null);
    }
    if (off) {
      [sp.dx, sp.dy] = [+off[0].toFixed(6), +off[1].toFixed(6)];
      setCloneOffset(off);                                     // alineado: los trazos siguientes copian igual
    } else {
      setPending(sp);
      try {
        const r = await api.retouchSource(path, sp, before);
        [sp.dx, sp.dy] = [r.dx, r.dy];
      } catch {
        sp.dx = ((pts[0][0] * w > w / 2 ? -3 : 3) * sp.r * L) / w;
      } finally { setPending(null); }
      if (usePhotos.getState().photo?.path !== path) return;
    }
    const label = spotLabel(sp.mode);
    useDevelop.getState().change((s) => { s.retouch = [...(s.retouch ?? []), sp]; }, label);
    useDevelop.getState().commit(label);
    setSpot((useDevelop.getState().settings?.retouch ?? []).length - 1);
  };

  const down = (e: RPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = local(e);
    if (space) { act.current = { kind: "pan", x: e.clientX, y: e.clientY }; return; }
    const src = toSrc(settings, p);
    if (brush.mode === "clone" && e.altKey) { setCloneFrom(src); return; }
    if (pending) return;
    setSpot(null); setError(null);
    act.current = { kind: "paint", pts: [src] };
    setStroke([src]);
  };
  const move = (e: RPointerEvent<HTMLDivElement>) => {
    const p = local(e);
    setHover(p);
    const a = act.current;
    if (!a) return;
    if (a.kind === "pan") {
      pan(e.clientX - a.x, e.clientY - a.y);
      a.x = e.clientX; a.y = e.clientY;
    } else if (a.kind === "paint") {
      const src = toSrc(settings, p);
      if (dist(src, a.pts[a.pts.length - 1]) >= brushR * 0.3) { a.pts.push(src); setStroke([...a.pts]); }
    } else {
      const s = useDevelop.getState().settings;
      if (!s) return;
      const now = toSrc(s, p);
      const dx = +(a.dx + now[0] - a.start[0]).toFixed(6), dy = +(a.dy + now[1] - a.start[1]).toFixed(6);
      useDevelop.getState().change((x) => {
        const sp = x.retouch?.[a.i];
        if (sp) { sp.dx = dx; sp.dy = dy; }
      }, "Mover origen");
    }
  };
  const up = () => {
    const a = act.current;
    act.current = null;
    if (a?.kind === "paint") {
      setStroke(null);
      void finish(a.pts);
    } else if (a?.kind === "source") useDevelop.getState().commit("Mover origen");
  };
  const grabSource = (i: number) => (e: RPointerEvent) => {
    if (e.button !== 0 || space) return;
    e.stopPropagation();
    ref.current?.setPointerCapture(e.pointerId);
    const sp = spots[i];
    act.current = { kind: "source", i, start: toSrc(settings, local(e)), dx: sp.dx, dy: sp.dy };
  };
  const pick = (i: number) => (e: RPointerEvent) => {
    if (e.button !== 0 || space) return;
    e.stopPropagation();
    setSpot(sel === i ? null : i);
  };

  // un trazo en pantalla: la línea (para dibujarla con el grosor del pincel)
  const path = (pts: P[], dx = 0, dy = 0) => {
    const q = pts.map(([x, y]) => toScreen(settings, [x + dx, y + dy]));
    return q.length === 1 ? `M${q[0][0]} ${q[0][1]}l0.01 0` : "M" + q.map(([x, y]) => `${x} ${y}`).join("L");
  };
  const center = (pts: P[], dx = 0, dy = 0): P => {
    const x = pts.reduce((a, p) => a + p[0], 0) / pts.length, y = pts.reduce((a, p) => a + p[1], 0) / pts.length;
    return toScreen(settings, [x + dx, y + dy]);
  };
  const s = sel !== null ? spots[sel] : null;
  const cursor = space ? (act.current?.kind === "pan" ? "grabbing" : "grab") : "none";
  const cloneHint = brush.mode === "clone" && !cloneFrom && !cloneOffset;

  return (
    <div ref={ref} className="heal-layer" style={{ cursor }} onPointerDown={down} onPointerMove={move} onPointerUp={up}
      onPointerCancel={up} onPointerLeave={() => setHover(null)}>
      <svg className="heal-svg">
        <defs>
          {s && [[0, 0, "d"], ...(s.mode === "ai" ? [] : [[s.dx, s.dy, "s"]])].map(([dx, dy, id]) => (
            <mask key={id as string} id={`heal-${id}`} maskUnits="userSpaceOnUse">
              <rect x="-10000" y="-10000" width="30000" height="30000" fill="white" />
              <path d={path(s.pts, dx as number, dy as number)} stroke="black" strokeWidth={Math.max(0, 2 * rCss(s.r) - 3)}
                strokeLinecap="round" strokeLinejoin="round" fill="none" />
            </mask>
          ))}
        </defs>
        {/* los trazos hechos: un punto cada uno */}
        {spots.map((sp, i) => {
          const [x, y] = toScreen(settings, sp.pts[0]);
          return <circle key={i} className={`heal-pin${i === sel ? " on" : ""}`} cx={x} cy={y} r={5} onPointerDown={pick(i)} />;
        })}
        {/* el elegido: su borde, el del origen (se puede arrastrar) y la flecha del origen al trazo */}
        {s && (() => {
          const R = 2 * rCss(s.r) + 1;
          const [ax, ay] = center(s.pts, s.dx, s.dy), [bx, by] = center(s.pts);
          const len = Math.hypot(bx - ax, by - ay) || 1, ux = (bx - ax) / len, uy = (by - ay) / len, rr = rCss(s.r);
          const x1 = ax + ux * rr, y1 = ay + uy * rr, x2 = bx - ux * (rr + 2), y2 = by - uy * (rr + 2);
          if (s.mode === "ai") return <g className="heal-sel"><path d={path(s.pts)} strokeWidth={R} mask="url(#heal-d)" className="ring" /></g>;
          return (
            <g className="heal-sel">
              {len > 2 * rr + 6 && <>
                <line x1={x1} y1={y1} x2={x2} y2={y2} />
                <path d={`M${x2} ${y2}l${-ux * 8 - uy * 5} ${-uy * 8 + ux * 5}M${x2} ${y2}l${-ux * 8 + uy * 5} ${-uy * 8 - ux * 5}`} />
              </>}
              <path d={path(s.pts)} strokeWidth={R} mask="url(#heal-d)" className="ring" />
              <path d={path(s.pts, s.dx, s.dy)} strokeWidth={R} mask="url(#heal-s)" className="ring src" />
              <path d={path(s.pts, s.dx, s.dy)} strokeWidth={Math.max(8, R)} className="grab" onPointerDown={grabSource(sel!)} />
            </g>
          );
        })()}
        {/* lo que estás pintando (y el trazo mientras busca de dónde copiar) */}
        {(stroke ?? pending?.pts) && (
          <path className="heal-paint" d={path(stroke ?? pending!.pts)} strokeWidth={2 * rCss(pending?.r ?? brushR)} />
        )}
        {/* clonar: el origen elegido con ⌥ clic */}
        {brush.mode === "clone" && cloneFrom && !cloneOffset && (() => {
          const [x, y] = toScreen(settings, cloneFrom);
          return <g className="heal-target"><circle cx={x} cy={y} r={rCss(brushR)} /><path d={`M${x - 6} ${y}h12M${x} ${y - 6}v12`} /></g>;
        })()}
        {/* el pincel */}
        {hover && !space && (() => {
          const [x, y] = hover, R = rCss(brushR);
          if (brush.mode === "clone" && alt) {
            return <g className="heal-target"><circle cx={x} cy={y} r={R} /><path d={`M${x - 8} ${y}h16M${x} ${y - 8}v16`} /></g>;
          }
          const src = cloneOffset && brush.mode === "clone" ? toSrc(settings, hover) : null;
          if (brush.mode === "ai") return <g className="heal-brush ai"><circle cx={x} cy={y} r={R} /></g>;
          const o = src ? toScreen(settings, [src[0] + cloneOffset![0], src[1] + cloneOffset![1]]) : null;
          return (
            <g className="heal-brush">
              <circle cx={x} cy={y} r={R} />
              {brush.feather > 0 && <circle className="inner" cx={x} cy={y} r={R * (1 - 0.8 * brush.feather / 100)} />}
              {o && <circle className="from" cx={o[0]} cy={o[1]} r={R} />}
            </g>
          );
        })()}
      </svg>
      {cloneHint && <div className="heal-tip">Clonar: <b>⌥ clic</b> donde quieres copiar y luego pinta</div>}
      {pending && <div className="heal-tip">{pending.mode === "ai"
        ? <><span className="spin" />✦ Quitando con IA…</> : "Buscando de dónde copiar…"}</div>}
      {error && !pending && <div className="heal-tip err">{error}</div>}
    </div>
  );
}
