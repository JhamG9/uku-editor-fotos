"""Pincel corrector, como el de Photoshop y Eliminar manchas de Lightroom: corregir (healing) y clonar.

Trabaja sobre el RAW lineal, antes del revelado, así que la corrección se revela igual que el resto de la foto.
Cada trazo es un dict de la receta (settings["retouch"]):

    {"mode": "heal" | "clone" | "ai", "pts": [[u, v], …], "r": radio, "dx": …, "dy": …, "feather": 0-100,
     "opacity": 0-100, "id": "…"}

- pts: el trazo, en 0-1 de la foto sin girar ni recortar (la del sensor). Un clic es un trazo de un punto.
- r: el radio del pincel, en fracción del lado mayor de la foto.
- dx, dy: de dónde se copia, como desplazamiento en 0-1 (el origen está en pts + (dx, dy)).

Corregir copia el origen y le ajusta el brillo y el color para que empate con lo que rodea al trazo: la diferencia
de tono entre destino y origen se mide en el borde y se rellena hacia adentro con una membrana suave (pull-push),
como la mezcla de Poisson. Así se conserva la textura del origen y desaparece la costura. Clonar lo copia tal cual.
Quitar con IA ("ai") reconstruye lo que hay detrás con LaMa (uku/ai/lama.py), mirando un pedazo alrededor del
trazo; el relleno se guarda por trazo (id) para que la vista previa y la exportación usen el mismo.
Como todo está en 0-1, la vista previa y la exportación a resolución completa dan lo mismo.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

MODES = ("heal", "clone", "ai")
# Quitar con IA: lo pone el servicio (uku/services/ai.py) para no atar este módulo a PyTorch.
# AI(trazo, pedazo lineal, hueco) → el pedazo con el hueco relleno
AI: Callable[[dict, np.ndarray, np.ndarray], np.ndarray] | None = None
MAX_SPOTS = 400
MAX_POINTS = 600
LUMA = np.array([0.2627, 0.678, 0.0593], dtype=np.float32)
EPS = 1e-4


def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if v == v else default


def normalize(spots) -> list[dict]:
    """Los trazos de una receta, limpios y dentro de rango (descarta lo que no se entiende)."""
    out = []
    for sp in list(spots or [])[:MAX_SPOTS]:
        if not isinstance(sp, dict):
            continue
        try:
            pts = [[round(_num(x, -0.5, 1.5, 0.5), 6), round(_num(y, -0.5, 1.5, 0.5), 6)]
                   for x, y in list(sp.get("pts") or [])[:MAX_POINTS]]
        except (TypeError, ValueError):
            continue
        if not pts:
            continue
        extra = {"id": str(sp["id"])[:40]} if sp.get("id") else {}
        out.append({
            **extra,
            "mode": sp.get("mode") if sp.get("mode") in MODES else "heal",
            "pts": pts,
            "r": round(_num(sp.get("r"), 0.0005, 0.25, 0.01), 6),
            "dx": round(_num(sp.get("dx"), -1.5, 1.5, 0.0), 6),
            "dy": round(_num(sp.get("dy"), -1.5, 1.5, 0.0), 6),
            "feather": _num(sp.get("feather"), 0, 100, 50),
            "opacity": _num(sp.get("opacity"), 0, 100, 100),
        })
    return out


# ---------- geometría del trazo ----------

def _pixels(sp: dict, W: int, H: int):
    """El trazo en píxeles: puntos (n, 2) como x, y; el radio y el desplazamiento al origen."""
    M = max(W, H)
    pts = np.array(sp["pts"], dtype=np.float64) * [W, H]
    R = max(1.0, sp["r"] * M)
    return pts, R, (sp["dx"] * W, sp["dy"] * H)


def margin(R: float) -> float:
    """Cuánto borde alrededor del trazo se usa para empatar el tono."""
    return max(3.0, 0.35 * R)


def box(sp: dict, W: int, H: int, extra: float = 0.0) -> tuple[int, int, int, int]:
    """Los píxeles que el trazo puede cambiar (x0, y0, x1, y1), con extra de margen, recortados a la foto."""
    pts, R, _ = _pixels(sp, W, H)
    m = R + margin(R) + extra + 2
    x0, y0 = np.floor(pts.min(0) - m).astype(int)
    x1, y1 = np.ceil(pts.max(0) + m).astype(int)
    return max(0, x0), max(0, y0), min(W, x1), min(H, y1)


def box01(sp: dict) -> tuple[float, float, float, float]:
    """La caja que cambia el trazo, en 0-1 (para saber qué pedazo de la vista previa volver a mandar)."""
    pts = np.array(sp["pts"], dtype=np.float64)
    m = sp["r"] * 1.4 + 0.002
    (x0, y0), (x1, y1) = pts.min(0), pts.max(0)
    return x0 - m, y0 - m, x1 + m, y1 + m


def _distance(pts: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Distancia de cada píxel (centros xs × ys) al trazo (una línea quebrada)."""
    X, Y = np.meshgrid(xs, ys)
    if len(pts) == 1:
        return np.hypot(X - pts[0, 0], Y - pts[0, 1])
    d = np.full(X.shape, np.inf)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        vx, vy = bx - ax, by - ay
        ll = vx * vx + vy * vy
        t = np.clip(((X - ax) * vx + (Y - ay) * vy) / ll, 0, 1) if ll > 1e-12 else 0.0
        np.minimum(d, np.hypot(X - ax - t * vx, Y - ay - t * vy), out=d)
    return d


def _alpha(d: np.ndarray, R: float, feather: float, soft: float = 0.8) -> np.ndarray:
    """Cuánto cubre el pincel: 1 en el centro y un borde suave (desvanecer) hasta el radio."""
    r_in = R * (1 - soft * feather / 100)
    if R - r_in < 0.75:
        return np.clip(R + 0.5 - d, 0, 1).astype(np.float32)
    t = np.clip((R - d) / (R - r_in), 0, 1)
    return (t * t * (3 - 2 * t)).astype(np.float32)


# ---------- la membrana (pull-push) ----------

def _resize(a: np.ndarray, h: int, w: int) -> np.ndarray:
    """Agranda a (h, w) con interpolación bilineal (para subir un nivel de la pirámide)."""
    H, W = a.shape[:2]
    ys = np.clip((np.arange(h) + 0.5) * H / h - 0.5, 0, H - 1)
    xs = np.clip((np.arange(w) + 0.5) * W / w - 0.5, 0, W - 1)
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    y1, x1 = np.minimum(y0 + 1, H - 1), np.minimum(x0 + 1, W - 1)
    fy, fx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return top * (1 - fy) + bot * fy


def fill(values: np.ndarray, known: np.ndarray) -> np.ndarray:
    """Rellena lo que no se conoce (known False) interpolando suave lo que sí, con una pirámide (pull-push).
    values: (h, w, c)."""
    w = known.astype(np.float32)
    v = values.astype(np.float32) * w[..., None]
    levels = []
    while True:
        levels.append((v, w))
        h, ww = w.shape
        if h <= 2 and ww <= 2:
            break
        ph, pw = h % 2, ww % 2
        if ph or pw:
            v = np.pad(v, ((0, ph), (0, pw), (0, 0)), mode="edge")
            w = np.pad(w, ((0, ph), (0, pw)), mode="edge")
        h2, w2 = v.shape[0] // 2, v.shape[1] // 2
        v = v.reshape(h2, 2, w2, 2, -1).sum((1, 3))
        w = w.reshape(h2, 2, w2, 2).sum((1, 3))
        s = np.maximum(w, 1.0)
        v, w = v / s[..., None], w / s                 # el peso no pasa de 1: lo conocido manda
    v, w = levels[-1]
    val = v / np.maximum(w, 1e-6)[..., None]
    if not (w > 0).any():
        return np.zeros_like(values, dtype=np.float32)
    for v, w in reversed(levels[:-1]):
        up = _resize(val, *w.shape)
        val = v + (1 - w)[..., None] * up
    return val


def _blur(a: np.ndarray, sigma: float) -> np.ndarray:
    from uku.core.develop import gauss
    if sigma < 0.6:
        return a
    return np.stack([gauss(a[..., c], sigma) for c in range(a.shape[-1])], -1)


# ---------- aplicar ----------

def ai_box(sp: dict, W: int, H: int) -> tuple[int, int, int, int]:
    """El pedazo que mira la IA: el trazo y, alrededor, otro tanto (como mínimo 48 px) para que entienda la escena."""
    pts, R, _ = _pixels(sp, W, H)
    (x0, y0), (x1, y1) = pts.min(0) - R - 2, pts.max(0) + R + 2
    c = max(x1 - x0, y1 - y0, 48.0)
    return (max(0, int(x0 - c)), max(0, int(y0 - c)), min(W, int(math.ceil(x1 + c))), min(H, int(math.ceil(y1 + c))))


def _apply_ai(img: np.ndarray, sp: dict) -> None:
    if AI is None:
        return
    H, W = img.shape[:2]
    pts, R, _ = _pixels(sp, W, H)
    x0, y0, x1, y1 = ai_box(sp, W, H)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return
    dst = img[y0:y1, x0:x1].astype(np.float32)
    d = _distance(pts, np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    a = _alpha(d, R, sp["feather"], soft=0.3) * (sp["opacity"] / 100)
    out = AI(sp, dst, d < R + 1)
    img[y0:y1, x0:x1] = (dst + a[..., None] * (out - dst)).astype(img.dtype)


def apply_one(img: np.ndarray, sp: dict) -> None:
    """Aplica un trazo sobre img (alto, ancho, 3, lineal) en el lugar."""
    if sp["mode"] == "ai":
        _apply_ai(img, sp)
        return
    H, W = img.shape[:2]
    pts, R, (sx, sy) = _pixels(sp, W, H)
    sx, sy = int(round(sx)), int(round(sy))
    if sx == 0 and sy == 0:
        return
    x0, y0, x1, y1 = box(sp, W, H)
    # el origen tiene que caber en la foto: si no, se recorta la zona (lo de fuera queda sin tocar)
    x0, x1 = max(x0, -sx), min(x1, W - sx)
    y0, y1 = max(y0, -sy), min(y1, H - sy)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    dst = img[y0:y1, x0:x1].astype(np.float32)
    src = img[y0 + sy:y1 + sy, x0 + sx:x1 + sx].astype(np.float32)
    d = _distance(pts, np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    a = _alpha(d, R, sp["feather"]) * (sp["opacity"] / 100)
    if not a.any():
        return
    if sp["mode"] == "clone":
        out = src
    else:
        # la diferencia de tono (en log, para que sea un factor) medida en el borde y rellenada hacia adentro;
        # desenfocada un poco para que no copie el grano del borde
        sg = max(0.0, R / 6)
        diff = np.log2(np.maximum(_blur(dst, sg), 0) + EPS) - np.log2(np.maximum(_blur(src, sg), 0) + EPS)
        known = d >= R
        if not known.any():
            out = src
        else:
            out = np.maximum(src, 0) * np.exp2(np.clip(fill(diff, known), -8, 8))
    img[y0:y1, x0:x1] = (dst + a[..., None] * (out - dst)).astype(img.dtype)


def apply(img: np.ndarray, spots: list[dict], copy: bool = True) -> np.ndarray:
    """La foto con los trazos aplicados en orden (cada uno ve los anteriores, como en Lightroom)."""
    if not spots:
        return img
    out = img.copy() if copy else img
    for sp in spots:
        apply_one(out, sp)
    return out


# ---------- buscar el origen (corregir automático) ----------

def _downsample(a: np.ndarray, f: int) -> np.ndarray:
    if f <= 1:
        return a
    h, w = a.shape[0] // f * f, a.shape[1] // f * f
    a = a[:h, :w]
    return a.reshape(h // f, f, w // f, f, *a.shape[2:]).mean((1, 3))


def find_source(img: np.ndarray, sp: dict) -> tuple[float, float]:
    """De dónde copiar para corregir este trazo: una zona cercana cuya textura siga bien la del borde del trazo
    y que esté limpia. Devuelve (dx, dy) en 0-1. Se busca en la vista previa, sobre lo ya corregido."""
    H, W = img.shape[:2]
    pts, R, _ = _pixels(sp, W, H)
    lo, hi = pts.min(0), pts.max(0)
    extent = float(np.hypot(*(hi - lo)))
    ring = margin(R) + 0.6 * R
    reach = max(8 * R, 1.5 * extent + 4 * R)
    # trabajar a una escala donde el trazo mida unos 40 px
    f = max(1, int((2 * R + extent) / 40))
    pad = R + ring + reach
    X0, Y0 = int(max(0, lo[0] - pad)), int(max(0, lo[1] - pad))
    X1, Y1 = int(min(W, hi[0] + pad)), int(min(H, hi[1] + pad))
    win = img[Y0:Y1, X0:X1].astype(np.float32)
    L = _downsample(np.log2(np.maximum(win, 0) @ LUMA + EPS), f)
    h, w = L.shape
    P, Rs, rings = (pts - [X0, Y0]) / f, R / f, ring / f
    bx0, by0 = np.floor(P.min(0) - Rs - rings).astype(int)
    bx1, by1 = np.ceil(P.max(0) + Rs + rings).astype(int)
    bx0, by0, bx1, by1 = max(0, bx0), max(0, by0), min(w, bx1), min(h, by1)
    if bx1 - bx0 < 2 or by1 - by0 < 2:
        return _fallback(sp, W, H)
    d = _distance(P, np.arange(bx0, bx1) + 0.5, np.arange(by0, by1) + 0.5)
    inner = d < Rs
    edge = (d >= Rs) & (d < Rs + rings)
    if not edge.any() or not inner.any():
        return _fallback(sp, W, H)
    D = L[by0:by1, bx0:bx1]
    ring_v = D[edge]
    ring_std = float(ring_v.std())
    # el trazo mismo, para no copiar desde encima de él
    pd = _distance(P, np.arange(w) + 0.5, np.arange(h) + 0.5) < Rs + 1
    best, best_cost = None, np.inf
    n_ang = 24
    for dist in np.linspace(2.1 * Rs, reach / f, 9):
        for k in range(n_ang):
            ang = 2 * math.pi * (k + 0.5 * (int(dist) % 2)) / n_ang
            ox, oy = int(round(dist * math.cos(ang))), int(round(dist * math.sin(ang)))
            if bx0 + ox < 0 or by0 + oy < 0 or bx1 + ox > w or by1 + oy > h:
                continue
            S = L[by0 + oy:by1 + oy, bx0 + ox:bx1 + ox]
            if pd[by0 + oy:by1 + oy, bx0 + ox:bx1 + ox][inner].any():
                continue                                    # el origen pisaría el trazo
            diff = ring_v - S[edge]
            shift = float(diff.mean())
            c_ring = float(((diff - shift) ** 2).mean())            # la textura del borde sigue bien
            c_in = (float(S[inner].std()) - ring_std) ** 2          # dentro, tan liso o tan texturado como alrededor
            c_dist = 0.002 * dist / Rs                              # mejor cerca
            c_tone = 0.05 * shift * shift                           # mejor de un brillo parecido
            cost = c_ring + 0.7 * c_in + c_dist + c_tone
            if cost < best_cost:
                best, best_cost = (ox, oy), cost
    if best is None:
        return _fallback(sp, W, H)
    return best[0] * f / W, best[1] * f / H


def _fallback(sp: dict, W: int, H: int) -> tuple[float, float]:
    """Sin un buen candidato: al lado, hacia donde haya foto."""
    pts, R, _ = _pixels(sp, W, H)
    cx = float(pts[:, 0].mean())
    s = 2.5 * R
    return (s if cx + s < W else -s) / W, 0.0
