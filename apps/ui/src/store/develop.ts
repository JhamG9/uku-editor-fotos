// Estado de la edición de la foto abierta: los ajustes, el historial (deshacer/rehacer) y el portapapeles.
// La receta .uku.json es este mismo estado guardado; se guarda sola poco después de cada cambio.
import { create } from "zustand";
import { api, type Fix, type Schema, type Status, type Step } from "../api/client";
import { points, type Settings } from "../gl/params";
import { forgetBase, keepInside } from "../gl/cropfit";
import { usePhotos } from "./photos";

type DevelopState = {
  schema: Schema | null;
  path: string | null;
  settings: Settings | null;
  history: Step[];
  index: number;
  clipboard: Settings | null;
  saved: number;                         // sube cada vez que se guarda (para refrescar el navegador)
  init: () => Promise<void>;
  load: (path: string) => Promise<void>;
  // cambio en vivo; label: el paso del historial que se anota cuando el gesto termina
  change: (fn: (s: Settings) => void, label: string) => void;
  commit: (label: string) => void;
  undo: () => void;
  redo: () => void;
  jump: (i: number) => void;
  reset: (panel?: keyof Settings) => void;
  copy: () => void;
  paste: () => void;
  auto: (fix?: Fix) => Promise<void>;
  autoBusy: boolean;           // ✦ Auto calculando (para mostrar que está trabajando)
  flush: () => Promise<void>;
};

const clone = <T,>(x: T): T => structuredClone(x);
let commitTimer: ReturnType<typeof setTimeout> | undefined;
let saveTimer: ReturnType<typeof setTimeout> | undefined;
let pendingLabel: string | null = null;
let dirty = false;                       // hay cambios sin guardar (abrir y mirar no crea recetas)

export const fmt = (v: number, step = 1) => {
  const d = step < 0.1 ? 2 : step < 1 ? 1 : 0;
  const t = Math.abs(v).toFixed(d).replace(".", ",");
  return v > 0 ? `+${t}` : v < 0 ? `−${t}` : t;
};

export const useDevelop = create<DevelopState>((set, get) => {
  const save = () => {
    dirty = true;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => void get().flush(), 500);
  };

  return {
    schema: null,
    path: null,
    settings: null,
    history: [],
    index: 0,
    clipboard: null,
    saved: 0,

    init: async () => {
      if (!get().schema) set({ schema: await api.schema() });
    },

    load: async (path) => {
      await get().flush();
      await get().init();
      const r = await api.recipe(path);
      forgetBase();
      set({ path, settings: r.settings, history: r.history, index: r.index });
    },

    change: (fn, label) => {
      const s = get().settings;
      if (!s) return;
      const next = clone(s);
      fn(next);
      keepInside(s, next);                        // el recorte nunca se sale de la foto
      set({ settings: next });
      pendingLabel = label;
      clearTimeout(commitTimer);
      commitTimer = setTimeout(() => { if (pendingLabel) get().commit(pendingLabel); }, 450);
    },

    commit: (label) => {
      clearTimeout(commitTimer);
      pendingLabel = null;
      const { settings, history, index } = get();
      if (!settings) return;
      if (JSON.stringify(history[index]?.settings) === JSON.stringify(settings)) return;
      const h = [...history.slice(0, index + 1), { label, settings: clone(settings) }];
      set({ history: h, index: h.length - 1 });
      save();
    },

    undo: () => {
      forgetBase();
      if (pendingLabel) get().commit(pendingLabel);
      const { index, history } = get();
      if (index > 0) { set({ index: index - 1, settings: clone(history[index - 1].settings) }); save(); }
    },
    redo: () => {
      forgetBase();
      const { index, history } = get();
      if (index < history.length - 1) { set({ index: index + 1, settings: clone(history[index + 1].settings) }); save(); }
    },
    jump: (i) => {
      forgetBase();
      const { history } = get();
      if (history[i]) { set({ index: i, settings: clone(history[i].settings) }); save(); }
    },

    reset: (panel) => {
      const { schema, settings } = get();
      if (!schema || !settings) return;
      const d = clone(schema.defaults);
      if (panel) {
        const next = clone(settings);
        (next as Record<string, unknown>)[panel] = d[panel];
        set({ settings: next });
        get().commit(`Restablecer ${schema.panels.find((p) => p.id === panel)?.title ?? panel}`);
      } else {
        set({ settings: d });
        get().commit("Restablecer todo");
      }
    },

    copy: () => { const s = get().settings; if (s) set({ clipboard: clone(s) }); },
    paste: () => {
      const c = get().clipboard;
      const cur = get().settings;
      if (!c || !cur) return;
      // las correcciones del pincel son de cada foto: no se pegan (como en Lightroom por defecto)
      set({ settings: { ...clone(c), retouch: clone(cur.retouch ?? []) } });
      get().commit("Pegar ajustes");
    },

    autoBusy: false,
    auto: async (fix) => {
      const { path, settings } = get();
      if (!path || !settings || get().autoBusy) return;
      set({ autoBusy: true });
      let a: Awaited<ReturnType<typeof api.auto>>;
      try { a = await api.auto(path, fix ?? loadFix()); } finally { set({ autoBusy: false }); }
      if (get().path !== path) return;                                 // cambiaste de foto mientras calculaba
      const next = clone(get().settings ?? settings);
      Object.assign(next.basic, a.basic ?? {});
      for (const [z, v] of Object.entries(a.grading ?? {})) Object.assign(next.grading[z as keyof Settings["grading"]], v);
      Object.assign(next.hsl, a.hsl ?? {});
      Object.assign(points(next), a.curve?.points ?? {});
      Object.assign(next.detail, a.detail ?? {});                     // quitar ruido
      const g = next.geometry, d0 = get().history[0]?.settings.geometry;
      const untouched = !d0 || (["rotate", "crop_l", "crop_t", "crop_r", "crop_b"] as const).every((k) => g[k] === d0[k]);
      if (a.geometry && untouched) Object.assign(next.geometry, a.geometry);   // enderezar, sin pisar tu recorte
      set({ settings: next });
      get().commit(a.style ? "✦ Mi estilo" : "✦ Auto");
    },

    flush: async () => {
      clearTimeout(saveTimer);
      if (pendingLabel) get().commit(pendingLabel);
      clearTimeout(saveTimer);
      const { path, settings, history, index } = get();
      if (!path || !settings || !dirty) return;
      dirty = false;
      await api.saveRecipe(path, settings, history, index).catch(() => undefined);
      set({ saved: get().saved + 1 });
      // la etiqueta de la foto en la tira (Pendiente, Auto o Manual)
      const st = statusOf(settings, history, index);
      usePhotos.setState((s) => ({ photos: s.photos.map((p) => (p.path === path && p.status !== st ? { ...p, status: st } : p)) }));
    },
  };
});


/** Como en el motor (recipes.status): sin tocar, tal cual la dejó ✦ Auto, o movida por ti. */
export function statusOf(settings: Settings, history: { label: string; settings: Settings }[], index: number): Status {
  const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
  const hist = history.slice(0, index + 1);
  if (!hist.length || same(settings, hist[0].settings)) return "pendiente";
  const last = [...hist].reverse().find((h) => h.label.startsWith("✦"));
  return last && same(last.settings, settings) ? "auto" : "manual";
}

/** Lo que ✦ Auto arregla además del color (se recuerda lo último que elegiste en la ventana de ✦ Auto). */
export function loadFix(): Fix {
  try {
    const v = JSON.parse(localStorage.getItem("uku.fix") || "{}");
    return { noise: v.noise !== false, straighten: v.straighten !== false };
  } catch {
    return { noise: true, straighten: true };
  }
}
