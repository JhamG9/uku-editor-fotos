import { usePhotos } from "../store/photos";
import { fmtSize, useLibrary } from "../store/library";

// Subir fotos a Uku: resumen, nombre de la tanda, avance y resultado (con el aviso de si se puede formatear).
export function UploadDialog() {
  const { plan, tanda, upload, setTanda, start, cancel, close } = useLibrary();
  if (!plan) return null;
  const running = upload?.status === "subiendo";
  const finished = upload && !running;
  const pct = upload?.bytes ? Math.round(((upload.bytes_done ?? 0) / upload.bytes) * 100) : 0;
  const errors = upload?.errors ?? [];

  return (
    <div className="modal-bg" onClick={() => finished && close()}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Subir fotos">
        <h3>⇪ Subir fotos a Uku</h3>

        {!upload && (
          <>
            <p>
              <b>{plan.count} fotos RAW</b> · {fmtSize(plan.bytes)}
              {plan.card && <> desde la tarjeta <b>«{plan.card}»</b></>}
            </p>
            {plan.already > 0 && <p className="hint">{plan.already} ya están en esta tanda: no se suben dos veces.</p>}
            <label className="field">
              Tanda
              <input value={tanda} onChange={(e) => setTanda(e.target.value)} autoFocus
                onKeyDown={(e) => e.key === "Enter" && plan.ok && start()} />
            </label>
            <p className="hint">Se copian a <span className="path">Fotos/{tanda || "…"}</span> en esta Mac y se verifica cada copia.</p>
            <p className={plan.ok ? "hint" : "warn"}>
              Espacio: {fmtSize(plan.free)} libres · hacen falta {fmtSize(plan.new_bytes)}
              {!plan.ok && <> (más {fmtSize(plan.margin)} de margen). No alcanza: usa «Liberar espacio».</>}
            </p>
            {plan.videos > 0 && <p className="warn">También hay {plan.videos} videos: Uku no los sube. Pásalos a Kanu.</p>}
            <div className="actions">
              <button className="ghost" onClick={close}>Cancelar</button>
              <button className="accent" onClick={start} disabled={!plan.ok || !tanda.trim()}>Subir {plan.count} fotos</button>
            </div>
          </>
        )}

        {running && (
          <>
            <p>Copiando y verificando {upload.done ?? 0} de {upload.count} · {upload.current}</p>
            <div className="progress"><i style={{ width: `${pct}%` }} /></div>
            <div className="actions">
              <button className="ghost" onClick={cancel}>Cancelar</button>
            </div>
          </>
        )}

        {finished && (
          <>
            {upload.status === "listo" ? (
              <p className="ok">
                ✓ {upload.done} fotos en <b>Fotos/{upload.tanda}</b>, verificadas
                {upload.skipped ? ` (${upload.skipped} ya estaban)` : ""}{upload.seconds != null ? ` · ${upload.seconds} s` : ""}.
              </p>
            ) : upload.status === "cancelado" ? (
              <p className="warn">Subida cancelada: {upload.done ?? 0} de {upload.count} fotos quedaron copiadas.</p>
            ) : (
              <div className="warn">
                <p>{errors.length === 1 && !errors[0].name ? errors[0].error : `${errors.length} fotos no se pudieron copiar:`}</p>
                {errors.some((e) => e.name) && (
                  <ul>{errors.slice(0, 6).map((e) => <li key={e.name}>{e.name}: {e.error}</li>)}</ul>
                )}
              </div>
            )}
            {upload.safe_to_format && !(upload.videos ?? 0) && (
              <p className="ok big">Ya puedes formatear la tarjeta «{upload.card}».</p>
            )}
            {upload.safe_to_format && (upload.videos ?? 0) > 0 && (
              <p className="warn">Las fotos están a salvo, pero la tarjeta «{upload.card}» tiene {upload.videos} videos: pásalos a Kanu antes de formatearla.</p>
            )}
            {upload.card && !upload.safe_to_format && <p className="warn">No formatees la tarjeta todavía.</p>}
            <div className="actions">
              <button className="accent" onClick={() => {
                const first = upload.first_dest;
                close();
                if (first) void usePhotos.getState().open(first);
              }}>Ver la tanda</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
