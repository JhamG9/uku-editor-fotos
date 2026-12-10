import { useEffect } from "react";
import { useStyle } from "../store/style";

// «Mi estilo» en Biblioteca: subes tus RAW con sus JPG finales y Uku aprende cómo editas el color.
export function StylePanel() {
  const { st, notice, refresh, choose, learn, setEnabled, remove } = useStyle();
  useEffect(() => { void refresh(); }, [refresh]);
  if (!st) return null;
  const s = st.state;
  const pct = s.total ? Math.round((100 * s.done) / s.total) : 0;
  const doing = s.kind === "subir" ? "Preparando" : s.kind === "aprender" ? "Aprendiendo" : "Aplicando";
  return (
    <div className="style-panel">
      <p className="hint">Sube tus <b>RAW</b> y los <b>JPG finales</b> que exportaste (mismo nombre; pueden ir juntos o en
        una carpeta). Uku aprende tu color y ✦ Auto lo aplica a cada foto según el tipo de escena.</p>
      <div className="row">
        <button className="small" onClick={() => choose("files")} disabled={s.running}>Subir RAW y JPG…</button>
        <button className="small ghost" onClick={() => choose("folder")} disabled={s.running}>Carpeta…</button>
      </div>

      {st.pairs.length > 0 && (
        <ul className="pairs">
          {st.pairs.map((p) => (
            <li key={p.name} title={p.error ?? undefined}>
              <span className="nm">{p.name}</span>
              <span className={p.raw ? "yes" : "no"}>RAW</span>
              <span className={p.final ? "yes" : "no"}>JPG</span>
              <span className={p.error ? "bad" : p.learned ? "yes" : "no"}>
                {p.error ? "error" : p.learned ? (p.bw ? "✓ ByN" : "✓") : !p.raw ? "falta RAW" : !p.final ? "falta JPG" : "nuevo"}
              </span>
              <button className="x" onClick={() => remove(p.name)} disabled={s.running} title="Quitar este ejemplo">✕</button>
            </li>
          ))}
        </ul>
      )}

      {s.running ? (
        <div>
          <p className="hint">{doing} {Math.min(s.done + 1, s.total)} de {s.total} · {s.stage}</p>
          <div className="progress"><i style={{ width: `${pct}%` }} /></div>
        </div>
      ) : (
        <>
          <button className="primary wide" onClick={learn} disabled={!st.ready}>
            ✦ {st.learned ? (st.pending ? `Aprender ${st.pending} nuevo${st.pending === 1 ? "" : "s"}` : "Volver a aprender") : "Aprender mi estilo"}
          </button>
          <p className="hint">
            {st.learned ? `Aprendido de ${st.learned} ejemplo${st.learned === 1 ? "" : "s"} · ${st.date}`
              : st.ready ? `${st.ready} par${st.ready === 1 ? "" : "es"} listo${st.ready === 1 ? "" : "s"}. Pulsa Aprender.`
              : "Con 10 a 30 pares de escenas distintas aprende bien."}
          </p>
          {st.learned > 0 && (
            <p className="hint">
              También aprende de lo que corriges en Uku después de ✦ Auto (cuando dejas de tocar la foto).
              {st.from_uku > 0 && ` ${st.from_uku} foto${st.from_uku === 1 ? "" : "s"} corregida${st.from_uku === 1 ? "" : "s"} en Uku`}
              {st.last_edit?.name && `, la última ${st.last_edit.name} a las ${st.last_edit.at}`}{st.from_uku > 0 && "."}
            </p>
          )}
        </>
      )}
      {notice && <p className="ok">{notice}</p>}

      <label className="switch">
        <input type="checkbox" checked={st.config.enabled && st.learned > 0} disabled={!st.learned}
          onChange={(e) => setEnabled(e.target.checked)} />
        <span />Usar mi estilo en ✦ Auto
      </label>
      {st.pairs.length > 0 && !s.running && (
        <button className="small ghost danger" onClick={() => remove(null)}>Borrar todo mi estilo</button>
      )}
    </div>
  );
}
