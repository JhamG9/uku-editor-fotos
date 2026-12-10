import { useEffect } from "react";
import { api } from "../api/client";
import { useAutoDialog } from "../components/AutoDialog";
import { SpacePanel } from "../components/SpacePanel";
import { StylePanel } from "../components/StylePanel";
import { useStyle } from "../store/style";
import { usePhotos } from "../store/photos";
import { fmtSize, useLibrary } from "../store/library";

// Biblioteca: subir fotos (desde una tarjeta o cualquier carpeta), las tandas subidas y el espacio.
export function Library() {
  const { tandas, cards, folder, refresh, choose, prepare } = useLibrary();
  const open = usePhotos((s) => s.open);
  const { st } = useStyle();
  const styled = !!st && st.learned > 0 && st.config.enabled;
  useEffect(() => { void refresh(); }, [refresh]);

  return (
    <main className="library">
      <aside className="side left">
        <section className="lib-box">
          <h4>Subir fotos</h4>
          {cards.map((c) => (
            <button key={c.path} className="accent wide" onClick={() => prepare([c.path])} disabled={!c.count}>
              Tarjeta «{c.name}» · {c.count} fotos
            </button>
          ))}
          <button className="wide" onClick={() => choose("files")}>Elegir fotos… <kbd>⌘⇧I</kbd></button>
          <button className="wide" onClick={() => choose("folder")}>Elegir carpeta…</button>
          <p className="hint">O arrastra fotos o una carpeta a la ventana. Se copian a la Mac y se verifican.</p>
        </section>
        <section className="lib-box">
          <h4>Mi estilo</h4>
          <StylePanel />
        </section>
        <section className="lib-box">
          <h4>Espacio</h4>
          <SpacePanel />
        </section>
      </aside>

      <div className="grid-wrap">
        <p className="hint path" title={folder}>Tandas en {folder}</p>
        {!tandas.length && <div className="empty"><p>Todavía no subiste fotos</p></div>}
        <div className="grid">
          {tandas.map((t) => (
            <div key={t.name} className="tanda-card">
              <button className="tanda" onClick={() => open(t.first)}>
                <img src={api.thumbOf(t.first)} alt="" loading="lazy" draggable={false} />
                <span className="nm">{t.name}</span>
                <span className="hint">{t.count} fotos · {fmtSize(t.bytes)}</span>
              </button>
              <span className="tanda-tags">
                {(["auto", "manual"] as const).filter((k) => t.status?.[k]).map((k) => (
                  <i key={k} className={`stag st-${k}`}>{t.status[k]} {k}</i>
                ))}
              </span>
              <button className="small ghost tanda-auto" disabled={!!st?.state.running}
                onClick={() => useAutoDialog.getState().show(t.folder)}
                title="✦ Auto a las fotos de la tanda (las que moviste a mano no se tocan)">
                ✦ {styled ? "Mi estilo" : "Auto"} a toda la tanda…
              </button>
            </div>
          ))}
        </div>
      </div>
    </main>
  );
}
