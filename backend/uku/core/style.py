"""Mi estilo: Uku aprende cómo editas el color a partir de pares RAW → tu JPG final (como «Mi estilo» de Kanu).

De cada par aprende dos cosas, partiendo de una base automática (✦ Auto y un balance de blancos automático):
1. La CURVA de tonos que lleva el brillo de la base al de tu final: 7 puntos, comparando los percentiles de
   luminancia. A diferencia de los 6 deslizadores de tono (que tienen muchas combinaciones que dan lo mismo,
   y al promediarlas salen fotos planas), una curva tiene una sola forma y se puede promediar.
2. El COLOR con esa curva ya puesta: temperatura y tinte (frente al balance automático), intensidad,
   saturación, gradación de sombras y altas luces, y saturación de cada color.
Se comparan tonos y colores, no píxeles: da igual que hayas recortado, enderezado o retocado.

Con una foto nueva predice cómo se vería tu final: su base más lo que tú cambias en las fotos parecidas (y
lo que en general cambias según la escena). Después busca los deslizadores que llevan la foto a eso.
"""
import numpy as np

from uku.core import develop as D
from uku.core import settings as S

QS = (2, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98)
TONE = ("exposure", "contrast", "highlights", "shadows", "whites", "blacks")   # los pone ✦ Auto, no se aprenden
WB = {"temp": (-100, 100, 10), "tint": (-100, 100, 10)}
COLOR = {**WB, "vibrance": (-60, 100, 14), "saturation": (-80, 80, 10)}
GRADE = {"sh_x": (-60, 60, 10), "sh_y": (-60, 60, 10), "hi_x": (-60, 60, 10), "hi_y": (-60, 60, 10)}
LOCALC = {"dehaze": (-10, 100, 15), "clarity": (-30, 100, 15)}   # quitar neblina y contraste local
RANGES = {**COLOR, **LOCALC, **GRADE}
CURVE_X = (0.06, 0.15, 0.3, 0.5, 0.7, 0.85, 0.95)   # dónde van los puntos de la curva aprendida
# cuánto puede subir o bajar cada punto: poco en los extremos, para que las luces no salten de golpe a blanco
CURVE_MAX = np.array((0.1, 0.2, 0.3, 0.3, 0.25, 0.12, 0.05))
LQ = tuple(range(2, 99, 4))                         # percentiles de luminancia que debe calzar la curva
SAMPLES = 6000


# ---------- medir ----------

def hue_stats(e: np.ndarray):
    """Por gama de color (las 8 de la mezcla): cuánto ocupa y su saturación media (solo píxeles con color)."""
    h, s, v = D.rgb2hsv(e)
    cen = np.array(D.HSL_CENTERS + (360.0,), dtype=np.float32)
    i = np.clip(np.searchsorted(cen, h, side="right") - 1, 0, 7)
    t = (h - cen[i]) / (cen[i + 1] - cen[i])
    w = np.zeros((len(e), 8), np.float32)
    np.add.at(w, (np.arange(len(e)), i), 1 - t)
    np.add.at(w, (np.arange(len(e)), (i + 1) % 8), t)
    w *= np.clip((s * v - 0.04) / 0.10, 0, 1)[:, None]
    tot = w.sum(0) + 1e-9
    return tot / len(e), (w * s[:, None]).sum(0) / tot


def hue_shift_stats(e: np.ndarray):
    """Por gama de color: hacia dónde está corrido el tono de sus píxeles (grados frente al centro de la gama,
    /30, lo que mueve el deslizador de tono a tope) y su brillo medio. Así se ve si tus verdes son más azulados
    o tus naranjas más oscuros, no solo más o menos saturados."""
    h, s, v = D.rgb2hsv(e)
    cen = np.array(D.HSL_CENTERS, dtype=np.float32)
    d = (h[:, None] - cen[None, :] + 180.0) % 360.0 - 180.0          # distancia con signo a cada centro
    half = np.array([30, 30, 60, 60, 45, 45, 45, 45], np.float32)    # media anchura de cada gama
    w = np.clip(1 - np.abs(d) / half, 0, 1) * np.clip((s * v - 0.04) / 0.10, 0, 1)[:, None]
    tot = w.sum(0) + 1e-9
    return (w * d).sum(0) / tot / 30.0, (w * v[:, None]).sum(0) / tot


def describe(e: np.ndarray) -> dict:
    """Firma de tono y color de una imagen sRGB (n, 3): lo que se compara entre tu final y el revelado."""
    Y = e @ D.LUMA709
    q = np.percentile(Y, QS)
    bands = []
    for lo, hi in ((0.0, 0.3), (0.3, 0.7), (0.7, 1.01)):
        m = (Y >= lo) & (Y < hi)
        sel = e[m] if m.sum() > 200 else e
        bands.append((float((sel[:, 0] - sel[:, 2]).mean()), float((sel[:, 1] - (sel[:, 0] + sel[:, 2]) / 2).mean()),
                      float(m.mean())))
    share, hsat = hue_stats(e)
    return {"q": q, "bands": bands, "sat": float((e.max(1) - e.min(1)).mean()), "share": share, "hsat": hsat}


def scene_features(e: np.ndarray) -> list[float]:
    """Tipo de escena (de la foto con ✦ Auto): con esto se buscan tus pares parecidos."""
    d = describe(e)
    q = d["q"]
    return [float(q[0]), float(q[2]), float(q[6]), float(q[10]), float(q[12]),
            d["bands"][1][0], d["bands"][1][1], d["sat"]]


def is_bw(e: np.ndarray) -> bool:
    return float((e.max(1) - e.min(1)).mean()) < 0.012


# ---------- revelar una muestra de píxeles con unos ajustes ----------

class Sample:
    """Una rejilla regular de puntos de un RAW (lineal + guías), lista para revelarse rápido muchas veces.
    Es rejilla y no puntos al azar para poder medir también el contraste local y la neblina."""

    def __init__(self, lin: np.ndarray, n: int = SAMPLES, seed: int = 0):
        gd = D.guides(lin)
        H, W = lin.shape[:2]
        self.gw = max(8, round(np.sqrt(n * W / H)))
        self.gh = max(8, round(n / self.gw))
        y = ((np.arange(self.gh) + 0.5) * H / self.gh).astype(int)
        x = ((np.arange(self.gw) + 0.5) * W / self.gw).astype(int)
        yy, xx = np.meshgrid(y, x, indexing="ij")
        self.rgb = lin[yy, xx].reshape(-1, 3).astype(np.float32)
        self.G = gd[yy, xx].reshape(-1, 5).astype(np.float32)
        self.u = ((xx.ravel() + 0.5) / W).astype(np.float32)
        self.v = ((yy.ravel() + 0.5) / H).astype(np.float32)
        self.W, self.H = W, H
        (_, _), _, _, self.lens = D.source_coords(self.u, self.v, W, H, D.params({}))

    def render(self, settings: dict) -> np.ndarray:
        return D._pixels(self.rgb, self.G, self.u, self.v, self.lens, self.W, self.H, D.params(settings))

    def grid_of(self, img: np.ndarray) -> np.ndarray:
        """Otra imagen (tu final, con su propio encuadre) en una rejilla con la misma separación entre puntos."""
        h, w = img.shape[:2]
        L = max(self.gw, self.gh) / max(self.W, self.H)    # puntos por píxel de la original
        gw, gh = max(8, round(w * L * max(self.W, self.H) / max(w, h))), max(8, round(h * L * max(self.W, self.H) / max(w, h)))
        y = ((np.arange(gh) + 0.5) * h / gh).astype(int)
        x = ((np.arange(gw) + 0.5) * w / gw).astype(int)
        return img[y[:, None], x[None, :]]

    def target(self, final: np.ndarray) -> np.ndarray:
        """La firma completa de tu final (imagen entera, sRGB 0-1)."""
        return np.concatenate([signature(final.reshape(-1, 3)[::7]), local_stats(self.grid_of(final))])

    def sig(self, e: np.ndarray) -> np.ndarray:
        """La firma completa de un revelado de esta rejilla."""
        return np.concatenate([signature(e), local_stats(e.reshape(self.gh, self.gw, 3))])


def local_stats(img: np.ndarray) -> np.ndarray:
    """Contraste local fino y medio (claridad) y cuánta neblina queda (el mínimo de los canales sube con ella)."""
    Y = (img @ D.LUMA709).astype(np.float32)
    b1, b4 = D.gauss(Y, 1.0), D.gauss(Y, 4.0)
    d1, d2 = np.abs(Y - b1), np.abs(b1 - b4)
    mn = img.min(-1)
    return np.concatenate([np.percentile(d1, (50, 90)) * 25, np.percentile(d2, (50, 90)) * 15,
                           np.percentile(mn, (5, 25, 50)) * 4]).astype(np.float64)


def to_settings(p: dict, base: dict | None = None) -> dict:
    """Los números del ajuste → ajustes de Uku (la gradación va en coordenadas x, y → tono y saturación)."""
    s = S.normalize(base)
    for k in [*TONE, *COLOR, *LOCALC]:
        if k in p:
            s["basic"][k] = float(p[k])
    if p.get("curve") is not None:
        s["curve"]["points"]["rgb"] = curve_points(p["curve"])
    for z, (kx, ky) in (("shadows", ("sh_x", "sh_y")), ("highlights", ("hi_x", "hi_y"))):
        if kx in p or ky in p:
            x, y = float(p.get(kx, 0)), float(p.get(ky, 0))
            s["grading"][z]["sat"] = float(min(100, np.hypot(x, y)))
            s["grading"][z]["hue"] = float(np.degrees(np.arctan2(y, x)) % 360)
    for k in ("sat", "hue", "lum"):
        if f"hsl_{k}" in p:
            s["hsl"][k] = [float(v) for v in p[f"hsl_{k}"]]
    if p.get("bw"):
        s["basic"]["treatment"] = "bw"
    return S.normalize(s)


def curve_points(d) -> list[list[float]]:
    """Desplazamientos aprendidos (uno por punto de CURVE_X) → puntos de la curva RGB, siempre creciente."""
    y = np.clip(np.array(CURVE_X) + np.clip(np.asarray(d, dtype=np.float64), -CURVE_MAX[:len(d)], CURVE_MAX[:len(d)]), 0.0, 1.0)
    y = np.maximum.accumulate(np.maximum(y, 0.0))
    return [[0.0, 0.0]] + [[x, round(float(v), 4)] for x, v in zip(CURVE_X, y)] + [[1.0, 1.0]]


# ---------- ajustar un par ----------

HSL_KEYS = [f"hsl{i}" for i in range(8)] + [f"hue{i}" for i in range(8)] + [f"lum{i}" for i in range(8)]
SCALE = {**{k: v[2] for k, v in RANGES.items()}, **{k: 20.0 for k in HSL_KEYS}}
BOUNDS = {**{k: (v[0], v[1]) for k, v in RANGES.items()}, **{k: (-40.0, 40.0) for k in HSL_KEYS}}


def _nums(keys: list[str], x: np.ndarray, bw: bool) -> dict:
    p = {k: float(v * SCALE[k]) for k, v in zip(keys, x)}
    p["hsl_sat"] = [p.pop(f"hsl{i}", 0.0) for i in range(8)]
    p["hsl_hue"] = [p.pop(f"hue{i}", 0.0) for i in range(8)]
    p["hsl_lum"] = [p.pop(f"lum{i}", 0.0) for i in range(8)]
    p["bw"] = bw
    return p


def signature(e: np.ndarray) -> np.ndarray:
    """Firma de tono y color como vector (para cuando el final no tiene el mismo encuadre que el RAW):
    percentiles de luminancia, color medio y saturación en 5 franjas de brillo, y saturación por gama."""
    Y = e @ D.LUMA709
    out = list(np.percentile(Y, QS) * 2)
    chroma = e.max(1) - e.min(1)
    for lo, hi in ((0, .15), (.15, .35), (.35, .6), (.6, .85), (.85, 1.01)):
        m = (Y >= lo) & (Y < hi)
        # una franja casi vacía pesa casi nada (y no depende de cuántos píxeles tenga la muestra)
        w = min(1.0, float(m.mean()) * 8) ** 0.5 if m.sum() >= 10 else 0.0
        sel, ch = (e[m], chroma[m]) if m.sum() >= 10 else (e[:1] * 0, chroma[:1] * 0)
        out += [w * 6 * float((sel[:, 0] - sel[:, 2]).mean()), w * 6 * float((sel[:, 1] - (sel[:, 0] + sel[:, 2]) / 2).mean()),
                w * 4 * float(ch.mean())]
    out += list(np.percentile(chroma, (25, 50, 75, 95)) * 3)
    # cada canal por separado, sobre todo en las luces: si tus blancos son neutros, el tinte no puede mancharlos
    pc = np.percentile(e, (10, 50, 90, 97, 99.5), axis=0)
    out += list(((pc - pc.mean(1, keepdims=True)) * np.array([1, 1, 2, 3, 3])[:, None]).ravel() * 6)
    share, hsat = hue_stats(e)
    wt = np.minimum(1, (share / 0.1) ** 0.5)
    out += list(wt * hsat * 3)
    hsh, hval = hue_shift_stats(e)
    out += list(wt * hsh * 2) + list(wt * hval * 2)
    return np.array(out, dtype=np.float64)


def _lm(res, x0: np.ndarray, lo: np.ndarray, hi: np.ndarray, iters: int = 30, h: float = 0.05):
    """Levenberg–Marquardt con jacobiano por diferencias (los parámetros ya van en «pasos típicos»)."""
    x = np.clip(x0.astype(np.float64), lo, hi)
    r = res(x)
    cost, lam = float(r @ r), 1e-2
    for _ in range(iters):
        J = np.empty((len(r), len(x)))
        for j in range(len(x)):
            d = h if x[j] + h <= hi[j] else -h
            xj = x.copy()
            xj[j] += d
            J[:, j] = (res(xj) - r) / d
        A, g = J.T @ J, J.T @ r
        improved = False
        for _ in range(6):
            step = np.linalg.solve(A + lam * (np.diag(np.diag(A)) + 1e-6 * np.eye(len(x))), -g)
            xn = np.clip(x + step, lo, hi)
            rn = res(xn)
            cn = float(rn @ rn)
            if cn < cost:
                x, r, lam, improved = xn, rn, max(lam / 3, 1e-6), True
                break
            lam *= 4
        if not improved or float(np.abs(step).max()) < 1e-3:
            break
        cost = float(r @ r)
    return x, float(r @ r)


def _luma_q(e: np.ndarray) -> np.ndarray:
    return np.percentile(e @ D.LUMA709, LQ)


def fit_curve(sample: Sample, target: np.ndarray, nums: dict, x0=None) -> list[float]:
    """La curva que lleva los tonos de nums a los de tu final (target: sus percentiles de luminancia, LQ),
    suave y creciente."""
    n = len(CURVE_X)
    lo, hi = -CURVE_MAX.astype(float), CURVE_MAX.astype(float)
    D2 = np.diff(np.eye(n), 2, axis=0)

    def res(x):
        q = _luma_q(sample.render(to_settings({**nums, "curve": x})))
        return np.concatenate([(q - target) * 10, 0.6 * (D2 @ x), 0.15 * x])

    x, _ = _lm(res, np.zeros(n) if x0 is None else np.asarray(x0, float), lo, hi, iters=25, h=0.01)
    return [round(float(v), 4) for v in x]


def fit(sample: Sample, final: np.ndarray | None, base: dict | None = None, rounds: int = 2,
        target: np.ndarray | None = None, bw: bool = False, reg: float = 1.0,
        limits: dict | None = None) -> dict:
    """Lo que hiciste en un par: la curva de tonos y el color, por turnos (el color también mueve el brillo).
    final: tu JPG entero (alto, ancho, 3; sRGB 0-1). O, sin final, target: la firma a la que hay que llegar
    (la que se predice para una foto nueva) y si es blanco y negro. limits: otros topes para algún deslizador."""
    base = dict(base or {})
    if final is not None:
        flat = final.reshape(-1, 3)[::3]
        bw = is_bw(flat)
        target = sample.target(final)
        lq = _luma_q(flat)
    else:
        lq = np.interp(LQ, QS, np.asarray(target)[:len(QS)] / 2)   # los percentiles de brillo van al principio
    keys = list(WB) if bw else list(RANGES) + HSL_KEYS
    x_base = np.array([float(base.get(k, 0.0)) / SCALE[k] for k in keys])
    lim = {**BOUNDS, **(limits or {})}
    lo = np.array([lim[k][0] / SCALE[k] for k in keys])
    hi = np.array([lim[k][1] / SCALE[k] for k in keys])
    w = reg * np.sqrt(0.02) * np.ones(len(keys))
    w[[i for i, k in enumerate(keys) if k[:3] in ("hsl", "hue", "lum")]] *= 3   # por color solo si de verdad cambia algo
    w[[i for i, k in enumerate(keys) if k in GRADE]] *= 3   # el tinte de sombras y luces mancha los blancos: solo si es claro
    x, curve = x_base.copy(), None
    # por etapas: primero lo grueso (balance, intensidad, saturación), después todo; si no, los finos
    # (gradación, color por color) se ponen a imitar un balance y el ajuste se queda en un falso mínimo
    coarse = np.array([k in COLOR for k in keys])
    for r in range(rounds + 1):
        curve = fit_curve(sample, lq, {**base, **_nums(keys, x, bw)}, curve)
        free = coarse if r == 0 else np.ones(len(keys), bool)

        def res(z, curve=curve, free=free):
            xx = x.copy()
            xx[free] = z
            e = sample.render(to_settings({**base, **_nums(keys, xx, bw), "curve": curve}))
            return np.concatenate([(sample.sig(e) - target) * 10, w * (xx - x_base)])

        z, _ = _lm(res, x[free], lo[free], hi[free])
        x = x.copy()
        x[free] = z
    p = _nums(keys, x, bw)
    out = {k: float(round(v)) for k, v in p.items() if k not in ("hsl_sat", "hsl_hue", "hsl_lum", "bw")}
    for k in ("hsl_sat", "hsl_hue", "hsl_lum"):
        out[k] = [float(round(v)) if abs(v) >= 4 else 0.0 for v in p[k]]
    out["bw"] = bw
    out["curve"] = curve
    e = sample.render(to_settings({**base, **out}))
    out["loss"] = round(float(np.sqrt(np.mean((sample.sig(e) - target) ** 2))), 4)
    return out


# ---------- aplicar ----------

def rich_features(sample: Sample, e: np.ndarray, lin: np.ndarray, features: list[float]) -> list[float]:
    """Todo lo que describe la escena revelada con la base: brillo, color por franja y por gama, contraste local
    y neblina, y lo clara que estaba la toma. Con esto (y la firma de la base) se buscan tus pares parecidos."""
    d = describe(e)
    out = np.concatenate([d["q"], [b for band in d["bands"] for b in band], [d["sat"]], d["share"], d["hsat"],
                          local_stats(e.reshape(sample.gh, sample.gw, 3)),
                          [np.log2(np.median(lin[::4, ::4] @ D.LUMA) + 1e-6)], features])
    return [round(float(v), 5) for v in out]


def predict_target(pairs: list[dict], rich: list[float], sig_base: list[float], k: int = 15):
    """Cómo se vería tu final de una foto nueva, como firma: su base más lo que tú le cambias a la base en las
    fotos parecidas (vecinas, pesando más las más cercanas) y lo que en general cambias según la escena (una
    regresión lineal). Probado con tus fotos sin dejar ver las de la misma ráfaga: se acerca más a tus finales
    que promediar los deslizadores de las vecinas, porque dos ediciones con deslizadores distintos pueden verse
    igual y su promedio no. Devuelve (firma, nombres de las vecinas, confianza, si es blanco y negro)."""
    ps = [p for p in pairs if p.get("rich") and p.get("sig_base") and p.get("sig_final")]
    if not ps:
        return None
    X = np.array([p["rich"] + p["sig_base"] for p in ps])
    Dl = np.array([np.subtract(p["sig_final"], p["sig_base"]) for p in ps])
    x = np.array(rich + sig_base)
    mu, sd = X.mean(0), X.std(0) + 1e-6
    Z, z = (X - mu) / sd, (x - mu) / sd
    d = np.sqrt(((Z - z) ** 2).sum(1))
    k = min(k, len(ps))
    idx = np.argsort(d)[:k]
    w = 1 / (d[idx] + 0.3) ** 2
    w /= w.sum()
    delta = w @ Dl[idx]
    if len(ps) >= 40:   # con pocos pares la regresión no aprende nada fiable
        Z1 = np.hstack([Z, np.ones((len(ps), 1))])
        W = np.linalg.solve(Z1.T @ Z1 + 10 * np.eye(Z1.shape[1]), Z1.T @ Dl)
        delta = 0.6 * delta + 0.4 * (np.append(z, 1.0) @ W)
    alpha = len(ps) / (len(ps) + 3)
    bw = sum(wi for wi, i in zip(w, idx) if ps[i]["params"].get("bw")) > 0.5
    return np.asarray(sig_base) + alpha * delta, [ps[i]["name"] for i in idx], round(alpha, 2), bw


def _from_stops(s: float) -> float:
    """Valor del deslizador (−1…1) que da s pasos con 0,5x + 0,5x³ (lo que usa el balance de blancos)."""
    x = float(np.clip(s, -1, 1))
    for _ in range(20):
        x -= (0.5 * x + 0.5 * x ** 3 - s) / (0.5 + 1.5 * x * x)
    return float(np.clip(x, -1, 1))


def auto_wb(lin: np.ndarray) -> dict:
    """Balance de blancos automático, solo para cuando la cámara se equivocó feo (como un RAW todo magenta).
    Una escena verde (selva) o naranja (atardecer) no se toca: ese color es de la escena, y si la base lo
    «corrigiera», tu estilo aprendería a deshacerlo y lo aplicaría mal a fotos sin ese color.
    Mide el mundo gris en los medios tonos: tinte solo si falta verde (magenta), temperatura solo si es extrema."""
    px = lin[::6, ::6].reshape(-1, 3)
    Y = px @ D.LUMA
    m = (Y > np.percentile(Y, 20)) & (Y < np.percentile(Y, 95)) & (px.min(1) > 1e-4)
    lr, lg, lb = np.log2(px[m] if m.sum() > 100 else px + 1e-4).mean(0)
    st, sn = (lb - lr) / 2, lg - (lr + lb) / 2
    st *= float(np.clip((abs(st) - 0.5) / 0.3, 0, 1))
    sn *= float(np.clip((-sn - 0.3) / 0.3, 0, 1))
    return {"temp": float(round(100 * _from_stops(st))), "tint": float(round(100 * _from_stops(sn)))}


def auto_numbers(lin: np.ndarray) -> dict:
    """✦ Auto por reglas como números planos."""
    return {k: float(v) for k, v in D.auto(lin)["basic"].items()}


def base_numbers(lin: np.ndarray) -> dict:
    """La base automática del estilo: ✦ Auto más el balance automático."""
    return {**auto_numbers(lin), **auto_wb(lin)}
