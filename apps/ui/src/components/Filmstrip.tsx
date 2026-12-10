import { useEffect, useRef, useState } from "react";
import { api, type Photo } from "../api/client";
import { usePhotos } from "../store/photos";

// Tira de fotos: los RAW de la carpeta de la foto abierta, agrupados por día de la toma (como en Kanu: cada día
// se expande o se contrae con un clic en su cabecera; el de la foto abierta se abre solo). Clic para abrir otra,
// ← → para pasar de foto, y la rueda del ratón o el trackpad la mueven de lado.
export function Filmstrip() {
  const { photos, photo, open: open_ } = usePhotos();
  const ref = useRef<HTMLElement>(null);

  // la rueda vertical mueve la tira de lado (React registra onWheel como pasivo: hace falta el listener a mano)
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;   // el trackpad de lado ya funciona solo
      e.preventDefault();
      el.scrollLeft += e.deltaY;
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  // la foto abierta siempre a la vista
  useEffect(() => {
    ref.current?.querySelector(".frame.on")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [photo?.path]);

  const groups = groupsOf(photos);
  const folder = photo?.path.replace(/\/[^/]*$/, "") ?? "";
  const [state, setState] = useState(loadGroups);
  const toggle = (id: string, open: boolean) => {
    const k = `${folder}|${id}`;
    const next = { open: state.open.filter((x) => x !== k), closed: state.closed.filter((x) => x !== k) };
    (open ? next.closed : next.open).push(k);
    setState(next);
    try { localStorage.setItem("uku.strip", JSON.stringify(next)); } catch { /* sin espacio */ }
  };

  return (
    <footer className="filmstrip" ref={ref}>
      {!photos.length && <span className="hint">Tira de fotos</span>}
      {groups.map((g) => {
        const k = `${folder}|${g.id}`;
        const has = g.photos.some((p) => p.path === photo?.path);
        // como en Kanu: abierto si lo abriste, o si tiene la foto abierta y no lo cerraste; con un solo día, abierto
        const open = state.open.includes(k) || ((has || groups.length === 1) && !state.closed.includes(k));
        const n = g.photos.length;
        return (
          <div key={g.id} className={`strip-grp${open ? " open" : ""}${has ? " has" : ""}`}>
            <button className="strip-head" onClick={() => toggle(g.id, open)}
              title={`${g.title} · ${n} foto${n === 1 ? "" : "s"} · clic para ${open ? "contraer" : "expandir"}`}>
              {!open && <img src={api.thumbUrl(g.photos[0])} alt="" draggable={false} />}
              <span className="chev">▸</span>
              <b>{g.short}</b>
              <small>{g.year}</small>
              <small>{n} foto{n === 1 ? "" : "s"}</small>
              <span className="grp-tags">
                {(["auto", "manual"] as const).map((k) => {
                  const c = g.photos.filter((p) => p.status === k).length;
                  return c ? <i key={k} className={`stag st-${k}`} title={`${c} ${k}`}>{c}</i> : null;
                })}
              </span>
            </button>
            {open && g.photos.map((p) => (
              <button key={p.path} className={`frame ${p.path === photo?.path ? "on" : ""}`} onClick={() => open_(p.path)} title={p.name}>
                <img src={api.thumbUrl(p)} alt="" loading="lazy" draggable={false}
                  onError={(e) => e.currentTarget.classList.add("broken")} />
                <span>{p.name}</span>
                {p.status !== "pendiente" && <i className={`stag st-${p.status}`}>{p.status}</i>}
              </button>
            ))}
          </div>
        );
      })}
    </footer>
  );
}

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

type Group = { id: string; title: string; short: string; year: string; photos: Photo[] };

// Grupos por día de la toma, en el orden que ya trae la lista (por día y por nombre)
function groupsOf(photos: Photo[]): Group[] {
  const out: Group[] = [];
  for (const p of photos) {
    const id = p.day ?? "sin-fecha";
    let g = out[out.length - 1];
    if (!g || g.id !== id) {
      const d = p.day ? new Date(`${p.day}T12:00:00`) : null;
      g = {
        id,
        title: d ? `Tomadas el ${d.toLocaleDateString("es-CO", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}` : "Sin fecha",
        short: d ? `${d.getDate()} ${MONTHS[d.getMonth()]}` : "Sin fecha",
        year: d ? String(d.getFullYear()) : "",
        photos: [],
      };
      out.push(g);
    }
    g.photos.push(p);
  }
  return out;
}

function loadGroups(): { open: string[]; closed: string[] } {
  try {
    const v = JSON.parse(localStorage.getItem("uku.strip") || "{}");
    return { open: Array.isArray(v.open) ? v.open : [], closed: Array.isArray(v.closed) ? v.closed : [] };
  } catch {
    return { open: [], closed: [] };
  }
}
