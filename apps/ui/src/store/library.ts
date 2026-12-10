// Subir fotos a Uku (como «Subir» en Kanu), las tandas y el espacio en disco.
import { create } from "zustand";
import { api, type Card, type Space, type Tanda, type UploadPlan, type UploadState } from "../api/client";
import { usePhotos } from "./photos";

type LibraryState = {
  tandas: Tanda[];
  folder: string;
  cards: Card[];
  space: Space | null;
  paths: string[];                 // lo elegido o soltado para subir
  plan: UploadPlan | null;         // abre el diálogo de subir
  tanda: string;
  upload: UploadState | null;
  notice: string | null;           // aviso breve (p. ej. «Liberados 1,2 GB»)
  picker: boolean;                 // la ventana «Subir fotos» (elegir en el Finder o arrastrar)
  openPicker: () => void;
  closePicker: () => void;
  refresh: () => Promise<void>;
  choose: (kind: "files" | "folder") => Promise<void>;
  prepare: (paths: string[]) => Promise<void>;
  setTanda: (t: string) => void;
  start: () => Promise<void>;
  cancel: () => Promise<void>;
  close: () => void;
  freeSpace: () => Promise<void>;
};

export const fmtSize = (b: number) =>
  b >= 1e12 ? `${(b / 1e12).toFixed(1)} TB` : b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(0, Math.round(b / 1e6))} MB`;

export const useLibrary = create<LibraryState>((set, get) => ({
  tandas: [],
  folder: "",
  cards: [],
  space: null,
  paths: [],
  plan: null,
  tanda: "",
  upload: null,
  notice: null,
  picker: false,
  openPicker: () => { set({ picker: true }); void get().refresh().catch(() => {}); },
  closePicker: () => set({ picker: false }),

  refresh: async () => {
    const [t, c, s] = await Promise.all([api.tandas(), api.cards(), api.space()]);
    set({ tandas: t.tandas, folder: t.folder, cards: c.cards, space: s });
  },

  choose: async (kind) => {
    try {
      const r = await api.chooseUpload(kind);
      if (r.paths.length) await get().prepare(r.paths);
    } catch (e) {
      usePhotos.setState({ error: (e as Error).message });
    }
  },

  // Fotos elegidas o soltadas: si ya están en Uku se abren; si no, se muestra el diálogo de subir.
  prepare: async (paths) => {
    try {
      const plan = await api.uploadPlan(paths);
      if (!plan.count) {
        usePhotos.setState({ error: "No hay fotos RAW en lo que elegiste." });
        return;
      }
      if (plan.inside && plan.first) {
        set({ picker: false });
        await usePhotos.getState().open(plan.first);
        return;
      }
      set({ paths, plan, tanda: plan.tanda, upload: null, picker: false });
    } catch (e) {
      usePhotos.setState({ error: (e as Error).message });
    }
  },

  setTanda: (tanda) => set({ tanda }),

  start: async () => {
    const { paths, tanda } = get();
    try {
      set({ upload: await api.upload(paths, tanda) });
    } catch (e) {
      set({ upload: { status: "con errores", errors: [{ name: "", error: (e as Error).message }] } });
      return;
    }
    // se sigue el avance hasta que termine
    for (;;) {
      await new Promise((r) => setTimeout(r, 400));
      const st = await api.uploadStatus();
      set({ upload: st });
      if (st.status !== "subiendo") break;
    }
    await get().refresh();
    const first = get().upload?.first_dest;
    if (first && !usePhotos.getState().photo) await usePhotos.getState().open(first);
  },

  cancel: async () => set({ upload: await api.uploadCancel() }),

  close: () => set({ plan: null, paths: [], upload: null }),

  freeSpace: async () => {
    const keep = usePhotos.getState().photo?.path;
    const r = await api.freeSpace(keep ? [keep] : []);
    set({ space: r, notice: `Liberados ${fmtSize(r.freed)} · ${fmtSize(r.free)} libres` });
    setTimeout(() => set({ notice: null }), 4000);
  },
}));
