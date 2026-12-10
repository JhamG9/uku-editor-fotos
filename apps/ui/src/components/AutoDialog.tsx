import { useEffect, useState } from "react";
import { create } from "zustand";
import { type Fix, type Status } from "../api/client";
import { loadFix, useDevelop } from "../store/develop";
import { useLibrary } from "../store/library";
import { usePhotos } from "../store/photos";
import { useStyle } from "../store/style";

// ✦ Auto, como en Kanu: primero pregunta qué corregir (esta foto o una tanda entera) y qué arreglar además del
// color (ruido, enderezar). Las fotos que moviste a mano («Manual») no se tocan salvo que lo pidas.
export const useAutoDialog = create<{ open: boolean; show: (folder?: string) => void; hide: () => void; folder?: string }>((set) => ({
  open: false,
  show: (folder) => set({ open: true, folder }),
  hide: () => set({ open: false }),
}));

const THIS = "__foto__";
const LABEL: Record<Status, string> = { auto: "auto", manual: "manual", pendiente: "sin tocar" };

export function AutoDialog() {
  const { open, hide, folder: preset } = useAutoDialog();
  const photo = usePhotos((s) => s.photo);
  const photos = usePhotos((s) => s.photos);
  const { tandas, refresh } = useLibrary();
  const { st, applyTanda } = useStyle();
  const [pick, setPick] = useState<string>(THIS);
  const [fix, setFix] = useState<Fix>(loadFix);
  const [redo, setRedo] = useState(false);
  const [started, setStarted] = useState(false);
  const styled = !!st && st.learned > 0 && st.config.enabled;

  useEffect(() => {
    if (!open) return;
    void refresh();
    void useStyle.getState().refresh();
    setPick(preset ?? (photo ? THIS : ""));
    setStarted(false);
    setRedo(false);
  }, [open, preset, photo, refresh]);
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); hide(); } };
    window.addEventListener("keydown", k, true);
    return () => window.removeEventListener("keydown", k, true);
  }, [open, hide]);
  if (!open) return null;

  // la carpeta de la foto abierta, si no es una de las tandas (una carpeta cualquiera que abriste)
  const here = photo ? photo.path.slice(0, photo.path.lastIndexOf("/")) : null;
  const options: { id: string; name: string; count: number; status: Record<Status, number> }[] = tandas.map((t) => ({
    id: t.folder, name: t.name, count: t.count, status: t.status,
  }));
  if (here && !options.some((o) => o.id === here)) {
    const status = { pendiente: 0, auto: 0, manual: 0 };
    for (const p of photos) status[p.status] += 1;
    options.unshift({ id: here, name: `Esta carpeta (${here.split("/").pop()})`, count: photos.length, status });
  }
  const chosen = options.find((o) => o.id === pick);
  const todo = chosen ? (redo ? chosen.count : chosen.count - chosen.status.manual) : 1;
  const running = !!st?.state.running && st.state.kind === "tanda";
  const done = started && !running;

  const go = async () => {
    try { localStorage.setItem("uku.fix", JSON.stringify(fix)); } catch { /* */ }
    if (pick === THIS) {
      hide();
      await useDevelop.getState().auto(fix);
      return;
    }
    if (!chosen) return;
    setStarted(true);
    await applyTanda(chosen.id, chosen.name, redo, fix);
  };

  return (
    <div className="modal-bg" onClick={() => (!running ? hide() : undefined)}>
      <div className="modal auto-dialog" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="✦ Auto">
        <h3>✦ Auto {styled ? "con tu estilo" : ""}</h3>
        {!started ? (
          <>
            <p className="hint">¿Qué quieres corregir?</p>
            <div className="auto-list">
              {photo && (
                <label className={pick === THIS ? "on" : ""}>
                  <input type="radio" checked={pick === THIS} onChange={() => setPick(THIS)} />
                  <span><b>Solo esta foto</b><small>{photo.name}</small></span>
                </label>
              )}
              {options.map((o) => (
                <label key={o.id} className={pick === o.id ? "on" : ""}>
                  <input type="radio" checked={pick === o.id} onChange={() => setPick(o.id)} />
                  <span><b>{o.name}</b>
                    <small>{o.count} fotos ·{" "}
                      {(["auto", "manual", "pendiente"] as Status[]).filter((k) => o.status[k]).map((k) => (
                        <i key={k} className={`stag st-${k}`}>{o.status[k]} {LABEL[k]}</i>
                      ))}
                    </small>
                  </span>
                </label>
              ))}
            </div>
            <p className="hint">Además del color{styled ? " (con tu estilo)" : ""}:</p>
            <label className="check"><input type="checkbox" checked={fix.noise} onChange={(e) => setFix({ ...fix, noise: e.target.checked })} />
              Quitar el ruido <small>según el ISO y cuánto se aclara</small></label>
            <label className="check"><input type="checkbox" checked={fix.straighten} onChange={(e) => setFix({ ...fix, straighten: e.target.checked })} />
              Enderezar <small>si encuentra el horizonte o una línea larga; no toca tu recorte</small></label>
            {chosen && chosen.status.manual > 0 && (
              <label className="check"><input type="checkbox" checked={redo} onChange={(e) => setRedo(e.target.checked)} />
                También las {chosen.status.manual} que moviste a mano <small>se pierden tus ajustes (quedan en su historial)</small></label>
            )}
            <div className="actions">
              <button onClick={hide}>Cancelar</button>
              <button className="primary" onClick={go} disabled={!pick}>
                ✦ Corregir {pick === THIS ? "esta foto" : `${todo} foto${todo === 1 ? "" : "s"}`}
              </button>
            </div>
            {chosen && !redo && chosen.status.manual > 0 && <p className="hint">Las {chosen.status.manual} «manual» no se tocan.</p>}
          </>
        ) : (
          <>
            <p>{running ? `Corrigiendo «${chosen?.name}»… ${st!.state.done} de ${st!.state.total}` : useStyle.getState().notice ?? "Listo"}</p>
            {running && <div className="progress"><i style={{ width: `${(100 * st!.state.done) / Math.max(1, st!.state.total)}%` }} /></div>}
            {running && st!.state.stage && <p className="hint">{st!.state.stage}</p>}
            <div className="actions"><button className="primary" onClick={hide} disabled={!done}>{done ? "Listo" : "Trabajando…"}</button></div>
          </>
        )}
      </div>
    </div>
  );
}
