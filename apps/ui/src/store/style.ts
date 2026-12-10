// Mi estilo (como en Kanu): tus RAW con sus JPG finales, lo aprendido y aplicarlo a una tanda.
import { create } from "zustand";
import { api, type Fix, type StyleStatus } from "../api/client";
import { useDevelop } from "./develop";
import { useLibrary } from "./library";
import { usePhotos } from "./photos";

type StyleState = {
  st: StyleStatus | null;
  notice: string | null;
  refresh: () => Promise<void>;
  choose: (kind: "files" | "folder") => Promise<void>;
  add: (paths: string[]) => Promise<void>;
  learn: () => Promise<void>;
  setEnabled: (on: boolean) => Promise<void>;
  remove: (name: string | null) => Promise<void>;
  applyTanda: (folder: string, name: string, overwrite?: boolean, fix?: Fix) => Promise<void>;
};

let timer: ReturnType<typeof setTimeout> | undefined;
let applied: { folder: string; name: string } | null = null;

const fail = (e: unknown) => usePhotos.setState({ error: (e as Error).message });

export const useStyle = create<StyleState>((set, get) => {
  // mientras trabaja, se pregunta cada poco cómo va; al terminar, se avisa
  const track = (st: StyleStatus) => {
    const was = get().st?.state.running;
    set({ st });
    clearTimeout(timer);
    if (st.state.running) {
      timer = setTimeout(() => void get().refresh(), 700);
    } else if (was) {
      const s = st.state;
      if (s.error) set({ notice: null }), usePhotos.setState({ error: s.error });
      else if (s.kind === "aprender") set({ notice: `✓ Aprendido de ${st.learned} ejemplo${st.learned === 1 ? "" : "s"}` });
      else if (s.kind === "subir") set({ notice: st.pending ? `✓ Subidos. ${st.pending} par${st.pending === 1 ? "" : "es"} para aprender` : "✓ Subidos" });
      else if (s.kind === "tanda" && applied) {
        const n = s.result ?? 0;
        set({ notice: `✦ ${n} foto${n === 1 ? "" : "s"} de «${applied.name}» con ${st.learned && st.config.enabled ? "tu estilo" : "✦ Auto"}` });
        const p = useDevelop.getState().path;           // si la foto abierta es de esa tanda, se recarga su receta
        if (p && p.startsWith(applied.folder + "/")) {
          void useDevelop.getState().load(p);
          void usePhotos.getState().relist();             // y las etiquetas de la tira
        }
        void useLibrary.getState().refresh();
        applied = null;
      }
    }
  };
  return {
    st: null,
    notice: null,
    refresh: async () => { try { track(await api.style()); } catch (e) { fail(e); } },
    choose: async (kind) => {
      set({ notice: null });
      try { track(await api.styleChoose(kind)); } catch (e) { fail(e); }
    },
    add: async (paths) => {
      set({ notice: null });
      try { track(await api.styleAdd(paths)); } catch (e) { fail(e); }
    },
    learn: async () => {
      set({ notice: null });
      try { track(await api.styleLearn()); } catch (e) { fail(e); }
    },
    setEnabled: async (on) => { try { track(await api.styleConfig(on)); } catch (e) { fail(e); } },
    remove: async (name) => {
      if (name === null && !window.confirm("¿Borrar todos tus ejemplos y lo aprendido? Tus fotos y recetas no se tocan.")) return;
      try { track(await api.styleDelete(name)); } catch (e) { fail(e); }
    },
    applyTanda: async (folder, name, overwrite = false, fix) => {
      set({ notice: null });
      applied = { folder, name };
      try { track(await api.styleApply(folder, overwrite, fix)); } catch (e) { applied = null; fail(e); }
    },
  };
});
