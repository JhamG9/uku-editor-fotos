import { useState, type ReactNode } from "react";

// Sección plegable de un panel lateral (Navegador, Básicos, Curva de tonos…). extra: botones a la derecha del título.
export function Section({ title, children, open: initial = false, extra, changed }: {
  title: string; children?: ReactNode; open?: boolean; extra?: ReactNode; changed?: boolean;
}) {
  const [open, setOpen] = useState(initial);
  return (
    <section className={`section ${open ? "open" : ""}`}>
      <div className="section-row">
        <button className="section-head" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className="chev">▸</span>
          {title}
          {changed && <span className="dot" title="Con ajustes" />}
        </button>
        {extra}
      </div>
      {open && <div className="section-body">{children}</div>}
    </section>
  );
}
