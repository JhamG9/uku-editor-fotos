import { About } from "./components/About";
import { AutoDialog } from "./components/AutoDialog";
import { useEffect, useState } from "react";
import { api } from "./api/client";
import { IcGear, IcUpload } from "./components/Icons";
import { SpacePanel } from "./components/SpacePanel";
import { UploadDialog } from "./components/UploadDialog";
import { UploadPicker } from "./components/UploadPicker";
import { useLibrary } from "./store/library";
import { Develop } from "./modules/Develop";
import { Library } from "./modules/Library";
import { turnPhoto } from "./store/geometry";
import { stepZoom, useEdit, type Module } from "./store/edit";
import { usePhotos } from "./store/photos";
import { useDevelop } from "./store/develop";

const MODULES: { id: Module; title: string; key: string }[] = [
  { id: "biblioteca", title: "Biblioteca", key: "G" },
  { id: "revelar", title: "Revelar", key: "D" },
];

// Atajos de Lightroom: G y D cambian de módulo, \ es antes/después, Y la vista dividida,
// ← → pasan de foto, Esc cierra un aviso, ⌘⇧I (o ⌘O) sube fotos y ⌘⇧E exporta. ⌘Z deshace, ⌘⇧Z rehace,
// ⌘⇧C y ⌘⇧V copian y pegan ajustes, ⌘⇧R restablece y ⇧A es ✦ Auto. ⌘[ y ⌘] giran 90°; Enter cierra el recorte.
// Zoom: Z o espacio (Encajar ↔ el último zoom), ⌘+ y ⌘−, ⌘0 (Encajar). Tab esconde los paneles de los lados, ⇧Tab todo menos la
// foto y F es pantalla completa, como en Lightroom. I: información sobre la foto; J: lo quemado (rojo) y lo
// negro (azul); /: la tira de fotos.
let lastZoom = 1;

function useShortcuts() {
  const { setModule, toggleBefore, toggleSplit, setTool } = useEdit();
  const { exportPhoto, dismiss } = usePhotos();
  const choose = useLibrary((s) => s.choose);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.matches("textarea, select, [contenteditable], input:not([type=range])")) return;   // escribiendo
      const onRange = t.matches("input[type=range]");
      const k = e.key.toLowerCase();
      const dev = useDevelop.getState();
      if (e.metaKey && !e.altKey && !e.ctrlKey) {
        if ((k === "o" && !e.shiftKey) || (k === "i" && e.shiftKey)) { e.preventDefault(); choose("files"); }
        else if (k === "e" && e.shiftKey) { e.preventDefault(); exportPhoto(); }
        else if (k === "z") { e.preventDefault(); if (e.shiftKey) dev.redo(); else dev.undo(); }
        else if (k === "c" && e.shiftKey) { e.preventDefault(); dev.copy(); }
        else if (k === "v" && e.shiftKey) { e.preventDefault(); dev.paste(); }
        else if (k === "r" && e.shiftKey) { e.preventDefault(); dev.reset(); }
        else if ((e.key === "[" || e.key === "]") && dev.settings) { e.preventDefault(); turnPhoto(e.key === "]" ? 1 : -1); }
        else if (e.key === "=" || e.key === "+" || e.key === "-") {   // ⌘+ y ⌘−: el nivel de zoom siguiente
          e.preventDefault();
          const z = useEdit.getState();
          z.setZoom(stepZoom(z.shownZoom, e.key === "-" ? -1 : 1));
        }
        else if (k === "0") { e.preventDefault(); useEdit.getState().setZoom("encajar"); }
        return;
      }
      if (k === "a" && e.shiftKey && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); void dev.auto(); return; }
      const ed = useEdit.getState(), healing = ed.module === "revelar" && ed.tool === "corrector";
      // [ y ]: el tamaño del pincel, como Photoshop. Por la tecla física también, porque en el teclado español
      // los corchetes van con ⌥.
      const bracket = e.key === "[" || e.key === "]" ? e.key
        : !e.altKey && (e.code === "BracketLeft" || e.code === "BracketRight") ? (e.code === "BracketRight" ? "]" : "[") : null;
      if (healing && bracket && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        const f = bracket === "]" ? 1.15 : 1 / 1.15;
        ed.setBrush({ size: Math.round(Math.min(1500, Math.max(4, ed.brush.size * f))) });
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (healing && (k === "backspace" || k === "delete") && ed.spot !== null && !onRange) {
        e.preventDefault();
        const i = ed.spot;
        dev.change((s) => { s.retouch = (s.retouch ?? []).filter((_, j) => j !== i); }, "Borrar corrección");
        dev.commit("Borrar corrección");
        ed.setSpot(null);
        return;
      }
      if (healing && k === " ") return;                                // espacio: la mano, para mover la foto
      if (k === "g") setModule("biblioteca");
      else if (k === "d") setModule("revelar");
      else if (k === "\\") toggleBefore();
      else if (k === "e") { setModule("revelar"); setTool("editar"); }
      else if (k === "r") { setModule("revelar"); setTool("geometria"); }
      else if (k === "h") { setModule("revelar"); setTool("historial"); }
      else if (k === "q") { setModule("revelar"); setTool(useEdit.getState().tool === "corrector" ? "editar" : "corrector"); }
      else if (k === "z" || k === " ") {       // Z o espacio: Encajar ↔ el último zoom
        e.preventDefault();
        const z = useEdit.getState();
        if (z.zoom === "encajar") z.setZoom(lastZoom); else { if (typeof z.zoom === "number") lastZoom = z.zoom; z.setZoom("encajar"); }
      }
      else if (k === "i") useEdit.getState().toggle("info");
      else if (k === "j") useEdit.getState().toggle("clip");
      else if (k === "/") useEdit.getState().toggle("strip");
      else if (k === "tab") {                  // Tab: sin los paneles de los lados; ⇧Tab: solo la foto
        e.preventDefault();
        const z = useEdit.getState(), want = e.shiftKey ? "foto" : "sin-lados";
        z.setChrome(z.chrome === want ? "todo" : want);
      }
      else if (k === "f") {                    // F: pantalla completa
        if (document.fullscreenElement) void document.exitFullscreen();
        else void document.documentElement.requestFullscreen?.().catch(() => {});
      }
      else if (k === "y") toggleSplit();
      else if (k === "escape") {
        dismiss();
        const ed2 = useEdit.getState();
        if (ed2.tool === "corrector" && ed2.spot !== null) ed2.setSpot(null);
        else if (ed2.tool === "geometria" || ed2.tool === "corrector") setTool("editar");
      }
      else if (k === "enter" && useEdit.getState().tool === "geometria") setTool("editar");
      else if ((k === "arrowleft" || k === "arrowright") && !onRange) {
        const { photos, photo, open, loading } = usePhotos.getState();
        const i = photos.findIndex((p) => p.path === photo?.path);
        const next = photos[i + (k === "arrowright" ? 1 : -1)];
        if (next && !loading) { e.preventDefault(); open(next.path); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setModule, toggleBefore, toggleSplit, setTool, choose, exportPhoto, dismiss]);
}

function Toast() {
  const { exported, dismiss } = usePhotos();
  if (!exported) return null;
  const name = exported.out.split("/").pop();
  return (
    <div className="toast">
      <span>
        Exportada <b>{name}</b> · {exported.width}×{exported.height} en {exported.seconds} s
      </span>
      <button className="small" onClick={() => api.reveal(exported.out)}>Mostrar en Finder</button>
      <button className="small ghost" onClick={dismiss} aria-label="Cerrar">✕</button>
    </div>
  );
}

function Preferences({ onClose }: { onClose: () => void }) {
  const folder = useLibrary((s) => s.space?.folder);
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Preferencias">
        <h3>Preferencias</h3>
        <p className="hint">Todo se guarda en esta Mac:</p>
        <p className="path" title={folder}>{folder}</p>
        <SpacePanel />
        <div className="actions"><button onClick={onClose}>Cerrar</button></div>
      </div>
    </div>
  );
}

export function App() {
  const { module, setModule } = useEdit();
  const { photo, exporting, exportPhoto, resume } = usePhotos();
  const [motor, setMotor] = useState<string | null>(null);
  const [about, setAbout] = useState(false);
  const [prefs, setPrefs] = useState(false);
  useShortcuts();
  const chrome = useEdit((s) => s.chrome);
  useEffect(() => { document.body.dataset.chrome = module === "revelar" ? chrome : "todo"; }, [module, chrome]);
  useEffect(() => {
    api.health().then((h) => setMotor(h.version)).catch(() => setMotor(""));
    resume();
    void useDevelop.getState().init();
    const bye = () => void useDevelop.getState().flush();
    window.addEventListener("beforeunload", bye);
    return () => window.removeEventListener("beforeunload", bye);
  }, [resume]);

  return (
    <>
      <header>
        <button className="brand" onClick={() => setAbout(true)} title="Acerca de Uku">
          <img src="/icono.png" alt="" />
          <span>Uku</span>
        </button>
        <nav className="modules">
          {MODULES.map((m) => (
            <button key={m.id} className={module === m.id ? "on" : ""} onClick={() => setModule(m.id)} title={`${m.title} (${m.key})`}>
              {m.title}
            </button>
          ))}
        </nav>
        <div className="hdr-actions">
          {motor === "" && <span className="motor bad" title="El motor de Uku no responde">sin motor</span>}
          <button className="primary" onClick={() => useLibrary.getState().openPicker()} title="Subir fotos a Uku: elegir o arrastrar"><IcUpload /> Subir</button>
          <button className="accent" onClick={exportPhoto} disabled={!photo || exporting} title="Exportar JPEG (⌘⇧E)">
            {exporting ? "Exportando…" : "Exportar…"}
          </button>
          <button className="icon-btn boxed" onClick={() => setPrefs(true)} title="Preferencias y espacio"><IcGear /></button>
        </div>
      </header>
      {module === "revelar" ? <Develop /> : <Library />}
      <Toast />
      <UploadPicker />
      <UploadDialog />
      <AutoDialog />
      {prefs && <Preferences onClose={() => setPrefs(false)} />}
      <About open={about} version={motor ?? ""} onClose={() => setAbout(false)} />
    </>
  );
}
