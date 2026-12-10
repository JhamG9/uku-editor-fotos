import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Filmstrip } from "../components/Filmstrip";
import { HistogramView } from "../components/HistogramView";
import { IcCopy, IcCrop, IcEdit, IcHeal, IcHistory, IcRedo, IcReset, IcUndo } from "../components/Icons";
import { Viewer } from "../components/Viewer";
import { EditPanel, GeometryPanel, HealPanel, HistoryPanel } from "../panels";
import { useDevelop } from "../store/develop";
import { useEdit, ZOOMS, type Tool, type View } from "../store/edit";
import { useLibrary } from "../store/library";
import { usePhotos } from "../store/photos";

const pct = (z: number) => `${z >= 0.995 ? Math.round(z * 100) : String(+(z * 100).toFixed(1)).replace(".", ",")} %`;

const VIEW_LABEL: Record<View, string> = { despues: "Después", antes: "Antes", dividido: "Antes | Después" };

function Stage() {
  const view = useEdit((s) => s.view);
  const { photo, loading, error, dragging, dismiss } = usePhotos();
  const picker = useLibrary((s) => s.picker);
  return (
    <div className="stage">
      {photo && <Viewer />}
      {!photo && !loading && (
        <div className="empty">
          <img src="/icono.png" alt="" width={56} height={56} />
          <p>Sube tus fotos RAW para empezar</p>
          <p className="hint">o arrastra aquí fotos o una carpeta; se copian a la Mac</p>
          <button className="primary" onClick={() => useLibrary.getState().openPicker()}>Subir fotos… <kbd>⌘⇧I</kbd></button>
        </div>
      )}
      {loading && <div className="overlay">Revelando {loading}…</div>}
      {error && (
        <div className="overlay error" role="alert">
          <span>{error}</span>
          <button className="close" onClick={dismiss} aria-label="Cerrar aviso" title="Cerrar (Esc)">✕</button>
        </div>
      )}
      {photo && view !== "despues" && <span className="tag">{VIEW_LABEL[view]}</span>}
      {dragging && !picker && <div className="drop">Suelta para subir</div>}
    </div>
  );
}

// Barra de abajo, como la de Lightroom: antes/después, deshacer, copiar y pegar ajustes, y el zoom.
function BottomBar() {
  const { view, setView, zoom, setZoom, shownZoom } = useEdit();
  const { settings, clipboard, copy, paste, undo, redo, reset, index, history } = useDevelop();
  const on = !!settings;
  return (
    <div className="bottombar">
      <div className="seg">
        {(["despues", "dividido", "antes"] as View[]).map((v) => (
          <button key={v} className={view === v ? "on" : ""} disabled={!on} onClick={() => setView(v)}
            title={v === "antes" ? "Antes (\\)" : v === "dividido" ? "Dividido (Y)" : "Después"}>
            {v === "despues" ? "Después" : v === "dividido" ? "Dividido" : "Antes"}
          </button>
        ))}
      </div>
      <div className="group-btns">
        <button className="icon-btn" onClick={undo} disabled={!on || index === 0} title="Deshacer (⌘Z)"><IcUndo /></button>
        <button className="icon-btn" onClick={redo} disabled={!on || index >= history.length - 1} title="Rehacer (⌘⇧Z)"><IcRedo /></button>
        <button onClick={copy} disabled={!on} title="Copiar ajustes (⌘⇧C)"><IcCopy /> Copiar ajustes</button>
        <button onClick={paste} disabled={!on || !clipboard} title="Pegar ajustes (⌘⇧V)">Pegar</button>
        <button onClick={() => reset()} disabled={!on} title="Restablecer todo (⌘⇧R)"><IcReset /> Restablecer</button>
        <SeriesButton />
      </div>
      <div className="zoom-ctl">
        <div className="seg">
          <button className={zoom === "encajar" ? "on" : ""} disabled={!on} onClick={() => setZoom("encajar")} title="Encajar: la foto entera (Z)">Encajar</button>
          <button className={zoom === "rellenar" ? "on" : ""} disabled={!on} onClick={() => setZoom("rellenar")} title="Rellenar: que llene el visor">Rellenar</button>
          <button className={zoom === 1 ? "on" : ""} disabled={!on} onClick={() => setZoom(1)} title="100 %: un píxel de la foto por píxel de la pantalla (Z)">1:1</button>
        </div>
        <select value="" disabled={!on} title="Zoom (⌘+ y ⌘−; pellizca o ⌘ + rueda sobre la foto)"
          onChange={(e) => setZoom(Number(e.target.value))}>
          <option value="" hidden>{pct(shownZoom)}</option>
          {[...ZOOMS].reverse().map((z) => <option key={z} value={z}>{pct(z)}</option>)}
        </select>
      </div>
    </div>
  );
}

// Pasar a la serie: lo que corregiste a mano después de ✦ Auto (más cálida, menos altas luces…) se suma a las
// otras fotos tomadas seguidas en el mismo lugar, encima de su propio ✦ Auto. El recorte no se pasa.
function SeriesButton() {
  const path = usePhotos((s) => s.photo?.path);
  const saved = useDevelop((s) => s.saved);
  const [info, setInfo] = useState<{ photos: string[]; correction: boolean } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    api.series(path).then((r) => { if (alive) setInfo(r); }).catch(() => {});
    return () => { alive = false; };
  }, [path, saved]);
  useEffect(() => setMsg(null), [path]);
  const n = (info?.photos.length ?? 1) - 1;
  if (n < 1) return null;
  const go = async () => {
    if (!path) return;
    setBusy(true);
    try {
      await useDevelop.getState().flush();
      const r = await api.seriesApply(path);
      setMsg(`Pasada a ${r.applied.length} foto${r.applied.length === 1 ? "" : "s"}`);
      setTimeout(() => setMsg(null), 4000);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <button onClick={go} disabled={busy || !info?.correction}
      title={info?.correction
        ? `Suma lo que corregiste después de ✦ Auto a ${n === 1 ? "la otra foto tomada" : `las otras ${n} fotos tomadas`} seguida${n === 1 ? "" : "s"} (${info.photos.join(", ")}). El recorte no se pasa.`
        : `Corrige esta foto después de ✦ Auto y pasa la corrección a ${n === 1 ? "la otra foto" : `las otras ${n}`} de la serie`}>
      {busy ? "Pasando…" : msg ?? `Pasar a la serie (${n})`}
    </button>
  );
}

const RAIL: { id: Tool; title: string; icon: () => React.ReactElement; key: string }[] = [
  { id: "editar", title: "Editar", icon: IcEdit, key: "E" },
  { id: "geometria", title: "Enderezar y geometría", icon: IcCrop, key: "R" },
  { id: "corrector", title: "Pincel corrector", icon: IcHeal, key: "Q" },
  { id: "historial", title: "Historial", icon: IcHistory, key: "H" },
];

export function Develop() {
  const { tool, setTool } = useEdit();
  const histogram = usePhotos((s) => s.histogram);
  const ready = useDevelop((s) => !!s.settings && !!s.schema);
  const photo = usePhotos((s) => s.photo);
  const chrome = useEdit((s) => s.chrome);
  const strip = useEdit((s) => s.strip);
  return (
    <main className={`develop chrome-${chrome}${strip ? "" : " no-strip"}`}>
      <div className="center">
        <Stage />
        <BottomBar />
        <Filmstrip />
      </div>
      <aside className="panel-side">
        <HistogramView data={histogram} />
        <div className="panel-scroll">
          {!ready || !photo ? <p className="hint pad">Abre una foto para revelarla</p>
            : tool === "editar" ? <EditPanel /> : tool === "geometria" ? <GeometryPanel />
              : tool === "corrector" ? <HealPanel /> : <HistoryPanel />}
        </div>
      </aside>
      <nav className="rail" aria-label="Herramientas">
        {RAIL.map((t) => (
          <button key={t.id} className={tool === t.id ? "on" : ""} onClick={() => setTool(t.id)} title={`${t.title} (${t.key})`}>
            <t.icon />
          </button>
        ))}
      </nav>
    </main>
  );
}
