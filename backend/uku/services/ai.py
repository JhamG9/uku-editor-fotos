"""Quitar con IA: prepara PyTorch y el modelo LaMa la primera vez, y guarda el relleno de cada trazo.

El relleno se calcula una vez por trazo (su id, su forma y su tamaño) a la escala del modelo y se guarda en
.cache/ia; al revelar la vista previa o exportar se agranda a la resolución que toque, con el grano de la foto.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import threading

import numpy as np

from uku import config
from uku.ai import lama
from uku.core import retouch

CACHE = config.CACHE / "ia"
_mem: dict[str, np.ndarray] = {}
_setup = {"status": "idle", "step": "", "error": None}


def _key(sp: dict) -> str:
    sig = json.dumps([sp.get("id", ""), sp["pts"], sp["r"]], separators=(",", ":"))
    return hashlib.sha1(sig.encode()).hexdigest()[:20]


def _fill(sp: dict, rgb: np.ndarray, hole: np.ndarray) -> np.ndarray:
    k = _key(sp)
    low = _mem.get(k)
    f = CACHE / f"{k}.npy"
    if low is None and f.exists():
        low = np.load(f).astype(np.float32)
    if low is None:
        low = lama.fill_lowres(rgb, hole)
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp.npy")
        np.save(tmp, low.astype(np.float16))
        tmp.replace(f)
    if len(_mem) > 64:
        _mem.pop(next(iter(_mem)))
    _mem[k] = low
    return lama.place(low, rgb, hole, seed=int(k[:8], 16))


retouch.AI = _fill


def ready() -> bool:
    return lama.available() and lama.status()["model"]


def status() -> dict:
    return {**lama.status(), "ready": ready(), "setup": dict(_setup)}


def _install() -> None:
    try:
        if not lama.available():
            _setup.update(status="instalando", step="PyTorch (motor de la IA)", error=None)
            r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "torch>=2.4"], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError("No se pudo instalar PyTorch: " + (r.stderr.strip().splitlines() or ["?"])[-1])
            import importlib
            importlib.invalidate_caches()
        if not lama.status()["model"]:
            _setup.update(status="instalando", step="el modelo LaMa", error=None)
            lama.download()
        _setup.update(status="listo", step="", error=None)
    except Exception as e:  # noqa: BLE001
        _setup.update(status="error", error=str(e))


def setup() -> dict:
    """Instala lo que falte (PyTorch y el modelo) en otro hilo. status() dice cómo va."""
    if _setup["status"] != "instalando" and not ready():
        _setup.update(status="instalando", step="", error=None)
        threading.Thread(target=_install, daemon=True).start()
    return status()


def prepare(lin: np.ndarray, sp: dict) -> None:
    """Calcula (y guarda) el relleno de un trazo nuevo sobre la vista previa, antes de agregarlo a la receta."""
    if not ready():
        raise RuntimeError("Falta preparar la IA (PyTorch y el modelo LaMa)")
    H, W = lin.shape[:2]
    x0, y0, x1, y1 = retouch.ai_box(sp, W, H)
    pts, R, _ = retouch._pixels(sp, W, H)
    d = retouch._distance(pts, np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    _fill(sp, lin[y0:y1, x0:x1].astype(np.float32), d < R + 1)
