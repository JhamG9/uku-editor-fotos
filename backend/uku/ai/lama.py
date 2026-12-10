"""Quitar con IA: LaMa (Big LaMa, Samsung AI, licencia Apache-2.0), como «Quitar» y el relleno de Photoshop.

Reconstruye lo que hay detrás de lo que pintas (una persona, un letrero, un cable grueso) mirando lo de
alrededor, sin texto. Corre en la Mac con PyTorch (en la GPU con Metal si se puede; si no, en el procesador).
El modelo (206 MB) no va en el repositorio: se baja la primera vez a la carpeta Modelos de Uku.
"""
from __future__ import annotations

import hashlib
import threading
import urllib.request
from pathlib import Path

import numpy as np

from uku import config

URL = "https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt"
SHA256 = "344c77bbcb158f17dd143070d1e789f38a66c04202311ae3a258ef66667a9ea9"
SIZE = 205669692
MAX_SIDE = 512           # el pedazo que ve el modelo, como mucho: LaMa rellena mejor a la escala con que aprendió
GAMMA = 2.2

_lock = threading.Lock()
_model = None
_device = None
_download = {"status": "idle", "done": 0, "total": SIZE, "error": None}


def path() -> Path:
    return config.MODELS / "big-lama.pt"


def available() -> bool:
    """PyTorch instalado (el modelo se puede bajar después)."""
    try:
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


def status() -> dict:
    f = path()
    ready = f.exists() and f.stat().st_size == SIZE
    return {"torch": available(), "model": ready, "download": dict(_download), "size": SIZE}


def download() -> None:
    """Baja el modelo y comprueba su huella SHA-256. Se puede llamar en otro hilo; status() dice cómo va."""
    f = path()
    if f.exists() and f.stat().st_size == SIZE:
        _download.update(status="listo", done=SIZE)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".parcial")
    _download.update(status="bajando", done=0, error=None)
    try:
        h = hashlib.sha256()
        with urllib.request.urlopen(URL, timeout=60) as r, open(tmp, "wb") as out:
            while chunk := r.read(1 << 20):
                out.write(chunk)
                h.update(chunk)
                _download["done"] += len(chunk)
        if h.hexdigest() != SHA256:
            raise ValueError("El modelo bajado no coincide con el original (huella distinta)")
        tmp.replace(f)
        _download.update(status="listo")
    except Exception as e:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        _download.update(status="error", error=str(e))
        raise


def _load():
    global _model, _device
    if _model is not None:
        return _model, _device
    import torch
    if not path().exists():
        raise FileNotFoundError("Falta el modelo de IA: bájalo desde el pincel (Quitar con IA)")
    m = torch.jit.load(str(path()), map_location="cpu").eval()
    dev = torch.device("cpu")
    if torch.backends.mps.is_available():
        try:
            m = m.to("mps")
            with torch.no_grad():
                m(torch.zeros(1, 3, 64, 64, device="mps"), torch.zeros(1, 1, 64, 64, device="mps"))
            dev = torch.device("mps")
        except Exception:  # noqa: BLE001  (si Metal no puede con alguna capa, en el procesador)
            m = m.to("cpu")
    _model, _device = m, dev
    return m, dev


def _resize(a: np.ndarray, h: int, w: int) -> np.ndarray:
    from uku.core.retouch import _resize as rs
    return rs(a if a.ndim == 3 else a[..., None], h, w).astype(np.float32)


def fill_lowres(rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """rgb: (h, w, 3) lineal; mask: (h, w) True donde hay que inventar. Devuelve el pedazo relleno, lineal, al
    tamaño con que trabajó el modelo (como mucho MAX_SIDE): se agranda al aplicarlo, a la resolución que toque."""
    import torch
    h, w = mask.shape
    # a un brillo y una curva como los de una foto (LaMa aprendió con JPEG), y de vuelta al final
    ref = float(np.percentile(rgb[~mask], 99.5)) if (~mask).any() else float(rgb.max())
    k = 0.92 / max(ref, 1e-4)
    img = np.clip(rgb * k, 0, 1) ** (1 / GAMMA)
    s = min(1.0, MAX_SIDE / max(h, w))
    hh, ww = max(8, int(round(h * s / 8)) * 8), max(8, int(round(w * s / 8)) * 8)
    small = _resize(img.astype(np.float32), hh, ww)
    m = _resize(mask.astype(np.float32), hh, ww)[..., 0] > 0.05
    with _lock:
        model, dev = _load()
        t = torch.from_numpy(np.ascontiguousarray(small.transpose(2, 0, 1)))[None].to(dev)
        tm = torch.from_numpy(m.astype(np.float32))[None, None].to(dev)
        with torch.no_grad():
            out = model(t, tm)[0].permute(1, 2, 0).float().cpu().numpy()
    return (np.clip(out, 0, 1) ** GAMMA / k).astype(np.float32)


def place(low: np.ndarray, rgb: np.ndarray, mask: np.ndarray, seed: int = 0) -> np.ndarray:
    """El relleno del modelo agrandado al pedazo rgb (lineal) y, dentro del hueco, con el grano fino de lo que lo
    rodea (al reducir para el modelo se pierde). Igual en cada corrida (semilla fija)."""
    from uku.core.develop import gauss
    h, w = mask.shape
    up = _resize(low, h, w) if low.shape[:2] != (h, w) else low.astype(np.float32)
    ring = ~mask
    if ring.any() and (h > low.shape[0] * 1.2 or w > low.shape[1] * 1.2):
        sig = 1.0
        hp = np.stack([rgb[..., c] - gauss(rgb[..., c], sig) for c in range(3)], -1)
        mean = np.maximum(rgb[ring].mean(0), 1e-5)
        rel = hp[ring].std(0) / mean                              # grano relativo al brillo, por canal
        rng = np.random.default_rng(seed)
        n = 0.75 * rng.standard_normal((h, w, 1)) + 0.25 * rng.standard_normal((h, w, 3))
        up = np.maximum(up * (1 + n.astype(np.float32) * rel), 0)
    return np.where(mask[..., None], up, rgb).astype(np.float32)
