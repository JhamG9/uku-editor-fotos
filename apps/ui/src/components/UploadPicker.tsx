import { useEffect } from "react";
import { IcUpload } from "./Icons";
import { fmtSize, useLibrary } from "../store/library";
import { usePhotos } from "../store/photos";

// «Subir fotos»: una ventana para elegir en el Finder (fotos sueltas o una carpeta) o arrastrar las fotos encima,
// y las tarjetas conectadas a un clic. Después sigue el diálogo de subir (nombre de la tanda, espacio, avance).
export function UploadPicker() {
  const { picker, closePicker, choose, prepare, cards } = useLibrary();
  const dragging = usePhotos((s) => s.dragging);
  const busy = useLibrary((s) => !!s.plan);

  useEffect(() => {
    if (!picker) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); closePicker(); } };
    window.addEventListener("keydown", k, true);
    return () => window.removeEventListener("keydown", k, true);
  }, [picker, closePicker]);
  if (!picker || busy) return null;

  const inApp = !!window.ukuApp;
  return (
    <div className="modal-bg" onClick={closePicker}>
      <div className="modal upload-picker" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Subir fotos">
        <h3>⇪ Subir fotos a Uku</h3>
        <div className={`dropzone ${dragging ? "over" : ""}`} onClick={() => void choose("files")} role="button"
          title="Clic para elegir en el Finder">
          <span className="dz-icon"><IcUpload /></span>
          <b>{dragging ? "Suelta para subir" : "Arrastra aquí tus fotos o una carpeta"}</b>
          <small>{inApp ? "o haz clic para elegirlas en el Finder" : "Arrastrar funciona en la app Uku; aquí, haz clic para elegirlas"}</small>
        </div>
        <div className="picker-btns">
          <button onClick={() => void choose("files")}>Elegir fotos… <kbd>⌘⇧I</kbd></button>
          <button onClick={() => void choose("folder")}>Elegir carpeta o tarjeta…</button>
        </div>
        {cards.length > 0 && (
          <div className="picker-cards">
            <p className="hint">Tarjetas conectadas</p>
            {cards.map((c) => (
              <button key={c.path} className="card-row" onClick={() => void prepare([c.path])} disabled={!c.count}>
                <span>💾 <b>{c.name}</b></span>
                <small>{c.count} fotos · {fmtSize(c.bytes)}{c.videos ? ` · ${c.videos} videos (van a Kanu)` : ""}</small>
              </button>
            ))}
          </div>
        )}
        <p className="hint">Solo fotos RAW. Se copian a esta Mac en una tanda y se verifica cada copia; las que ya están no
          se suben dos veces.</p>
        <div className="actions"><button className="ghost" onClick={closePicker}>Cancelar</button></div>
      </div>
    </div>
  );
}
