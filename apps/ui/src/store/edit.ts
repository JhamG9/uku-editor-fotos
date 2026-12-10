// Estado de la vista de Revelar: módulo, antes/después, la herramienta del panel derecho, el zoom y los grupos
// apagados con el ojo (solo para mirar: no cambian la receta).
import { create } from "zustand";
import type { Rect } from "../gl/cropfit";
import type { SpotMode } from "../gl/params";

export type Module = "biblioteca" | "revelar";
export type View = "despues" | "antes" | "dividido";
export type Tool = "editar" | "geometria" | "corrector" | "historial";
// el pincel corrector: tamaño (diámetro en píxeles del RAW), desvanecer y opacidad, como en Lightroom
export type Brush = { mode: SpotMode; size: number; feather: number; opacity: number };
const BRUSH: Brush = { mode: "heal", size: 60, feather: 50, opacity: 100 };
function loadBrush(): Brush {
  try { return { ...BRUSH, ...JSON.parse(localStorage.getItem("uku.brush") || "{}") }; } catch { return BRUSH; }
}
// encajar: la foto entera; rellenar: llena el visor; un número: píxeles de pantalla por píxel de la foto (1 = 100 %)
export type Zoom = "encajar" | "rellenar" | number;
export const ZOOMS = [1 / 8, 1 / 4, 1 / 3, 1 / 2, 2 / 3, 1, 2, 3, 4, 8, 16];
// el nivel siguiente (dir 1) o anterior (-1) a partir del zoom que se ve ahora
export const stepZoom = (z: number, dir: 1 | -1) =>
  dir > 0 ? ZOOMS.find((x) => x > z * 1.01) ?? ZOOMS[ZOOMS.length - 1] : [...ZOOMS].reverse().find((x) => x < z * 0.99) ?? ZOOMS[0];
// paneles a la vista: todos, sin los de los lados (Tab) o solo la foto (⇧Tab)
export type Chrome = "todo" | "sin-lados" | "foto";
// proporción del recorte: ancho / alto (0 = libre, -1 = la de la foto)
export const ASPECTS: [string, number][] = [["Libre", 0], ["Original", -1], ["1:1", 1], ["4:5", 4 / 5], ["5:4", 5 / 4],
  ["3:2", 3 / 2], ["2:3", 2 / 3], ["16:9", 16 / 9], ["9:16", 9 / 16]];

export type Overlay = "tercios" | "cuadricula" | "aurea" | "diagonal" | "ninguna";
export const OVERLAYS: [Overlay, string][] = [["tercios", "Tercios"], ["cuadricula", "Cuadrícula"], ["aurea", "Áurea"],
  ["diagonal", "Diagonales"], ["ninguna", "Ninguna"]];

type EditState = {
  module: Module;
  view: View;
  tool: Tool;
  zoom: Zoom;
  shownZoom: number;          // el zoom que se ve de verdad (también en Encajar), para mostrar el %
  chrome: Chrome;
  info: boolean;              // la información sobre la foto (I)
  clip: boolean;              // marcar lo quemado y lo negro (J)
  strip: boolean;             // la tira de fotos (/)
  hidden: string[];
  aspect: number;
  cropView: Rect | null;
  overlay: Overlay;           // la guía dentro del recorte
  brush: Brush;
  setBrush: (b: Partial<Brush>) => void;
  spot: number | null;        // el trazo elegido del pincel corrector
  setSpot: (i: number | null) => void;
  cloneFrom: [number, number] | null;      // clonar: el origen elegido con ⌥ clic (0-1 de la foto)
  cloneOffset: [number, number] | null;    // y, después del primer trazo, el desplazamiento (alineado)
  setCloneFrom: (p: [number, number] | null) => void;
  setCloneOffset: (o: [number, number] | null) => void;
  setOverlay: (o: Overlay) => void;      // recortando: el recuadro que se encuadra en el visor (null: el recorte de ahora)
  setAspect: (a: number) => void;
  setModule: (m: Module) => void;
  setView: (v: View) => void;
  toggleBefore: () => void;
  toggleSplit: () => void;
  setTool: (t: Tool) => void;
  setZoom: (z: Zoom) => void;
  setChrome: (c: Chrome) => void;
  toggle: (k: "info" | "clip" | "strip") => void;
  toggleHidden: (group: string) => void;
};

export const useEdit = create<EditState>((set) => ({
  module: "revelar",
  view: "despues",
  tool: "editar",
  zoom: "encajar",
  shownZoom: 1,
  chrome: "todo",
  info: false,
  clip: false,
  strip: true,
  hidden: [],
  aspect: 0,
  cropView: null,
  overlay: "tercios",
  brush: loadBrush(),
  setBrush: (b) => set((s) => {
    const brush = { ...s.brush, ...b };
    localStorage.setItem("uku.brush", JSON.stringify(brush));
    return { brush };
  }),
  spot: null,
  setSpot: (spot) => set({ spot }),
  cloneFrom: null,
  cloneOffset: null,
  setCloneFrom: (cloneFrom) => set({ cloneFrom, cloneOffset: null }),
  setCloneOffset: (cloneOffset) => set({ cloneOffset }),
  setOverlay: (overlay) => set({ overlay }),
  setAspect: (aspect) => set({ aspect }),
  setModule: (module) => set({ module }),
  setView: (view) => set({ view }),
  toggleBefore: () => set((s) => ({ view: s.view === "antes" ? "despues" : "antes" })),
  toggleSplit: () => set((s) => ({ view: s.view === "dividido" ? "despues" : "dividido" })),
  setTool: (tool) => set({ tool, spot: null }),
  setZoom: (zoom) => set({ zoom }),
  setChrome: (chrome) => set({ chrome }),
  toggle: (k) => set((s) => ({ [k]: !s[k] })),
  toggleHidden: (g) => set((s) => ({ hidden: s.hidden.includes(g) ? s.hidden.filter((x) => x !== g) : [...s.hidden, g] })),
}));
