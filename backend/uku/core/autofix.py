"""Lo que ✦ Auto arregla además del color: enderezar el horizonte y quitar el ruido.

Enderezar: busca una línea larga casi horizontal (el horizonte, el mar, la orilla de un río). Si la encuentra
clara, ese es el giro; si la foto no tiene una (un bosque, rocas, una cara), no la toca. Después recorta lo justo para que no se
vean las esquinas vacías, con la misma proporción (como «Restringir recorte» de Lightroom).

Ruido: cuánto ruido se ve depende de la sensibilidad (ISO) y de cuánto se aclaró la foto (cada paso de
exposición que se sube lo duplica). Con eso se elige la reducción de ruido de luminancia.
"""
import math

import numpy as np

from uku.core import develop as D

MAX_TILT = 6.0      # grados: más que eso no es una foto torcida, es una decisión
APPLY_MAX = 4.0     # y solo se corrige solo hasta 4°: más es raro y conviene que lo decidas tú
MIN_TILT = 0.25     # menos no se nota


def _small_luma(lin: np.ndarray, edge: int = 900) -> np.ndarray:
    H, W = lin.shape[:2]
    k = max(1, round(max(H, W) / edge))
    y = (lin[: H - H % k, : W - W % k] @ D.LUMA).reshape(H // k, k, W // k, k).mean((1, 3))
    return np.log2(np.maximum(y, 1e-4)).astype(np.float32)


def tilt(lin: np.ndarray) -> tuple[float, float]:
    """(grados que hay que girar con el deslizador Enderezar, confianza 0-1). Busca una línea larga casi
    horizontal (el horizonte, la orilla de un río, el mar): para cada ángulo de -MAX_TILT a MAX_TILT suma los
    bordes horizontales a lo largo de rectas con ese ángulo (transformada de Radon) y se queda con el ángulo en
    que más se juntan en una sola recta. Confianza alta solo si esa recta cruza casi toda la foto y se destaca
    mucho de los otros ángulos: con tus fotos, los bosques, las rocas y las caras no la pasan."""
    Y = D.gauss(_small_luma(lin, 700), 1.2)
    H, W = Y.shape
    gy = np.zeros_like(Y)
    gx = np.zeros_like(Y)
    gy[1:-1] = Y[2:] - Y[:-2]
    gx[:, 1:-1] = Y[:, 2:] - Y[:, :-2]
    E = np.maximum(np.abs(gy) - np.abs(gx), 0)          # bordes casi horizontales
    E = np.where(E > np.percentile(E, 97), E, 0)
    yy, xx = np.nonzero(E)
    if len(yy) < 50:
        return 0.0, 0.0
    w = E[yy, xx]
    xc, yc = xx - W / 2, yy - H / 2
    angs = np.arange(-MAX_TILT, MAX_TILT + 1e-6, 0.1)
    prof = np.empty(len(angs))
    for k, a in enumerate(angs):
        t = math.radians(a)
        r = np.round(yc * math.cos(t) - xc * math.sin(t) + H).astype(int)
        h = np.bincount(r, weights=w, minlength=3 * H)
        prof[k] = (h[:-1] + h[1:]).max()
    i = int(np.argmax(prof))
    cover = prof[i] / (W * np.percentile(w, 90))        # ~1: un borde marcado de lado a lado
    sharp = prof[i] / np.median(prof)                   # cuánto gana ese ángulo a los demás
    conf = min(np.clip((cover - 0.6) / 0.25, 0, 1), np.clip((sharp - 2.0) / 0.5, 0, 1))
    return -float(angs[i]), float(conf)


def straighten(lin: np.ndarray) -> dict | None:
    """Los ajustes de geometría para enderezar (giro y recorte), o None si no hace falta o no está claro."""
    a, conf = tilt(lin)
    if conf < 0.5 or not MIN_TILT <= abs(a) <= APPLY_MAX:
        return None
    a = round(a, 1)
    H, W = lin.shape[:2]
    t = math.radians(abs(a))
    # cuánto hay que acercar para que el cuadro girado no muestre esquinas vacías
    f = math.cos(t) + max(W / H, H / W) * math.sin(t)
    m = (1 - 1 / f) / 2
    return {"rotate": a, "crop_l": round(m, 4), "crop_t": round(m, 4), "crop_r": round(1 - m, 4), "crop_b": round(1 - m, 4)}


def level(lin: np.ndarray) -> dict:
    """El botón AUTO de Enderezar: lo pides tú, así que se conforma con menos confianza que ✦ Auto, y llega hasta
    MAX_TILT. {"rotate": grados o None si no encontró una línea, "conf": 0-1}."""
    a, conf = tilt(lin)
    if conf < 0.25:
        return {"rotate": None, "conf": round(conf, 2)}
    return {"rotate": round(a, 1) if abs(a) >= 0.1 else 0.0, "conf": round(conf, 2)}


def noise(iso: float | None, exposure: float) -> dict:
    """Reducción de ruido según el ISO y cuánto se aclaró: nada hasta ISO 400 sin aclarar, y sube ~8 por paso."""
    if not iso or iso <= 0:
        return {}
    stops = math.log2(iso / 400.0) + max(exposure, 0.0)
    return {"nr_luma": float(np.clip(round(8 * stops), 0, 45))} if stops > 0 else {"nr_luma": 0.0}
