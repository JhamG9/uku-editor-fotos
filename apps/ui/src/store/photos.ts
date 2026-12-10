// La foto abierta, su carpeta (la tira de fotos) y la exportación.
import { create } from "zustand";
import { api, type Exported, type Histogram, type Photo } from "../api/client";
import { useDevelop } from "./develop";
import { useEdit } from "./edit";

type PhotosState = {
  photo: Photo | null;
  photos: Photo[];
  histogram: Histogram | null;
  loading: string | null;          // nombre de la foto que se está abriendo
  error: string | null;
  exporting: boolean;
  exported: Exported | null;
  dragging: boolean;               // un archivo encima de la ventana
  choose: () => Promise<void>;
  open: (path: string) => Promise<void>;
  relist: () => Promise<void>;
  exportPhoto: () => Promise<void>;
  dismiss: () => void;
  resume: () => Promise<void>;
  setDragging: (on: boolean) => void;
};

export const usePhotos = create<PhotosState>((set, get) => ({
  photo: null,
  photos: [],
  histogram: null,
  loading: null,
  error: null,
  exporting: false,
  exported: null,
  dragging: false,

  choose: async () => {
    try {
      const r = await api.choose();
      if (r.path) await get().open(r.path);
    } catch (e) {
      set({ error: (e as Error).message });
    }
  },

  relist: async () => {
    const p = get().photo?.path;
    if (!p) return;
    try { set({ photos: (await api.folder(p)).photos }); } catch { /* la tira queda como estaba */ }
  },
  open: async (path) => {
    set({ loading: path.split("/").pop() ?? path, error: null, exported: null });
    try {
      const r = await api.open(path);
      await useDevelop.getState().load(r.photo.path);   // la receta antes que la foto: así se ve ya revelada
      set({ photo: r.photo, photos: r.photos, histogram: null, loading: null });
      useEdit.getState().setModule("revelar");     // abrir una foto lleva a Revelar, como en Lightroom
    } catch (e) {
      set({ loading: null, error: (e as Error).message });
    }
  },

  exportPhoto: async () => {
    const p = get().photo;
    if (!p || get().exporting) return;
    set({ exporting: true, exported: null, error: null });
    try {
      await useDevelop.getState().flush();
      set({ exported: await api.export(p.path, useDevelop.getState().settings ?? undefined), exporting: false });
    } catch (e) {
      set({ exporting: false, error: (e as Error).message });
    }
  },

  dismiss: () => set({ error: null, exported: null }),

  // Al abrir Uku vuelve a la última foto, como Lightroom. Si estaba en un disco que no está conectado, lo dice.
  resume: async () => {
    try {
      const s = await api.session();
      if (!s.last || get().photo) return;
      if (s.available) return await get().open(s.last);
      set({
        error: s.volume
          ? `La última foto (${s.name}) está en el disco «${s.volume}», que no está conectado. Conéctalo y pulsa ⌘R, o abre otra.`
          : `La última foto (${s.name}) ya no está en ${s.last.split("/").slice(0, -1).join("/")}.`,
      });
    } catch {
      /* sin motor: lo indica la cabecera */
    }
  },
  setDragging: (dragging) => set({ dragging }),
}));
