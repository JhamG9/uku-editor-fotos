import { useState, type ReactNode } from "react";
import { fmt } from "../store/develop";

type Props = {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  def: number;
  track?: string;                 // riel de color (temperatura, tinte, colores…)
  unit?: string;
  more?: ReactNode;               // controles extra que se despliegan con la flecha (Viñeta, Granulado…)
  onChange: (v: number) => void;
};

// Deslizador como los de Lightroom: nombre a la izquierda, valor a la derecha (se puede escribir), un tramo claro
// desde el valor por defecto hasta el actual, y doble clic para volver al valor por defecto.
export function Slider({ label, value, min, max, step, def, track, unit = "", more, onChange }: Props) {
  const [text, setText] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const changed = Math.abs(value - def) > step / 2;
  const show = (min < 0 ? fmt(value, step) : (step < 1 ? value.toFixed(step < 0.1 ? 2 : 1) : String(Math.round(value))).replace(".", ",")) + unit;
  const pct = (v: number) => ((v - min) / (max - min)) * 100;
  const a = Math.min(pct(def), pct(value)), b = Math.max(pct(def), pct(value));
  const bg = track ?? `linear-gradient(90deg, #47494f ${a}%, #d9d9dc ${a}%, #d9d9dc ${b}%, #47494f ${b}%)`;
  const commitText = () => {
    if (text !== null) {
      const v = parseFloat(text.replace(",", ".").replace("−", "-").replace("+", ""));
      if (Number.isFinite(v)) onChange(Math.min(max, Math.max(min, v)));
    }
    setText(null);
  };
  return (
    <div className={`slider ${changed ? "changed" : ""}`}>
      <div className="slider-top">
        <label onDoubleClick={() => onChange(def)} title="Doble clic: valor por defecto">{label}</label>
        <input
          className="num"
          value={text ?? show}
          onFocus={(e) => { setText(String(value)); requestAnimationFrame(() => e.target.select()); }}
          onChange={(e) => setText(e.target.value)}
          onBlur={commitText}
          onKeyDown={(e) => {
            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            if (e.key === "Escape") { setText(null); (e.target as HTMLInputElement).blur(); }
          }}
        />
        {more && (
          <button className={`caret ${open ? "open" : ""}`} onClick={() => setOpen(!open)} aria-label="Más controles" title="Más controles">◀</button>
        )}
      </div>
      <input
        type="range" min={min} max={max} step={step} value={value}
        style={{ ["--track" as string]: bg }}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        onDoubleClick={() => onChange(def)}
      />
      {more && open && <div className="more">{more}</div>}
    </div>
  );
}
