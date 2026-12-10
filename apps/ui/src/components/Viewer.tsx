import { useEffect, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { effective } from "../gl/groups";
import { api, type PhotoInfo } from "../api/client";
import { CropOverlay } from "./CropOverlay";
import { HealOverlay } from "./HealOverlay";
import { cropOf, fullFrame, setDims, type Rect } from "../gl/cropfit";
import { Renderer, type Box, type Cam } from "../gl/renderer";
import { sourcePoint, type Settings, type Spot } from "../gl/params";
import { useDevelop } from "../store/develop";
import { useEdit, ZOOMS, type Zoom } from "../store/edit";
import { usePhotos } from "../store/photos";

let current: Renderer | null = null;
// el tamaño de la salida en píxeles de la vista previa (para el panel de recorte)
export const frameDims = () => ({ w: current?.ow ?? 0, h: current?.oh ?? 0 });
// el lado mayor del RAW en píxeles (para el tamaño del pincel corrector)
export const frameFull = () => Math.max(current?.fullW ?? 0, current?.fullH ?? 0);
setDims((s) => (current ? fullFrame(s, current.w, current.h) : { w: 0, h: 0 }));

const PAD = 22;             // margen alrededor de la foto en Encajar (px CSS)
const MAX_DETAIL = 14e6;    // como mucho, tantos píxeles del RAW por pedazo a resolución completa
type View = Cam & { iw: number; ih: number; z: number; cw: number; ch: number };

// El visor, como el de Lightroom: Encajar, Rellenar o un zoom (100 % = un píxel del RAW por píxel de la pantalla).
// Clic: de Encajar al último zoom en ese punto, y de vuelta. Arrastrar o deslizar con dos dedos mueve la foto;
// pellizcar (o ⌘ + rueda) acerca donde está el puntero. De cerca se ven los píxeles reales del RAW: se piden al
// motor solo para lo que se está viendo. Abajo a la derecha, el navegador muestra dónde estás.
export function Viewer() {
  const ref = useRef<HTMLCanvasElement>(null);
  const photo = usePhotos((s) => s.photo);
  const cropping = useEdit((s) => s.tool === "geometria" && s.view === "despues");
  const healing = useEdit((s) => s.tool === "corrector" && s.view === "despues");
  const autoBusy = useDevelop((s) => s.autoBusy);
  const [ready, setReady] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [view, setView] = useState<View | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const center = useRef({ x: 0.5, y: 0.5 });          // qué punto de la foto (0-1) va al centro del visor
  const last = useRef<number>(1);                     // el zoom al que va el clic desde Encajar
  const cam = useRef<View | null>(null);
  const drag = useRef<{ x: number; y: number; cx: number; cy: number; moved: boolean } | null>(null);
  const redraw = useRef<(dirty?: boolean) => void>(() => {});

  useEffect(() => {
    if (!ref.current) return;
    try {
      current = new Renderer(ref.current);
    } catch (e) {
      setFailed((e as Error).message);
    }
    return () => { current = null; };
  }, []);

  // la foto: a la GPU
  useEffect(() => {
    if (!photo || !current) return;
    let alive = true;
    setReady(null);
    center.current = { x: 0.5, y: 0.5 };
    api.linear(photo).then(({ data, w, h, fw, fh }) => {
      if (!alive || !current) return;
      current.setImage(data, w, h, fw, fh);
      setReady(photo.path);
    }).catch((e) => usePhotos.setState({ error: (e as Error).message }));
    return () => { alive = false; };
  }, [photo]);

  // pincel corrector: la textura lleva los trazos ya corregidos por el motor; cuando cambian (pintar, deshacer,
  // otra foto) se pide solo el pedazo que cambió. Una petición a la vez; si cambió mientras tanto, otra al terminar.
  useEffect(() => {
    if (!ready) return;
    let shown: Spot[] = [], busy = false, alive = true;
    const sync = async () => {
      const r = current, path = usePhotos.getState().photo?.path;
      const want = useDevelop.getState().settings?.retouch ?? [];
      if (busy || !r || !path || JSON.stringify(want) === JSON.stringify(shown)) return;
      busy = true;
      try {
        const x = await api.retouch(path, shown, want);
        if (!alive || current !== r || usePhotos.getState().photo?.path !== path) return;
        if (x.w && x.h) r.patch(x.data, x.w, x.h, x.x, x.y);
        shown = want;
        r.clearDetail();
        redraw.current(true);
        busy = false;
        void sync();
      } catch (e) {
        usePhotos.setState({ error: `Pincel corrector: ${(e as Error).message}` });
      } finally { busy = false; }
    };
    void sync();
    const un = useDevelop.subscribe((st, prev) => { if (st.settings?.retouch !== prev.settings?.retouch) void sync(); });
    return () => { alive = false; un(); };
  }, [ready]);

  // dibujar (un cuadro por vez); con dirty, los ajustes cambiaron: revelar de nuevo y luego el histograma
  useEffect(() => {
    if (!ready) return;
    let frame = 0, pendingDirty = false;
    let histTimer: ReturnType<typeof setTimeout> | undefined;
    let detailTimer: ReturnType<typeof setTimeout> | undefined;
    let detailAbort: AbortController | null = null;

    const wantDetail = (c: View, s: Settings) => {
      clearTimeout(detailTimer);
      const r = current, path = usePhotos.getState().photo?.path;
      if (!r || !path || c.m <= 1.001) return;
      detailTimer = setTimeout(() => {
        // lo que se ve, en 0-1 de la salida, y de dónde sale en la foto
        const u0 = Math.max(0, -c.x0 / c.iw), u1 = Math.min(1, (c.cw - c.x0) / c.iw);
        const v0 = Math.max(0, -c.y0 / c.ih), v1 = Math.min(1, (c.ch - c.y0) / c.ih);
        let l = 1, t = 1, rr = 0, b = 0;
        for (let i = 0; i <= 4; i++) for (let j = 0; j <= 4; j++) {
          const [x, y] = sourcePoint(s, r.w, r.h, u0 + (u1 - u0) * i / 4, v0 + (v1 - v0) * j / 4);
          l = Math.min(l, x); rr = Math.max(rr, x); t = Math.min(t, y); b = Math.max(b, y);
        }
        const px = 2 / r.fullW;          // un par de píxeles de más por el filtro
        l = Math.max(0, l - px); t = Math.max(0, t - px); rr = Math.min(1, rr + px); b = Math.min(1, b + px);
        if (rr <= l || b <= t) return;
        const d = r.detail;
        if (d && d[0] <= l && d[1] <= t && d[2] >= rr && d[3] >= b) return;           // ya está
        const area = (rr - l) * (b - t) * r.fullW * r.fullH;
        if (area > MAX_DETAIL) return;                                                  // muy lejos: basta la vista previa
        // con margen, para poder moverse un poco sin esperar
        const k = Math.min(0.2, (Math.sqrt(MAX_DETAIL / area) - 1) / 2);
        const mx = (rr - l) * k, my = (b - t) * k;
        const box: Box = [Math.max(0, l - mx), Math.max(0, t - my), Math.min(1, rr + mx), Math.min(1, b + my)];
        detailAbort?.abort();
        const ac = new AbortController();
        detailAbort = ac;
        setLoadingDetail(true);
        api.detail(path, box, ac.signal).then((x) => {
          if (ac.signal.aborted || current !== r || usePhotos.getState().photo?.path !== path) return;
          r.setDetail(x.data, x.w, x.h, x.box);
          redraw.current(false);
        }).catch(() => {}).finally(() => { if (detailAbort === ac) { detailAbort = null; setLoadingDetail(false); } });
      }, 140);
    };

    const paint = () => {
        const r = current, canvas = ref.current, st = useDevelop.getState(), schema = st.schema;
        if (!r || !canvas || !st.settings || !schema) return;
        const { view: v, hidden, tool, zoom, clip } = useEdit.getState();
        r.clip = clip;
        let s = effective(st.settings, schema.defaults, hidden);
        const crop = tool === "geometria" && v === "despues";
        // recortando: la foto entera (girada y volteada) y el recorte encima
        if (crop) s = { ...s, geometry: { ...s.geometry, crop_l: 0, crop_t: 0, crop_r: 1, crop_b: 1 } };
        const dpr = window.devicePixelRatio || 1, rect = canvas.getBoundingClientRect();
        const cw = Math.max(1, Math.round(rect.width * dpr)), ch = Math.max(1, Math.round(rect.height * dpr));
        r.resize(cw, ch);
        if (pendingDirty) r.invalidate();
        const shown = v === "antes" ? schema.defaults : s;
        r.fit(shown);
        const c = crop ? cropCamera(r, cw, ch, dpr, useEdit.getState().cropView ?? cropOf(st.settings))
          : camera(r, cw, ch, dpr, zoom, center.current);
        cam.current = c;
        if (v === "antes") r.draw(schema.defaults, c);
        else if (v === "dividido") r.draw(s, c, schema.defaults, 0.5);
        else r.draw(s, c);
        setView((p) => (p && p.m === c.m && p.x0 === c.x0 && p.y0 === c.y0 && p.cw === c.cw && p.ch === c.ch ? p : c));
        if (Math.abs(useEdit.getState().shownZoom - c.z) > 1e-4) useEdit.setState({ shownZoom: c.z });
        wantDetail(c, shown);
        if (pendingDirty) {
          clearTimeout(histTimer);
          histTimer = setTimeout(() => {
            const h = current?.histogram(shown);
            if (h) usePhotos.setState({ histogram: h });
          }, 90);
        }
        pendingDirty = false;
    };
    const draw = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(paint); };
    redraw.current = (dirty = false) => { pendingDirty ||= dirty; draw(); };
    (window as unknown as { ukuPaint: () => void }).ukuPaint = () => { cancelAnimationFrame(frame); paint(); };   // depurar
    redraw.current(true);
    const a = useDevelop.subscribe((st, prev) => { if (st.settings !== prev.settings) redraw.current(true); });
    const b = useEdit.subscribe((st, prev) => {
      if (st.view !== prev.view || st.hidden !== prev.hidden || st.tool !== prev.tool || st.clip !== prev.clip) redraw.current(true);
      else if (st.zoom !== prev.zoom || st.cropView !== prev.cropView) redraw.current(false);
    });
    const ro = new ResizeObserver(() => redraw.current(false));
    if (ref.current) ro.observe(ref.current);
    return () => {
      a(); b(); ro.disconnect(); cancelAnimationFrame(frame); clearTimeout(histTimer); clearTimeout(detailTimer);
      detailAbort?.abort();
    };
  }, [ready]);

  // acercar o alejar a z dejando quieto el punto (px, py) de la pantalla (en píxeles de pantalla)
  const zoomAt = (px: number, py: number, z: number) => {
    const c = cam.current, r = current;
    if (!c || !r) return;
    const fit = camera(r, c.cw, c.ch, window.devicePixelRatio || 1, "encajar", center.current).z;
    z = Math.min(16, Math.max(Math.min(fit, ZOOMS[0]), z));
    const u = (px - c.x0) / c.iw, v = (py - c.y0) / c.ih;
    const iw = z * r.fullScale * r.ow, ih = z * r.fullScale * r.oh;
    center.current = { x: (c.cw / 2 - (px - u * iw)) / iw, y: (c.ch / 2 - (py - v * ih)) / ih };
    useEdit.getState().setZoom(z);
    redraw.current(false);
  };

  // pellizcar o ⌘ + rueda: zoom; deslizar con dos dedos: mover
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const c = cam.current;
      if (!c || useEdit.getState().tool === "geometria") return;
      const dpr = window.devicePixelRatio || 1, rect = el.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) {
        zoomAt((e.clientX - rect.left) * dpr, (e.clientY - rect.top) * dpr, c.z * Math.exp(-e.deltaY * (e.ctrlKey ? 0.012 : 0.003)));
      } else if (c.iw > c.cw || c.ih > c.ch) {
        const k = e.deltaMode === 1 ? 16 : 1;
        center.current = { x: center.current.x + (e.deltaX * k * dpr) / c.iw, y: center.current.y + (e.deltaY * k * dpr) / c.ih };
        redraw.current(false);
      }
    };
    // Safari y la ventana de Uku (WebKit) mandan el pellizco como gesto, no como rueda
    type Gesture = UIEvent & { scale: number; clientX: number; clientY: number };
    let start = 1;
    const onStart = (e: Event) => { e.preventDefault(); start = cam.current?.z ?? 1; };
    const onChange = (e: Event) => {
      e.preventDefault();
      const g = e as Gesture, c = cam.current;
      if (!c || useEdit.getState().tool === "geometria") return;
      const dpr = window.devicePixelRatio || 1, rect = el.getBoundingClientRect();
      zoomAt((g.clientX - rect.left) * dpr, (g.clientY - rect.top) * dpr, start * g.scale);
    };
    const host = el.parentElement ?? el;          // el escenario: también bajo el pincel corrector
    host.addEventListener("wheel", onWheel, { passive: false });
    host.addEventListener("gesturestart", onStart);
    host.addEventListener("gesturechange", onChange);
    return () => {
      host.removeEventListener("wheel", onWheel);
      host.removeEventListener("gesturestart", onStart);
      host.removeEventListener("gesturechange", onChange);
    };
  }, []);

  // mantener apretado en Encajar: acerca mientras se aprieta (y se puede mover); al soltar, vuelve. Como Lightroom.
  const hold = useRef<{ timer: ReturnType<typeof setTimeout> | undefined; on: boolean }>({ timer: undefined, on: false });
  const down = (e: RPointerEvent<HTMLCanvasElement>) => {
    if (e.button !== 0 || cropping) return;
    (e.target as Element).setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY, cx: center.current.x, cy: center.current.y, moved: false };
    clearTimeout(hold.current.timer);
    if (useEdit.getState().zoom !== "encajar") return;
    const rect = e.currentTarget.getBoundingClientRect(), px = e.clientX, py = e.clientY;
    hold.current.timer = setTimeout(() => {
      const d = drag.current, c = cam.current;
      if (!d || d.moved || !c) return;
      const dpr = window.devicePixelRatio || 1, x = (px - rect.left) * dpr, y = (py - rect.top) * dpr;
      if (x < c.x0 || y < c.y0 || x > c.x0 + c.iw || y > c.y0 + c.ih) return;
      hold.current.on = true;
      zoomAt(x, y, last.current);
      drag.current = { x: px, y: py, cx: center.current.x, cy: center.current.y, moved: true };
    }, 260);
  };
  const move = (e: RPointerEvent<HTMLCanvasElement>) => {
    const d = drag.current, c = cam.current;
    if (!d || !c) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) { d.moved = true; if (!hold.current.on) clearTimeout(hold.current.timer); }
    if (!d.moved || (c.iw <= c.cw && c.ih <= c.ch)) return;
    const dpr = window.devicePixelRatio || 1;
    center.current = { x: d.cx - (dx * dpr) / c.iw, y: d.cy - (dy * dpr) / c.ih };
    redraw.current(false);
  };
  const up = (e: RPointerEvent<HTMLCanvasElement>) => {
    const d = drag.current, c = cam.current;
    drag.current = null;
    clearTimeout(hold.current.timer);
    if (hold.current.on) { hold.current.on = false; useEdit.getState().setZoom("encajar"); return; }
    if (!d || d.moved || !c) return;
    const zoom = useEdit.getState().zoom;
    if (typeof zoom === "number" || zoom === "rellenar") {
      if (typeof zoom === "number") last.current = zoom;
      useEdit.getState().setZoom("encajar");
      return;
    }
    const dpr = window.devicePixelRatio || 1, rect = e.currentTarget.getBoundingClientRect();
    const px = (e.clientX - rect.left) * dpr, py = (e.clientY - rect.top) * dpr;
    if (px < c.x0 || py < c.y0 || px > c.x0 + c.iw || py > c.y0 + c.ih) return;
    zoomAt(px, py, last.current);
  };

  // mover la foto (px CSS), para el pincel corrector con espacio
  const panBy = (dx: number, dy: number) => {
    const c = cam.current, d = window.devicePixelRatio || 1;
    if (!c || (c.iw <= c.cw && c.ih <= c.ch)) return;
    center.current = { x: center.current.x - (dx * d) / c.iw, y: center.current.y - (dy * d) / c.ih };
    redraw.current(false);
  };

  // navegador: llevar el centro a ese punto de la foto
  const goTo = (x: number, y: number) => { center.current = { x, y }; redraw.current(false); };

  const shown = ready && ready === photo?.path;
  const dpr = window.devicePixelRatio || 1;
  const zoomed = !!view && (view.iw > view.cw + 1 || view.ih > view.ch + 1);
  return (
    <>
      <canvas ref={ref} className="photo"
        style={{ visibility: shown ? "visible" : "hidden", cursor: cropping ? "default" : zoomed ? "grab" : "zoom-in" }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} />
      {cropping && shown && view && current && (
        <CropOverlay box={{ x: view.x0 / dpr, y: view.y0 / dpr, width: view.iw / dpr, height: view.ih / dpr }}
          {...full(current)} />
      )}
      {healing && shown && view && current && (
        <HealOverlay cam={view} dpr={dpr} w={current.w} h={current.h} full={Math.max(current.fullW, current.fullH)} pan={panBy} />
      )}
      {shown && zoomed && !cropping && view && <Navigator view={view} goTo={goTo} />}
      {shown && loadingDetail && <div className="detail-tag">Cargando detalle…</div>}
      {shown && autoBusy && <div className="auto-busy"><span className="spin" />✦ Ajustando la foto…</div>}
      {shown && <InfoOverlay />}
      {failed && <div className="overlay error">{failed}</div>}
      {photo && !shown && !failed && <div className="overlay">Preparando {photo.name}…</div>}
    </>
  );
}

// Dónde va la foto en el lienzo (cw × ch píxeles de pantalla) con este zoom. Ajusta el centro para que la foto
// no se salga del visor cuando es más grande que él.
function camera(r: Renderer, cw: number, ch: number, dpr: number, zoom: Zoom, center: { x: number; y: number }): View {
  const fs = r.fullScale, ow = r.ow, oh = r.oh;
  let m = zoom === "encajar" ? Math.min((cw - 2 * PAD * dpr) / ow, (ch - 2 * PAD * dpr) / oh)
    : zoom === "rellenar" ? Math.max(cw / ow, ch / oh) : zoom * fs;
  m = Math.max(m, 1e-3);
  const iw = m * ow, ih = m * oh;
  let x0: number, y0: number;
  if (iw <= cw) { x0 = (cw - iw) / 2; center.x = 0.5; }
  else { x0 = Math.min(0, Math.max(cw - iw, cw / 2 - center.x * iw)); center.x = (cw / 2 - x0) / iw; }
  if (ih <= ch) { y0 = (ch - ih) / 2; center.y = 0.5; }
  else { y0 = Math.min(0, Math.max(ch - ih, ch / 2 - center.y * ih)); center.y = (ch / 2 - y0) / ih; }
  return { m, x0, y0, iw, ih, z: m / fs, cw, ch };
}

// el cuadro entero (sin recortar) de la foto abierta, en píxeles de la vista previa
function full(r: Renderer) {
  const s = useDevelop.getState().settings;
  const f = s ? fullFrame(s, r.w, r.h) : { w: r.ow, h: r.oh };
  return { wo: f.w, ho: f.h };
}

// Recortando, como Lightroom: el recorte llena el visor (con margen) y queda centrado; la foto de alrededor se
// ve oscurecida y puede salirse del visor.
const CROP_PAD = 46;
function cropCamera(r: Renderer, cw: number, ch: number, dpr: number, c: Rect): View {
  const fs = r.fullScale, ow = r.ow, oh = r.oh, pad = CROP_PAD * dpr;
  const m = Math.max(1e-3, Math.min((cw - 2 * pad) / ((c.r - c.l) * ow), (ch - 2 * pad) / ((c.b - c.t) * oh)));
  const iw = m * ow, ih = m * oh;
  const x0 = cw / 2 - ((c.l + c.r) / 2) * iw, y0 = ch / 2 - ((c.t + c.b) / 2) * ih;
  return { m, x0, y0, iw, ih, z: m / fs, cw, ch };
}

// La información sobre la foto (tecla I), arriba a la izquierda, como en Lightroom.
function InfoOverlay() {
  const on = useEdit((s) => s.info);
  const path = usePhotos((s) => s.photo?.path);
  const [info, setInfo] = useState<PhotoInfo | null>(null);
  useEffect(() => {
    if (!on || !path) return;
    let alive = true;
    api.info(path).then((i) => { if (alive) setInfo(i); }).catch(() => {});
    return () => { alive = false; };
  }, [on, path]);
  if (!on || !info) return null;
  const mp = (info.size[0] * info.size[1]) / 1e6;
  return (
    <div className="info-overlay">
      <b>{info.name}</b>
      <span>{info.date}{info.date && " · "}{info.size[0]} × {info.size[1]} ({mp.toFixed(1).replace(".", ",")} MP)</span>
      {(info.camera || info.lens) && <span>{[info.camera, info.lens].filter(Boolean).join(" · ")}</span>}
      {info.exposure && <span>{info.exposure}</span>}
    </div>
  );
}

// La foto chiquita con un recuadro en lo que se ve. Clic o arrastrar: ir ahí.
function Navigator({ view, goTo }: { view: View; goTo: (x: number, y: number) => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const histogram = usePhotos((s) => s.histogram);       // cambia cuando hay miniatura nueva
  const [dragging, setDragging] = useState(false);
  const th = current?.thumb;
  const W = 200, H = th ? Math.min(150, Math.round((W * th.h) / th.w)) : 133;
  const w = th ? Math.round(Math.min(W, (H * th.w) / th.h)) : W;
  useEffect(() => {
    const c = ref.current, t = current?.thumb;
    if (!c || !t) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(w * dpr); c.height = Math.round(H * dpr);
    const ctx = c.getContext("2d")!;
    const src = new OffscreenCanvas(t.w, t.h);
    const img = new ImageData(t.w, t.h), row = t.w * 4;
    for (let y = 0; y < t.h; y++) img.data.set(t.px.subarray((t.h - 1 - y) * row, (t.h - y) * row), y * row);
    src.getContext("2d")!.putImageData(img, 0, 0);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(src, 0, 0, c.width, c.height);
    // lo que se ve
    const u0 = Math.max(0, -view.x0 / view.iw), u1 = Math.min(1, (view.cw - view.x0) / view.iw);
    const v0 = Math.max(0, -view.y0 / view.ih), v1 = Math.min(1, (view.ch - view.y0) / view.ih);
    ctx.fillStyle = "rgba(0,0,0,.45)";
    ctx.beginPath();
    ctx.rect(0, 0, c.width, c.height);
    ctx.rect(u1 * c.width, v0 * c.height, -(u1 - u0) * c.width, (v1 - v0) * c.height);
    ctx.fill("evenodd");
    ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5 * dpr;
    ctx.strokeRect(u0 * c.width, v0 * c.height, (u1 - u0) * c.width, (v1 - v0) * c.height);
  }, [view, histogram, w, H]);
  const at = (e: RPointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    goTo(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)));
  };
  return (
    <canvas ref={ref} className="navigator" style={{ width: w, height: H }} title="Navegador: clic o arrastra para moverte"
      onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); setDragging(true); at(e); }}
      onPointerMove={(e) => { if (dragging) at(e); }} onPointerUp={() => setDragging(false)} />
  );
}

// Prueba de paridad: lo que dibuja la GPU contra el revelado de referencia del motor (Python).
// En la consola de la app: await ukuParity() o await ukuParity({basic: {clarity: 50}}).
async function parity(over?: Partial<Settings>) {
  const r = current, { settings, path } = useDevelop.getState();
  if (!r || !settings || !path) throw new Error("Abre una foto primero");
  const s = structuredClone(settings);
  for (const [k, v] of Object.entries(over ?? {})) Object.assign((s as Record<string, object>)[k], v);
  const gpu = r.pixels(s);
  const size = [r.ow, r.oh];                 // ahora: el visor puede volver a dibujar mientras llega el motor
  const bmp = await createImageBitmap(await api.render(path, s));
  if (bmp.width !== size[0] || bmp.height !== size[1]) return { ok: false, size, motor: [bmp.width, bmp.height] };
  const c = new OffscreenCanvas(bmp.width, bmp.height);
  const ctx = c.getContext("2d")!;
  ctx.drawImage(bmp, 0, 0);
  const ref = ctx.getImageData(0, 0, bmp.width, bmp.height).data;
  const hist = new Array(256).fill(0);
  let sum = 0, n = 0;
  for (let i = 0; i < ref.length; i += 4) {
    for (let k = 0; k < 3; k++) {
      const d = Math.abs(ref[i + k] - gpu[i + k]);
      hist[d]++; sum += d; n++;
    }
  }
  let acc = 0, p99 = 0, p999 = 0;
  for (let d = 0; d < 256; d++) {
    acc += hist[d];
    if (!p99 && acc >= n * 0.99) p99 = d;
    if (!p999 && acc >= n * 0.999) { p999 = d; break; }
  }
  let max = 255;
  while (max > 0 && !hist[max]) max--;
  useDevelop.setState({ settings: { ...useDevelop.getState().settings! } });   // vuelve a dibujar lo de antes
  const ok = sum / n < 1 && p99 <= 3;
  return { ok, media: +(sum / n).toFixed(3), p99, p999, max, size };
}
(window as unknown as { ukuParity: typeof parity }).ukuParity = parity;
(window as unknown as { ukuRenderer: () => Renderer | null }).ukuRenderer = () => current;   // para depurar en la consola
