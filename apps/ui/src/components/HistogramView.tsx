import { useEffect, useRef } from "react";
import type { Histogram } from "../api/client";

// Histograma RGB como el de Lightroom: los tres canales sumados (donde se cruzan se ve gris),
// en escala raíz cuadrada para que no lo aplaste un solo pico, y avisos de recorte en las esquinas.
export function HistogramView({ data }: { data: Histogram | null }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth * dpr, h = c.clientHeight * dpr;
    c.width = w; c.height = h;
    const ctx = c.getContext("2d")!;
    ctx.clearRect(0, 0, w, h);
    if (!data) return;
    const inner = (arr: number[]) => arr.slice(1, -1);       // los extremos los cuentan los avisos de recorte
    const peak = Math.sqrt(Math.max(...inner(data.r), ...inner(data.g), ...inner(data.b), 1));
    ctx.globalCompositeOperation = "lighter";
    const channels: [number[], string][] = [[data.r, "rgba(225,70,70,.75)"], [data.g, "rgba(70,200,90,.75)"], [data.b, "rgba(80,120,235,.75)"]];
    for (const [arr, color] of channels) {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.moveTo(0, h);
      arr.forEach((v, i) => ctx.lineTo((i / (arr.length - 1)) * w, h - Math.min(1, Math.sqrt(v) / peak) * h * 0.95));
      ctx.lineTo(w, h);
      ctx.fill();
    }
  }, [data]);
  const pct = (v: number) => (v * 100).toFixed(v < 0.01 ? 2 : 1) + " %";
  return (
    <div className="histogram">
      <canvas ref={ref} aria-label="Histograma" />
      {data && data.clip_low > 0.001 && <span className="clip low" title={`Sombras recortadas: ${pct(data.clip_low)}`} />}
      {data && data.clip_high > 0.001 && <span className="clip high" title={`Altas luces recortadas: ${pct(data.clip_high)}`} />}
    </div>
  );
}
