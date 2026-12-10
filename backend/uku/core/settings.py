"""Los ajustes de una foto: qué controles hay, sus rangos y sus valores por defecto. Un solo lugar.

La interfaz lee este esquema (GET /api/schema) para dibujar los paneles, así que un control nuevo se agrega aquí
y en las fórmulas (core/develop.py y su copia en apps/ui/src/gl), y nada más.

Una receta (.uku.json) guarda estos ajustes. Los valores que faltan toman el valor por defecto, así que las
recetas viejas siguen sirviendo cuando se agregan controles.
"""
import copy

from uku.core import retouch

# (clave, etiqueta, mínimo, máximo, paso, por defecto)
Slider = tuple[str, str, float, float, float, float]

PANELS: list[dict] = [
    {"id": "basic", "title": "Básicos", "sliders": [
        ("temp", "Temperatura", -100, 100, 1, 0),
        ("tint", "Tinte", -100, 100, 1, 0),
        ("exposure", "Exposición", -5, 5, 0.01, 0),
        ("contrast", "Contraste", -100, 100, 1, 0),
        ("highlights", "Altas luces", -100, 100, 1, 0),
        ("shadows", "Sombras", -100, 100, 1, 0),
        ("whites", "Blancos", -100, 100, 1, 0),
        ("blacks", "Negros", -100, 100, 1, 0),
        ("texture", "Textura", -100, 100, 1, 0),
        ("clarity", "Claridad", -100, 100, 1, 0),
        ("dehaze", "Neblina", -100, 100, 1, 0),
        ("vibrance", "Intensidad", -100, 100, 1, 0),
        ("saturation", "Saturación", -100, 100, 1, 0),
    ]},
    {"id": "curve", "title": "Curva de tonos", "sliders": [
        ("highlights", "Altas luces", -100, 100, 1, 0),
        ("lights", "Claros", -100, 100, 1, 0),
        ("darks", "Oscuros", -100, 100, 1, 0),
        ("shadows", "Sombras", -100, 100, 1, 0),
        ("split1", "División de sombras", 10, 40, 1, 25),
        ("split2", "División de medios", 40, 60, 1, 50),
        ("split3", "División de luces", 60, 90, 1, 75),
    ]},
    {"id": "hsl", "title": "Mezcla de colores", "sliders": []},
    {"id": "grading", "title": "Gradación de color", "sliders": [
        ("blending", "Mezcla", 0, 100, 1, 50),
        ("balance", "Equilibrio", -100, 100, 1, 0),
    ]},
    {"id": "detail", "title": "Detalle", "sliders": [
        ("sharpen", "Enfoque: cantidad", 0, 150, 1, 40),
        ("radius", "Radio", 0.5, 3, 0.1, 1),
        ("sharp_detail", "Detalle", 0, 100, 1, 25),
        ("masking", "Máscara", 0, 100, 1, 0),
        ("nr_luma", "Ruido: luminancia", 0, 100, 1, 0),
        ("nr_luma_detail", "Detalle de luminancia", 0, 100, 1, 50),
        ("nr_color", "Ruido: color", 0, 100, 1, 25),
        ("nr_color_detail", "Detalle de color", 0, 100, 1, 50),
    ]},
    {"id": "optics", "title": "Ópticas", "sliders": [
        ("distortion", "Distorsión", -100, 100, 1, 0),
        ("vignetting", "Viñeta del lente", -100, 100, 1, 0),
        ("vign_mid", "Punto medio", 0, 100, 1, 50),
        ("ca_red", "Aberración rojo / cian", -100, 100, 1, 0),
        ("ca_blue", "Aberración azul / amarillo", -100, 100, 1, 0),
    ]},
    {"id": "geometry", "title": "Geometría", "sliders": [
        ("rotate", "Enderezar (°)", -45, 45, 0.1, 0),
        ("vertical", "Vertical", -100, 100, 1, 0),
        ("horizontal", "Horizontal", -100, 100, 1, 0),
        ("scale", "Escala", 50, 150, 1, 100),
    ]},
    {"id": "effects", "title": "Efectos", "sliders": [
        ("vignette", "Viñeta: cantidad", -100, 100, 1, 0),
        ("vig_mid", "Punto medio", 0, 100, 1, 50),
        ("vig_round", "Redondez", -100, 100, 1, 0),
        ("vig_feather", "Desvanecer", 0, 100, 1, 50),
        ("grain", "Grano: cantidad", 0, 100, 1, 0),
        ("grain_size", "Tamaño", 0, 100, 1, 25),
        ("grain_rough", "Aspereza", 0, 100, 1, 50),
    ]},
    {"id": "calibration", "title": "Calibración", "sliders": [
        ("red_hue", "Rojo primario: tono", -100, 100, 1, 0),
        ("red_sat", "Rojo primario: saturación", -100, 100, 1, 0),
        ("green_hue", "Verde primario: tono", -100, 100, 1, 0),
        ("green_sat", "Verde primario: saturación", -100, 100, 1, 0),
        ("blue_hue", "Azul primario: tono", -100, 100, 1, 0),
        ("blue_sat", "Azul primario: saturación", -100, 100, 1, 0),
    ]},
]

# Mezcla de colores: 8 colores, cada uno con tono, saturación y luminancia (-100 a 100)
HSL_COLORS = [("red", "Rojo", 0), ("orange", "Naranja", 30), ("yellow", "Amarillo", 60), ("green", "Verde", 120),
              ("aqua", "Aguamarina", 180), ("blue", "Azul", 225), ("purple", "Morado", 270),
              ("magenta", "Magenta", 315)]

# Gradación de color: zonas con tono (0-360), saturación (0-100) y luminancia (-100 a 100)
GRADING_ZONES = [("shadows", "Sombras"), ("midtones", "Medios"), ("highlights", "Altas luces"), ("global", "Global")]

CURVE_CHANNELS = ("rgb", "r", "g", "b")


# Recorte, giros de 90° y volteos (Geometría; no son deslizadores). El recorte va en el cuadro ya girado y
# volteado, de 0 a 1: izquierda, arriba, derecha, abajo. turn: cuartos de vuelta a la derecha.
CROP = {"crop_l": 0.0, "crop_t": 0.0, "crop_r": 1.0, "crop_b": 1.0, "turn": 0, "flip_h": 0, "flip_v": 0}
MIN_CROP = 0.02

# Opciones que no son deslizadores: tratamiento (color o blanco y negro) y perfil (el aspecto base)
CHOICES = {"treatment": ("color", "bw"), "profile": ("uku", "lineal")}


def defaults() -> dict:
    s = {p["id"]: {k: d for k, _, _, _, _, d in p["sliders"]} for p in PANELS}
    s["basic"]["treatment"] = "color"
    s["basic"]["profile"] = "uku"
    s["geometry"].update(CROP)
    s["curve"]["points"] = {c: [[0.0, 0.0], [1.0, 1.0]] for c in CURVE_CHANNELS}
    s["hsl"] = {"hue": [0] * 8, "sat": [0] * 8, "lum": [0] * 8}
    for z, _ in GRADING_ZONES:
        s["grading"][z] = {"hue": 0, "sat": 0, "lum": 0}
    s["retouch"] = []           # pincel corrector: trazos de corregir y clonar (core/retouch.py)
    return s


def _clamp(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if v == v else default


def _points(pts) -> list[list[float]]:
    """Puntos de una curva, ordenados, dentro de 0-1, con los extremos en x=0 y x=1."""
    try:
        out = sorted([_clamp(x, 0, 1, 0), _clamp(y, 0, 1, 0)] for x, y in pts)
    except (TypeError, ValueError):
        return [[0.0, 0.0], [1.0, 1.0]]
    clean = []
    for x, y in out:
        if clean and x - clean[-1][0] < 1e-4:
            clean[-1] = [x, y]
        else:
            clean.append([x, y])
    if not clean or clean[0][0] > 0:
        clean.insert(0, [0.0, clean[0][1] if clean else 0.0])
    if clean[-1][0] < 1:
        clean.append([1.0, clean[-1][1]])
    return clean if len(clean) >= 2 else [[0.0, 0.0], [1.0, 1.0]]


def normalize(settings: dict | None) -> dict:
    """Ajustes completos y dentro de rango a partir de lo que venga (una receta vieja, la interfaz…)."""
    s = settings or {}
    out = defaults()
    for p in PANELS:
        src = s.get(p["id"]) or {}
        for k, _, lo, hi, _, d in p["sliders"]:
            if k in src:
                out[p["id"]][k] = _clamp(src[k], lo, hi, d)
    ge = s.get("geometry") or {}
    g = out["geometry"]
    for k in ("crop_l", "crop_t", "crop_r", "crop_b"):
        g[k] = _clamp(ge.get(k, CROP[k]), 0, 1, CROP[k])
    if g["crop_r"] - g["crop_l"] < MIN_CROP or g["crop_b"] - g["crop_t"] < MIN_CROP:
        g.update(crop_l=0.0, crop_t=0.0, crop_r=1.0, crop_b=1.0)
    g["turn"] = int(_clamp(ge.get("turn", 0), -100, 100, 0)) % 4
    for k in ("flip_h", "flip_v"):
        g[k] = 1 if ge.get(k) else 0
    for k, options in CHOICES.items():
        if (s.get("basic") or {}).get(k) in options:
            out["basic"][k] = s["basic"][k]
    pts = (s.get("curve") or {}).get("points") or {}
    for c in CURVE_CHANNELS:
        if c in pts:
            out["curve"]["points"][c] = _points(pts[c])
    hsl = s.get("hsl") or {}
    for k in ("hue", "sat", "lum"):
        vals = list(hsl.get(k) or [])[:8]
        out["hsl"][k] = [_clamp(v, -100, 100, 0) for v in vals] + [0] * (8 - len(vals))
    g = s.get("grading") or {}
    for z, _ in GRADING_ZONES:
        src = g.get(z) or {}
        out["grading"][z] = {"hue": _clamp(src.get("hue", 0), 0, 360, 0), "sat": _clamp(src.get("sat", 0), 0, 100, 0),
                             "lum": _clamp(src.get("lum", 0), -100, 100, 0)}
    out["retouch"] = retouch.normalize(s.get("retouch"))
    return out


def schema() -> dict:
    """Lo que la interfaz necesita para dibujar los paneles."""
    return {
        "panels": [{"id": p["id"], "title": p["title"],
                    "sliders": [{"key": k, "label": lab, "min": lo, "max": hi, "step": st, "default": d}
                                for k, lab, lo, hi, st, d in p["sliders"]]} for p in PANELS],
        "hsl_colors": [{"key": k, "label": lab, "hue": h} for k, lab, h in HSL_COLORS],
        "grading_zones": [{"key": k, "label": lab} for k, lab in GRADING_ZONES],
        "choices": {k: list(v) for k, v in CHOICES.items()},
        "defaults": defaults(),
    }


def clone(s: dict) -> dict:
    return copy.deepcopy(s)
