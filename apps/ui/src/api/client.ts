import type { Settings, Spot } from "../gl/params";

// Llamadas al motor. Cualquier fallo del motor llega como {"error": "..."}.

export type Health = { ok: boolean; version: string };
export type Status = "pendiente" | "auto" | "manual";   // como en Kanu: sin tocar, tal cual ✦ Auto, o movida por ti
export type Photo = { path: string; name: string; key: string; day: string | null; status: Status };   // day: AAAA-MM-DD de la toma
export type Opened = { photo: Photo & { preview: [number, number] }; folder: string; photos: Photo[] };
export type Histogram = { r: number[]; g: number[]; b: number[]; l: number[]; clip_low: number; clip_high: number; pixels: number };
export type Session = { last: string | null; name?: string; available?: boolean; volume?: string | null };
// Quitar con IA: PyTorch y el modelo LaMa, y cómo va la instalación
export type AiStatus = { ready: boolean; torch: boolean; model: boolean; size: number;
  download: { status: string; done: number; total: number; error: string | null };
  setup: { status: "idle" | "instalando" | "listo" | "error"; step: string; error: string | null } };
export type UploadPlan = {
  tanda: string; folder: string; count: number; bytes: number; already: number; new_bytes: number;
  free: number; margin: number; ok: boolean; card: string | null; videos: number; inside: boolean; first: string | null;
};
export type UploadState = Partial<UploadPlan> & {
  status: "inactivo" | "subiendo" | "listo" | "con errores" | "cancelado";
  done?: number; copied?: number; skipped?: number; bytes_done?: number; current?: string | null;
  errors?: { name: string; error: string }[]; first_dest?: string | null; seconds?: number; safe_to_format?: boolean;
};
export type Tanda = { name: string; count: number; bytes: number; first: string; folder: string; mtime: number; status: Record<Status, number> };
export type Card = { name: string; path: string; count: number; videos: number; bytes: number };
export type Space = { free: number; margin: number; folder: string; fotos: number; cache: number; exports: number };
export type SliderDef = { key: string; label: string; min: number; max: number; step: number; default: number };
export type Schema = {
  panels: { id: string; title: string; sliders: SliderDef[] }[];
  hsl_colors: { key: string; label: string; hue: number }[];
  grading_zones: { key: string; label: string }[];
  choices: Record<string, string[]>;
  defaults: Settings;
};
export type Step = { label: string; settings: Settings };
export type Recipe = { settings: Settings; history: Step[]; index: number; edited: boolean };
export type StylePair = { name: string; raw: string | null; final: string | null; learned: boolean; error: string | null; bw: boolean };
export type StyleStatus = {
  pairs: StylePair[]; config: { enabled: boolean }; learned: number; ready: number; pending: number; date: string | null;
  from_uku: number; last_edit: { name?: string; at?: string };
  folder: string; raws?: number; finals?: number; cancelled?: boolean;
  state: { running: boolean; kind: "" | "subir" | "aprender" | "tanda"; done: number; total: number; stage: string; error: string | null; result: number | null };
};
export type AutoResult = {
  basic: Partial<Settings["basic"]>; grading?: Partial<Settings["grading"]>; hsl?: Partial<Settings["hsl"]>;
  curve?: { points: Partial<Record<"rgb" | "r" | "g" | "b", [number, number][]>> };
  detail?: Partial<Settings["detail"]>; geometry?: Partial<Settings["geometry"]>;
  style?: { like: string[]; confidence: number };
};
export type Fix = { noise: boolean; straighten: boolean };
export type Exported = { out: string; width: number; height: number; seconds: number };

async function call<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok) throw new Error(data?.error ?? `HTTP ${r.status}`);
  return data as T;
}

const q = (path: string, extra: Record<string, string> = {}) => new URLSearchParams({ path, ...extra }).toString();

export type PhotoInfo = { name: string; size: [number, number]; camera: string; lens: string; date: string; exposure: string; gps: boolean };

export const api = {
  health: () => call<Health>("/api/health"),
  session: () => call<Session>("/api/session"),
  choose: () => call<{ path?: string; cancelled?: boolean }>("/api/choose", {}),
  open: (path: string) => call<Opened>("/api/open", { path }),
  histogram: (path: string) => call<Histogram>(`/api/histogram?${q(path)}`),
  export: (path: string, settings?: Settings) => call<Exported>("/api/export", { path, settings }),
  schema: () => call<Schema>("/api/schema"),
  recipe: (path: string) => call<Recipe>(`/api/recipe?${q(path)}`),
  saveRecipe: (path: string, settings: Settings, history: Step[], index: number) =>
    call<{ saved: string }>("/api/recipe", { path, settings, history, index }),
  folder: (path: string) => call<{ photos: Photo[] }>(`/api/folder?${q(path)}`),
  auto: (path: string, fix?: Fix) => call<AutoResult>("/api/auto", { path, fix }),
  style: () => call<StyleStatus>("/api/style"),
  series: (path: string) => call<{ photos: string[]; correction: boolean }>(`/api/series?${q(path)}`),
  straighten: (path: string) => call<{ rotate: number | null; conf: number }>("/api/straighten", { path }),
  seriesApply: (path: string) => call<{ applied: string[] }>("/api/series/apply", { path }),
  styleChoose: (kind: "files" | "folder") => call<StyleStatus>(`/api/style/choose?kind=${kind}`, {}),
  styleAdd: (paths: string[]) => call<StyleStatus>("/api/style/add", { paths }),
  styleLearn: () => call<StyleStatus>("/api/style/learn", {}),
  styleConfig: (enabled: boolean) => call<StyleStatus>("/api/style/config", { enabled }),
  styleDelete: (name: string | null) => call<StyleStatus>("/api/style/delete", name ? { name } : { all: true }),
  styleApply: (folder: string, overwrite = false, fix?: Fix) => call<StyleStatus>("/api/style/apply", { folder, overwrite, fix }),
  linear: async (p: Photo) => {
    const r = await fetch(`/api/linear?${q(p.path, { k: p.key, v: "3" })}`);   // v: cambia si cambia la vista previa
    if (!r.ok) throw new Error((await r.json().catch(() => null))?.error ?? `HTTP ${r.status}`);
    const full = (r.headers.get("X-Full") ?? "").split(",").map(Number);
    const w = Number(r.headers.get("X-Width")), h = Number(r.headers.get("X-Height"));
    return { data: await r.arrayBuffer(), w, h, fw: full[0] || w, fh: full[1] || h };
  },
  info: (path: string) => fetch(`/api/info?${q(path)}`).then((r) => r.json() as Promise<PhotoInfo>),
  // un pedazo de la foto a resolución completa (caja en 0-1 de la foto), para ver de cerca
  detail: async (path: string, box: [number, number, number, number], signal?: AbortSignal) => {
    const [l, t, r0, b] = box;
    const r = await fetch(`/api/detail?${q(path, { l: String(l), t: String(t), r: String(r0), b: String(b) })}`, { signal });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const x = (r.headers.get("X-Box") ?? "").split(",").map(Number);
    return { data: await r.arrayBuffer(), w: Number(r.headers.get("X-Width")), h: Number(r.headers.get("X-Height")),
      box: [x[0], x[1], x[2], x[3]] as [number, number, number, number] };
  },
  // pincel corrector: el pedazo de la vista previa que cambia de los trazos prev a next, ya corregido
  retouch: async (path: string, prev: Spot[], next: Spot[]) => {
    const r = await fetch("/api/retouch", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, prev, retouch: next }) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const at = (r.headers.get("X-At") ?? "0,0").split(",").map(Number);
    return { data: await r.arrayBuffer(), w: Number(r.headers.get("X-Width")), h: Number(r.headers.get("X-Height")), x: at[0], y: at[1] };
  },
  retouchAi: (path: string, spot: Spot, before: Spot[]) =>
    call<{ seconds: number }>("/api/retouch/ai", { path, spot, before }),
  aiStatus: () => fetch("/api/ai").then((r) => r.json() as Promise<AiStatus>),
  aiSetup: () => call<AiStatus>("/api/ai/setup", {}),
  retouchSource: (path: string, spot: Spot, before: Spot[]) =>
    call<{ dx: number; dy: number }>("/api/retouch/source", { path, spot, before }),
  render: async (path: string, settings: Settings) => {
    const r = await fetch("/api/render", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path, settings }) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.blob();
  },
  reveal: (path: string) => call<{ ok: boolean }>("/api/reveal", { path }),
  chooseUpload: (kind: "files" | "folder") => call<{ paths: string[]; cancelled: boolean }>(`/api/choose-upload?kind=${kind}`, {}),
  cards: () => call<{ cards: Card[] }>("/api/cards"),
  uploadPlan: (paths: string[], tanda?: string) => call<UploadPlan>("/api/upload/plan", { paths, tanda }),
  upload: (paths: string[], tanda: string) => call<UploadState>("/api/upload", { paths, tanda }),
  uploadStatus: () => call<UploadState>("/api/upload"),
  uploadCancel: () => call<UploadState>("/api/upload/cancel", {}),
  tandas: () => call<{ folder: string; tandas: Tanda[] }>("/api/tandas"),
  space: () => call<Space>("/api/space"),
  freeSpace: (keep: string[]) => call<Space & { freed: number }>("/api/space/free", { keep }),
  showFolder: () => call<{ ok: boolean }>("/api/show-folder", {}),
  thumbOf: (path: string) => `/api/thumb?${q(path)}`,
  previewUrl: (p: Photo, v = 0, edge = 0) => `/api/preview?${q(p.path, { k: p.key, v: String(v), ...(edge ? { edge: String(edge) } : {}) })}`,
  thumbUrl: (p: Photo) => `/api/thumb?${q(p.path, { k: p.key })}`,
};
