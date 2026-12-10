import { useEffect } from "react";

// «Acerca de Uku»: clic en el nombre de arriba (como en Kanu). Se cierra con un clic en cualquier parte o con Esc.
export function About({ open, version, onClose }: { open: boolean; version: string; onClose: () => void }) {
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", k, true);
    return () => window.removeEventListener("keydown", k, true);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="about" title="Clic para cerrar" onClick={onClose}>
      <div className="about-view">
        <img src="/uku-grande.png" alt="Uku, un oso de anteojos" />
        <div className="about-text">
          <h1>Uku</h1>
          <p className="tagline">Tú haces la foto. Uku la revela.</p>
          <p>Un oso de anteojos con buen ojo para la luz: abre tus RAW con todo su detalle, rescata las luces
            quemadas y las sombras. Devuelve a cada foto el color que viste, sin filtros.</p>
          <p>Aprende cómo editas y le pone tu estilo a cada foto, una a una o a la tanda entera. Después la
            endereza, la recorta y la exporta en JPEG a resolución completa, con los datos de la cámara, lista
            para los bancos de stock.</p>
          <div className="chips"><span>Revela</span><span>Aprende tu estilo</span><span>Endereza</span><span>Recorta</span><span>Exporta</span></div>
          <p className="sign">Hecho a garra, con los anteojos puestos.{version && ` · Uku ${version}`}</p>
        </div>
      </div>
    </div>
  );
}
