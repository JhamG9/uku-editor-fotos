"""Las fórmulas del revelado: de RGB lineal Rec.2020 a la imagen final en sRGB.

Este archivo es la referencia. El shader WebGL2 de la interfaz (apps/ui/src/gl/develop.frag.ts) es una copia
línea por línea de `_pixels`, y `params()` tiene su gemela en apps/ui/src/gl/params.ts. Si cambias una fórmula
aquí, cámbiala allá: la prueba de paridad (window.ukuParity en la app, ver README) compara las dos.

Orden, como en Lightroom:
  geometría y ópticas (de dónde sale cada píxel) → ruido de color → viñeta del lente → balance de blancos y
  exposición → calibración → detalle (ruido, enfoque, textura, claridad) → neblina → tono (blancos, negros,
  sombras, altas luces, contraste, perfil, curvas) → intensidad y saturación → a sRGB → mezcla de colores →
  blanco y negro → gradación de color → curvas por canal → viñeta y grano.

Los efectos locales (textura, claridad, enfoque, ruido, neblina) usan «guías»: la luminancia logarítmica de
la foto desenfocada a tres radios y el color desenfocado. Se calculan una vez por foto (`guides`) y se escalan
con la resolución, así que la vista previa y la exportación se ven igual.
"""
import math

import numpy as np

from uku.core import settings as S

LUMA = np.array([0.2627, 0.6780, 0.0593], dtype=np.float32)      # luminancia de Rec.2020 lineal
LUMA709 = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)   # luminancia de sRGB lineal (Rec.709)

# Rec.2020 lineal → sRGB lineal (las dos con blanco D65)
REC2020_TO_SRGB = np.array([
    [1.660491, -0.587641, -0.072850],
    [-0.124550, 1.132900, -0.008349],
    [-0.018151, -0.100579, 1.118730],
], dtype=np.float32)

REF_EDGE = 2560                 # los radios de abajo son para una foto de este lado mayor
SIGMAS = (1.0, 5.0, 30.0)       # guías: fino (enfoque y ruido), medio (textura) y grueso (claridad y neblina)
SIGMA_CHROMA = 3.0              # color desenfocado (ruido de color)
HSL_CENTERS = (0.0, 30.0, 60.0, 120.0, 180.0, 225.0, 270.0, 315.0)
LUT_SIZE = 256
BAND = 512                      # filas por tanda al revelar (para no gastar memoria con 33 MP)

DEFAULTS = S.defaults()


# ---------- utilidades (las mismas que en el shader) ----------

def enc(x):
    """Curva de sRGB (de lineal a lo que se guarda en el JPEG). Vale para x > 1."""
    return np.where(x <= 0.0031308, x * 12.92,
                    1.055 * np.power(np.maximum(x, 0.0031308), 1 / 2.4) - 0.055).astype(np.float32)


def dec(p):
    """La inversa de enc."""
    return np.where(p <= 0.04045, p / 12.92,
                    np.power((np.maximum(p, 0.04045) + 0.055) / 1.055, 2.4)).astype(np.float32)


def srgb_encode(lin: np.ndarray) -> np.ndarray:
    return enc(np.clip(lin, 0.0, 1.0))


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a + (b - a) * t


def hsv2rgb(h, s, v):
    """h en grados. La fórmula «suave» de GLSL, que da exactamente HSV."""
    k = np.stack([np.mod(h / 60.0 + o, 6.0) for o in (0.0, 4.0, 2.0)], -1)
    rgb = np.clip(np.abs(k - 3.0) - 1.0, 0.0, 1.0)
    return v[..., None] * mix(1.0, rgb, s[..., None])


def rgb2hsv(c):
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    d = mx - mn
    dd = np.maximum(d, 1e-6)
    h = np.where(mx == r, np.mod((g - b) / dd, 6.0), np.where(mx == g, (b - r) / dd + 2.0, (r - g) / dd + 4.0)) * 60.0
    h = np.where(d < 1e-6, 0.0, h)
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    return h.astype(np.float32), s.astype(np.float32), mx


def hash01(x, y):
    """Ruido determinista a partir de coordenadas enteras (el mismo entero en el shader)."""
    with np.errstate(over="ignore"):
        h = (x.astype(np.uint32) * np.uint32(0x27D4EB2D)) ^ (y.astype(np.uint32) * np.uint32(0x165667B1))
        h ^= h >> np.uint32(15)
        h *= np.uint32(0x2C1B3C6D)
        h ^= h >> np.uint32(12)
        h *= np.uint32(0x297A2D39)
        h ^= h >> np.uint32(15)
    return (h >> np.uint32(8)).astype(np.float32) / np.float32(16777215.0)


# ---------- curvas ----------

def curve_lut(points, n: int = LUT_SIZE) -> np.ndarray:
    """Curva por puntos → tabla de n valores (spline cúbica monótona de Fritsch-Carlson). Igual en params.ts."""
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    k = len(xs)
    d = [(ys[i + 1] - ys[i]) / max(xs[i + 1] - xs[i], 1e-9) for i in range(k - 1)]
    m = [0.0] * k
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, k - 1):
        m[i] = (d[i - 1] + d[i]) / 2 if d[i - 1] * d[i] > 0 else 0.0
    for i in range(k - 1):
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
        else:
            a, b = m[i] / d[i], m[i + 1] / d[i]
            if a * a + b * b > 9:
                t = 3 / math.sqrt(a * a + b * b)
                m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    out = []
    seg = 0
    for j in range(n):
        x = j / (n - 1)
        while seg < k - 2 and x > xs[seg + 1]:
            seg += 1
        h = max(xs[seg + 1] - xs[seg], 1e-9)
        t = min(1.0, max(0.0, (x - xs[seg]) / h))
        t2, t3 = t * t, t * t * t
        y = ((2 * t3 - 3 * t2 + 1) * ys[seg] + (t3 - 2 * t2 + t) * h * m[seg]
             + (-2 * t3 + 3 * t2) * ys[seg + 1] + (t3 - t2) * h * m[seg + 1])
        out.append(min(1.0, max(0.0, y)))
    return np.array(out, dtype=np.float32)


def lut_apply(lut: np.ndarray, x):
    """Lee la tabla con interpolación lineal; fuera de 0-1 sigue la recta (para no recortar)."""
    xc = np.clip(x, 0.0, 1.0)
    f = xc * (len(lut) - 1)
    i = np.minimum(np.floor(f), len(lut) - 2).astype(np.int32)
    t = f - i
    return lut[i] * (1 - t) + lut[i + 1] * t + (x - xc)


def bump(p, a, b):
    t = (p - a) / (b - a)
    return np.where((t > 0) & (t < 1), np.sin(np.pi * np.clip(t, 0, 1)) ** 2, 0.0)


# ---------- parámetros derivados de los ajustes (gemelo de params.ts) ----------

def is_identity_curve(pts) -> bool:
    return len(pts) == 2 and pts[0] == [0.0, 0.0] and pts[1] == [1.0, 1.0]


def calibration_matrix(c: dict) -> np.ndarray:
    """Primarios: el tono mueve cada primario hacia su vecino y la saturación lo aleja del gris.
    Las filas suman 1, así que el blanco sigue blanco."""
    cols = []
    for i, name in enumerate(("red", "green", "blue")):
        h, s = c[f"{name}_hue"] / 100, c[f"{name}_sat"] / 100
        v = np.zeros(3)
        v[i] = 1.0
        v[(i + 1) % 3] += 0.25 * max(h, 0.0)
        v[(i + 2) % 3] += 0.25 * max(-h, 0.0)
        g = float(v @ LUMA)
        v = g + (v - g) * (1 + 0.5 * s)
        cols.append(v)
    m = np.stack(cols, axis=1)
    return (m / m.sum(axis=1, keepdims=True)).astype(np.float32)


def params(s: dict) -> dict:
    """Lo que el revelado necesita, calculado una vez por ajuste (en la interfaz: los uniforms del shader)."""
    s = S.normalize(s)
    b, cu, de, op, ge, ef, gr = (s["basic"], s["curve"], s["detail"], s["optics"], s["geometry"], s["effects"],
                                 s["grading"])
    T, N = b["temp"] / 100, b["tint"] / 100
    # pasos (stops) de rojo/azul y de verde: fino cerca del centro y, en los extremos, tanto como Lightroom
    # (±2 pasos entre rojo y azul, ±1 de verde), para poder corregir un balance de cámara muy desviado
    st, sn = 0.5 * T + 0.5 * T ** 3, 0.5 * N + 0.5 * N ** 3
    wb = np.array([2 ** st, 2 ** -sn, 2 ** -st])
    wb = wb / float(wb @ LUMA)
    ev = 2 ** b["exposure"]
    pts = cu["points"]
    zones = []
    for z, _ in S.GRADING_ZONES:
        zz = gr[z]
        c = hsv2rgb(np.array([zz["hue"]], np.float32), np.array([1.0], np.float32), np.array([1.0], np.float32))[0]
        tint = (c - float(c @ LUMA709)) * zz["sat"] / 100 * 0.25
        zones.append((tint.astype(np.float32), zz["lum"] / 100 * 0.2))
    return {
        "gain": (wb * ev).astype(np.float32), "ev": ev,
        "cal": calibration_matrix(s["calibration"]),
        "lens_v": op["vignetting"] / 100, "lens_m": op["vign_mid"] / 100,
        "geo": {"scale": ge["scale"] / 100, "rot": math.radians(ge["rotate"]), "vert": ge["vertical"] / 100,
                "horiz": ge["horizontal"] / 100, "dist": op["distortion"] / 100,
                "ca_r": op["ca_red"] / 100, "ca_b": op["ca_blue"] / 100,
                "turn": int(ge["turn"]), "flip_h": bool(ge["flip_h"]), "flip_v": bool(ge["flip_v"]),
                "crop": (ge["crop_l"], ge["crop_t"], ge["crop_r"], ge["crop_b"])},
        "nr_c": de["nr_color"] / 100, "nr_cd": de["nr_color_detail"] / 100,
        "nr_l": de["nr_luma"] / 100, "nr_ld": de["nr_luma_detail"] / 100,
        "sharp": de["sharpen"] / 100, "sharp_mix": min(1.0, max(0.0, (de["radius"] - 0.5) / 2.5)) * 0.5,
        "sharp_lim": 0.05 + 0.5 * de["sharp_detail"] / 100, "mask": de["masking"] / 100,
        "texture": b["texture"] / 100, "clarity": b["clarity"] / 100, "haze": 0.35 * b["dehaze"] / 100,
        "bp": -0.05 * b["blacks"] / 100, "wp": 1 - 0.25 * b["whites"] / 100,
        "shadows": b["shadows"] / 100, "highlights": b["highlights"] / 100, "contrast": b["contrast"] / 100,
        "profile": 1.0 if b["profile"] == "uku" else 0.0,
        "zones": [cu["shadows"] / 100, cu["darks"] / 100, cu["lights"] / 100, cu["highlights"] / 100],
        "splits": [cu["split1"] / 100, cu["split2"] / 100, cu["split3"] / 100],
        "lut": np.stack([curve_lut(pts[c]) for c in S.CURVE_CHANNELS]),
        "curve_rgb": not is_identity_curve(pts["rgb"]),
        "curve_ch": any(not is_identity_curve(pts[c]) for c in ("r", "g", "b")),
        "sat": b["saturation"] / 100, "vib": b["vibrance"] / 100,
        "hsl": np.array([s["hsl"]["hue"], s["hsl"]["sat"], s["hsl"]["lum"]], dtype=np.float32) / 100,
        "hsl_on": any(v != 0 for k in ("hue", "sat", "lum") for v in s["hsl"][k]),
        "bw": b["treatment"] == "bw",
        "grade_on": any(gr[z]["sat"] != 0 or gr[z]["lum"] != 0 for z, _ in S.GRADING_ZONES),
        "zones_grade": zones,
        "grade_split": 0.5 - 0.3 * gr["balance"] / 100, "grade_width": 0.15 + 0.6 * gr["blending"] / 100,
        "vig": ef["vignette"] / 100, "vig_mid": ef["vig_mid"] / 100, "vig_round": ef["vig_round"] / 100,
        "vig_feather": ef["vig_feather"] / 100,
        "grain": ef["grain"] / 100, "grain_size": ef["grain_size"] / 100, "grain_rough": ef["grain_rough"] / 100,
    }


# ---------- guías ----------

def _box(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    if r < 1:
        return a
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float32)
    n = 2 * r + 1
    hi = np.take(c, np.arange(n, c.shape[axis]), axis=axis)
    lo = np.take(c, np.arange(0, c.shape[axis] - n), axis=axis)
    return (hi - lo) / n


def gauss(a: np.ndarray, sigma: float) -> np.ndarray:
    """Desenfoque gaussiano aproximado con tres cajas (rápido a cualquier radio)."""
    r = int(round((math.sqrt(4 * sigma * sigma + 1) - 1) / 2))
    if r < 1:
        return a.astype(np.float32)
    m = float(a.mean())
    out = a.astype(np.float32) - m          # centrado: la suma acumulada pierde menos precisión
    for axis in (0, 1):
        for _ in range(3):
            out = _box(out, r, axis)
    return out + m


def guides(lin: np.ndarray, edge: int | None = None) -> np.ndarray:
    """(alto, ancho, 5): luminancia log2 desenfocada a 3 radios y el color (r y b sobre la suma) desenfocado.
    edge: el lado mayor de la foto entera, si lin es solo un pedazo (los radios son relativos a la foto)."""
    sc = (edge or max(lin.shape[:2])) / REF_EDGE
    lg = np.log2(lin @ LUMA + 1e-4).astype(np.float32)
    total = lin.sum(-1) + 1e-4
    out = [gauss(lg, sg * sc) for sg in SIGMAS]
    out += [gauss(lin[..., 0] / total, SIGMA_CHROMA * sc), gauss(lin[..., 2] / total, SIGMA_CHROMA * sc)]
    return np.stack(out, -1).astype(np.float32)


# ---------- geometría ----------

def geometry_identity(P: dict) -> bool:
    g = P["geo"]
    return (g["scale"] == 1 and not any(g[k] for k in ("rot", "vert", "horiz", "dist", "ca_r", "ca_b"))
            and frame_identity(P))


def frame_identity(P: dict) -> bool:
    g = P["geo"]
    return g["turn"] == 0 and not g["flip_h"] and not g["flip_v"] and g["crop"] == (0.0, 0.0, 1.0, 1.0)


def _round(x: float) -> int:
    return int(math.floor(x + 0.5))     # como Math.round en la interfaz (el round de Python redondea al par)


def frame(W: int, H: int, P: dict) -> tuple[int, int, int, int]:
    """(ancho, alto) del cuadro girado y (ancho, alto) de la salida, ya recortada."""
    g = P["geo"]
    Wo, Ho = (H, W) if g["turn"] % 2 else (W, H)
    l, t, r, b = g["crop"]
    return Wo, Ho, max(1, _round(Wo * (r - l))), max(1, _round(Ho * (b - t)))


def orient(u, v, P: dict):
    """Del cuadro girado y volteado (0-1) a la foto original. Primero se deshace el volteo, luego el giro."""
    g = P["geo"]
    if g["flip_h"]:
        u = 1 - u
    if g["flip_v"]:
        v = 1 - v
    t = g["turn"]
    if t == 1:            # a la derecha: la columna de la izquierda era la fila de abajo
        return v, 1 - u
    if t == 2:
        return 1 - u, 1 - v
    if t == 3:
        return 1 - v, u
    return u, v


def source_coords(u, v, W: int, H: int, P: dict):
    """De la coordenada de salida (0-1) a la de la foto original, para el verde, el rojo y el azul
    (la aberración cromática los separa). También el radio para la viñeta del lente (0 centro, 1 esquina)."""
    g = P["geo"]
    M = max(W, H)
    x = (u - 0.5) * (W / M) / g["scale"]
    y = (v - 0.5) * (H / M) / g["scale"]
    c, s = math.cos(g["rot"]), math.sin(g["rot"])
    x, y = c * x + s * y, -s * x + c * y
    x, y = x * (1 + 0.6 * g["vert"] * y), y * (1 + 0.6 * g["horiz"] * x)
    r2 = 4 * (x * x + y * y)
    f = 1 + 0.12 * g["dist"] * r2
    x, y = x * f, y * f
    corner = (W * W + H * H) / (M * M)
    lens_t = np.sqrt(4 * (x * x + y * y) / corner)

    def uv(k):
        return x * k * M / W + 0.5, y * k * M / H + 0.5
    return uv(1.0), uv(1 + 0.0015 * g["ca_r"]), uv(1 + 0.0015 * g["ca_b"]), lens_t


def sample(img: np.ndarray, u, v) -> np.ndarray:
    """Bilineal con los bordes extendidos: lo mismo que una textura LINEAR + CLAMP_TO_EDGE en WebGL."""
    H, W = img.shape[:2]
    x = u * W - 0.5
    y = v * H - 0.5
    x0 = np.floor(x)
    y0 = np.floor(y)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]
    x0i = np.clip(x0, 0, W - 1).astype(np.int32)
    x1i = np.clip(x0 + 1, 0, W - 1).astype(np.int32)
    y0i = np.clip(y0, 0, H - 1).astype(np.int32)
    y1i = np.clip(y0 + 1, 0, H - 1).astype(np.int32)
    top = img[y0i, x0i] * (1 - fx) + img[y0i, x1i] * fx
    bot = img[y1i, x0i] * (1 - fx) + img[y1i, x1i] * fx
    return (top * (1 - fy) + bot * fy).astype(np.float32)


# ---------- el revelado de cada píxel (el shader es una copia de esto) ----------

def _pixels(rgb, G, u, v, lens_t, W: int, H: int, P: dict):
    """rgb (n,3) lineal Rec.2020 tal como sale del RAW; G (n,5) las guías; u, v la coordenada de salida (0-1).
    Devuelve (n,3) sRGB codificado, 0-1."""
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    bs, bm, bl, cr, cb = (G[:, i] for i in range(5))
    lg0 = np.log2(rgb @ LUMA + 1e-4)

    # ruido de color: acerca el color de cada píxel al de su entorno, menos en los bordes de color
    if P["nr_c"] > 0:
        tot = r + g + b
        s = tot + 1e-4
        r0, b0 = r / s, b / s
        diff = np.abs(r0 - cr) + np.abs(b0 - cb)
        w = P["nr_c"] * (1 - smoothstep(0.0, 0.02 + 0.3 * (1 - P["nr_cd"]), diff))
        r = mix(r0, cr, w) * s
        b = mix(b0, cb, w) * s
        g = tot - r - b

    # viñeta del lente, balance de blancos y exposición
    lens = np.exp2(1.2 * P["lens_v"] * np.power(np.minimum(lens_t, 1.0), 1 + 4 * P["lens_m"]))
    rgb = np.stack([r, g, b], -1) * (P["gain"] * lens[:, None])

    # calibración (primarios)
    rgb = rgb @ P["cal"].T

    # detalle: todo en luminancia logarítmica, como un cambio de brillo por píxel
    delta = np.zeros_like(lg0)
    dS = lg0 - bs
    if P["nr_l"] > 0:
        e1 = 0.03 + 0.5 * (1 - P["nr_ld"])
        w = P["nr_l"] * (1 - smoothstep(0.0, e1, np.abs(dS)))
        delta += w * (mix(bs, bm, 0.35 * P["nr_l"]) - lg0)
    if P["sharp"] > 0:
        d = np.clip(lg0 - mix(bs, bm, P["sharp_mix"]), -P["sharp_lim"], P["sharp_lim"])
        mk = smoothstep(0.15 * P["mask"], 0.15 * P["mask"] + 0.05, np.abs(bs - bm)) if P["mask"] > 0 else 1.0
        delta += 1.2 * P["sharp"] * d * mk
    delta += 0.8 * P["texture"] * (bs - bm)
    delta += 0.5 * P["clarity"] * np.clip(bm - bl, -2.0, 2.0)
    rgb = rgb * np.exp2(delta)[:, None]

    # neblina: resta (o suma) la luz difusa del entorno
    if P["haze"] != 0:
        air = np.exp2(bl) * P["ev"] * lens
        rgb = np.maximum((rgb - P["haze"] * air[:, None]) / (1 - 0.5 * P["haze"]), 0.0)

    # tono, sobre la luminancia en escala perceptual (así no cambia el color)
    L = rgb @ LUMA
    p = enc(np.maximum(L, 0.0))
    p = np.maximum((p - P["bp"]) / (P["wp"] - P["bp"]), 0.0)
    x = np.minimum(p / 0.65, 1.0)
    p = p + 0.3 * P["shadows"] * p * (1 - x) ** 2
    p = p + 0.5 * P["highlights"] * smoothstep(0.35, 1.0, p) * (p - 0.35)
    # bajar altas luces también recoge lo que pasa de blanco (el RAW guarda más que 1): una rodilla suave, que
    # se calcula sobre el brillo de la zona (la guía media) y no del píxel, para que el detalle de las nubes quede
    if P["highlights"] < 0:
        pb = enc(np.maximum(L * np.exp2(np.clip(bm - lg0, -4.0, 4.0)), 0.0))
        pb = np.maximum((pb - P["bp"]) / (P["wp"] - P["bp"]), 0.0)
        pb = pb + 0.5 * P["highlights"] * smoothstep(0.35, 1.0, pb) * (pb - 0.35)
        q = np.maximum(pb - 0.8, 0.0)
        p = p + q / (1 - 4 * P["highlights"] * q) - q
    pc = np.clip(p, 0.0, 1.0)
    p = p + 0.9 * P["contrast"] * (pc * pc * (3 - 2 * pc) - pc)
    if P["profile"]:
        pc = np.clip(p, 0.0, 1.0)
        p = p + 0.15 * (pc * pc * (3 - 2 * pc) - pc)
    s1, s2, s3 = P["splits"]
    zs, zd, zl, zh = P["zones"]
    if zs or zd or zl or zh:
        p = p + 0.12 * (zs * bump(p, 0.0, s2) + zd * bump(p, s1, s3) + zl * bump(p, s2, 1.0)
                        + zh * bump(p, s3, 2.0 - s3))
    if P["curve_rgb"]:
        p = lut_apply(P["lut"][0], p)
    if P["profile"]:
        p = np.where(p > 0.9, 0.9 + 0.1313 * np.tanh((p - 0.9) * 10), p)   # hombro suave; 1 sigue siendo 1
    Ln = dec(np.maximum(p, 0.0))
    ratio = Ln / np.maximum(L, 1e-6)
    rgb = np.where((L > 1e-6)[:, None], rgb * ratio[:, None], Ln[:, None])

    # intensidad y saturación
    mx = rgb.max(-1)
    mn = rgb.min(-1)
    chroma = (mx - mn) / (mx + 1e-6)
    f = np.maximum((1 + P["sat"]) * (1 + P["vib"] * (1 - chroma)), 0.0)
    rgb = Ln[:, None] + (rgb - Ln[:, None]) * f[:, None]

    # a sRGB, comprimiendo hacia el gris lo que no cabe
    rgb = np.maximum(rgb @ REC2020_TO_SRGB.T, 0.0)
    Y = rgb @ LUMA709
    mx = rgb.max(-1)
    k = np.where(Y < 1, (1 - Y) / np.maximum(mx - Y, 1e-6), 0.0)
    over = (mx > 1)[:, None]
    rgb = np.where(over, Y[:, None] + (rgb - Y[:, None]) * k[:, None], rgb)
    e = enc(np.clip(rgb, 0.0, 1.0))

    # mezcla de colores: tono, saturación y luminancia de 8 colores (interpola entre los dos más cercanos)
    if P["hsl_on"]:
        h, sv, val = rgb2hsv(e)
        cen = np.array(HSL_CENTERS + (360.0,), dtype=np.float32)
        i = np.clip(np.searchsorted(cen, h, side="right") - 1, 0, 7)
        t = (h - cen[i]) / (cen[i + 1] - cen[i])
        j = (i + 1) % 8
        A = P["hsl"]
        dh = mix(A[0][i], A[0][j], t) * 30.0
        ds = mix(A[1][i], A[1][j], t)
        dl = mix(A[2][i], A[2][j], t)
        e = hsv2rgb(np.mod(h + dh, 360.0), np.clip(sv * (1 + ds), 0.0, 1.0), val)
        e = np.clip(e * (1 + 0.5 * dl * sv)[:, None], 0.0, 1.0)

    if P["bw"]:
        e = np.repeat((e @ LUMA709)[:, None], 3, axis=1)

    # gradación de color: sombras, medios y altas luces según la luminancia, más un tono global
    if P["grade_on"]:
        y = e @ LUMA709
        sp, wd = P["grade_split"], P["grade_width"]
        wh = smoothstep(sp - wd, sp + wd, y)
        ws = 1 - wh
        wm = 4 * ws * wh
        ws, wh = ws * (1 - 0.5 * wm), wh * (1 - 0.5 * wm)
        for (tint, lum), w in zip(P["zones_grade"], (ws, wm, wh, np.ones_like(y))):
            e = e + w[:, None] * (tint + lum)
        e = np.clip(e, 0.0, 1.0)

    if P["curve_ch"]:
        e = np.stack([lut_apply(P["lut"][c + 1], e[:, c]) for c in range(3)], -1)
        e = np.clip(e, 0.0, 1.0)

    # viñeta (después del recorte) y grano
    if P["vig"] != 0:
        qx, qy = (u - 0.5) * 2, (v - 0.5) * 2
        rr = (P["vig_round"] + 1) / 2
        if W >= H:
            qx = qx * mix(1.0, W / H, rr)
        else:
            qy = qy * mix(1.0, H / W, rr)
        d = np.sqrt(qx * qx + qy * qy) / math.sqrt(2)
        start = 0.2 + 0.7 * P["vig_mid"]
        m = smoothstep(start, start + 0.02 + 0.6 * P["vig_feather"], d)[:, None]
        e = e * (1 + 0.9 * P["vig"] * m) if P["vig"] < 0 else mix(e, 1.0, 0.9 * P["vig"] * m)
    if P["grain"] > 0:
        cell = (max(W, H) / REF_EDGE) * (1.5 + 4 * P["grain_size"])
        gx, gy = u * W / cell, v * H / cell
        ix, iy = np.floor(gx), np.floor(gy)
        fx, fy = gx - ix, gy - iy
        fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
        n00, n10 = hash01(ix, iy), hash01(ix + 1, iy)
        n01, n11 = hash01(ix, iy + 1), hash01(ix + 1, iy + 1)
        n = mix(mix(n00, n10, fx), mix(n01, n11, fx), fy)
        n = mix(n, n00, 0.5 * P["grain_rough"])
        e = e + ((n - 0.5) * 0.2 * P["grain"])[:, None]
    return np.clip(e, 0.0, 1.0).astype(np.float32)


def render(lin: np.ndarray, gd: np.ndarray, settings: dict | None = None) -> np.ndarray:
    """La foto revelada: (alto, ancho, 3) sRGB codificado, float32 de 0 a 1. Por tandas de filas.
    Con recorte o giros, la salida tiene el tamaño del recorte."""
    P = params(settings or {})
    H, W = lin.shape[:2]
    Wo, Ho, W2, H2 = frame(W, H, P)
    l, t, r, b = P["geo"]["crop"]
    out = np.empty((H2, W2, 3), dtype=np.float32)
    ident = geometry_identity(P)
    xs = (np.arange(W2, dtype=np.float32) + 0.5) / W2
    for y0 in range(0, H2, BAND):
        y1 = min(H2, y0 + BAND)
        ys = (np.arange(y0, y1, dtype=np.float32) + 0.5) / H2
        u = np.broadcast_to(xs[None, :], (y1 - y0, W2)).ravel()
        v = np.broadcast_to(ys[:, None], (y1 - y0, W2)).ravel()
        if ident:
            rgb = lin[y0:y1].reshape(-1, 3)
            G = gd[y0:y1].reshape(-1, 5)
            (ug, vg), _, _, lens_t = source_coords(u, v, W, H, P)
            inside = None
        else:
            uf, vf = l + u * (r - l), t + v * (b - t)             # en el cuadro girado, sin recortar
            (ug, vg), (ur, vr), (ub, vb), lens_t = source_coords(uf, vf, Wo, Ho, P)
            inside = (ug >= 0) & (ug <= 1) & (vg >= 0) & (vg <= 1)
            (ug, vg), (ur, vr), (ub, vb) = orient(ug, vg, P), orient(ur, vr, P), orient(ub, vb, P)
            base = sample(lin, ug, vg)
            rgb = np.stack([sample(lin[..., :1], ur, vr)[:, 0], base[:, 1], sample(lin[..., 2:], ub, vb)[:, 0]], -1)
            G = sample(gd, ug, vg)
        e = _pixels(rgb.astype(np.float32), G.astype(np.float32), u, v, lens_t.astype(np.float32), W2, H2, P)
        if inside is not None:
            e = np.where(inside[:, None], e, 0.0)
        out[y0:y1] = e.reshape(y1 - y0, W2, 3)
    return out


def develop(lin: np.ndarray, settings: dict | None = None, gd: np.ndarray | None = None) -> np.ndarray:
    """RGB lineal Rec.2020 → sRGB codificado. Calcula las guías si no vienen."""
    return render(lin, guides(lin) if gd is None else gd, settings)


def histogram(srgb: np.ndarray, bins: int = 256) -> dict:
    """Histograma por canal y de luminancia, sobre la imagen final (como el de Lightroom)."""
    small = srgb[::2, ::2] if srgb.shape[0] * srgb.shape[1] > 1_000_000 else srgb
    idx = np.clip((small * (bins - 1) + 0.5).astype(np.int32), 0, bins - 1)
    out = {c: np.bincount(idx[..., i].ravel(), minlength=bins).tolist() for i, c in enumerate("rgb")}
    luma = np.clip((small @ LUMA709) * (bins - 1) + 0.5, 0, bins - 1).astype(np.int32)
    out["l"] = np.bincount(luma.ravel(), minlength=bins).tolist()
    total = idx.shape[0] * idx.shape[1]
    out["clip_low"] = float(np.mean(np.all(idx == 0, axis=-1)))         # sombras recortadas (negro puro)
    out["clip_high"] = float(np.mean(np.any(idx == bins - 1, axis=-1)))  # altas luces recortadas en algún canal
    out["pixels"] = total
    return out


def auto(lin: np.ndarray) -> dict:
    """✦ Auto (Básicos): exposición para llevar los medios a su sitio, y altas luces, sombras, blancos y
    negros para aprovechar el rango sin recortar. Mira la foto sin ajustes."""
    L = (lin[::4, ::4] @ LUMA).ravel()
    L = L[np.isfinite(L)]
    med = float(np.median(L)) + 1e-6
    ev = float(np.clip(np.log2(dec(np.float32(0.46)) / med), -3, 3))
    # sin quemar el cielo: si lo más claro (el 3 %) pasaría de 1,6 (lo que Altas luces todavía recoge), sube
    # solo la mitad de lo que pide el medio; el primer plano lo levantan las sombras
    ev_hi = float(np.log2(1.6 / (np.percentile(L, 97) + 1e-6)))
    if ev_hi < ev:
        ev = max(-3.0, ev_hi + 0.5 * (ev - ev_hi))
    p = enc(np.clip(L * 2 ** ev, 0, None))
    hi = float(np.mean(p > 0.97))
    lo = float(np.mean(p < 0.06))
    p99, p01 = float(np.percentile(p, 99.5)), float(np.percentile(p, 0.5))
    r = lambda x: float(round(x))  # noqa: E731
    return {"basic": {
        "exposure": round(ev, 2),
        "highlights": r(-min(80, 20 + 300 * hi)),
        "shadows": r(min(60, 10 + 250 * lo)),
        "whites": r(np.clip((0.97 - p99) * 200, -40, 40)),
        "blacks": r(np.clip(-(p01 - 0.02) * 300, -40, 20)),
        "contrast": 10.0, "vibrance": 15.0,
    }}


def to_8bit(srgb: np.ndarray) -> np.ndarray:
    return (np.clip(srgb, 0, 1) * 255 + 0.5).astype(np.uint8)


def to_16bit(srgb: np.ndarray) -> np.ndarray:
    return (np.clip(srgb, 0, 1) * 65535 + 0.5).astype(np.uint16)
