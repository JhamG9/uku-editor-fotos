import { useEffect } from "react";
import { api } from "../api/client";
import { fmtSize, useLibrary } from "../store/library";

// Espacio en la Mac y «Liberar espacio» (como en Kanu): borra solo la caché, nunca las fotos.
export function SpacePanel() {
  const { space, refresh, freeSpace, notice } = useLibrary();
  useEffect(() => { void refresh(); }, [refresh]);
  if (!space) return null;
  const low = space.free < space.margin * 2;
  return (
    <div className="space">
      <p className={low ? "warn" : ""}><b>{fmtSize(space.free)}</b> libres en la Mac</p>
      <p className="hint">Fotos {fmtSize(space.fotos)} · Exportados {fmtSize(space.exports)} · Caché {fmtSize(space.cache)}</p>
      <div className="row">
        <button className="small" onClick={freeSpace} disabled={space.cache < 1e6}
          title="Borra las vistas previas y miniaturas guardadas (se regeneran solas). No toca tus fotos.">
          Liberar espacio
        </button>
        <button className="small ghost" onClick={() => api.showFolder()}>Mostrar en Finder</button>
      </div>
      {notice && <p className="ok">{notice}</p>}
    </div>
  );
}
