"""Fotos abiertas: la carpeta de un RAW, la caché de vistas previas y las miniaturas.

La vista previa lineal se guarda en .cache/previews como float16 (unos 26 MB por foto de 33 MP; no se comprime
porque el ruido del sensor no deja), con una clave que cambia si cambia el RAW. La caché tiene un tope
(config.CACHE_LIMIT): al pasarlo se borran las vistas previas usadas hace más tiempo. El RAW nunca se toca.
"""
import hashlib
import io
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from uku import config
from uku.core import develop, raw

PREVIEWS = config.CACHE / "previews"
THUMBS = config.CACHE / "thumbs"


def check(path: str | Path, folder_ok: bool = False) -> Path:
    """Ruta absoluta de un RAW que existe. Error legible si no.
    folder_ok: si es una carpeta (soltada en la ventana), su primer RAW."""
    p = Path(path).expanduser()
    if not p.is_absolute():
        raise ValueError(f"La ruta tiene que ser absoluta: {path}")
    if folder_ok and p.is_dir():
        first = next(iter(sorted((f for f in p.iterdir() if f.is_file() and raw.is_raw(f)),
                                 key=lambda f: f.name.lower())), None)
        if first is None:
            raise ValueError(f"La carpeta {p.name} no tiene fotos RAW")
        return first
    if not p.is_file():
        raise FileNotFoundError(str(p))
    if not raw.is_raw(p):
        raise ValueError(f"{p.name} no es un RAW ({', '.join(sorted(raw.RAW_EXT))})")
    return p


def key(p: Path) -> str:
    st = p.stat()
    return hashlib.sha1(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]


def day(f: Path) -> str | None:
    """El día en que se tomó la foto (AAAA-MM-DD, por la hora de la cámara), o None si no lo trae."""
    from uku.services import series
    t = series.capture_time(f)
    return time.strftime("%Y-%m-%d", time.localtime(t)) if t is not None else None


def folder(p: Path) -> list[Path]:
    """Los RAW de la carpeta de la foto (lo que muestra la tira de fotos): por día de la toma y, dentro del día,
    por nombre. Las que no traen fecha van al final."""
    fs = [f for f in p.parent.iterdir() if f.is_file() and raw.is_raw(f) and not f.name.startswith(".")]
    return sorted(fs, key=lambda f: (day(f) or "9999", f.name.lower()))


def preview_file(p: Path) -> Path:
    return PREVIEWS / f"{key(p)}-h3.npy"        # -h: con margen en las luces; 3: del RAW entero, no a media resolución


_FULL: dict[str, np.ndarray] = {}


def full_linear(p: Path) -> np.ndarray:
    """El RAW revelado a resolución completa (float16, en memoria para las dos últimas fotos): de aquí salen
    la vista previa y el detalle al hacer zoom, y es lo mismo que usa la exportación."""
    k = key(p)
    if k not in _FULL:
        while len(_FULL) >= 2:
            _FULL.pop(next(iter(_FULL)))
        _FULL[k] = raw.decode(p).astype(np.float16)
    else:
        _FULL[k] = _FULL.pop(k)                       # usada ahora: la última en salir
    return _FULL[k]


def detail_payload(p: Path, box: tuple[float, float, float, float]) -> tuple[bytes, int, int, tuple[float, ...]]:
    """Un pedazo de la foto a resolución completa con sus guías, para ver de cerca (zoom) los píxeles reales.
    box: (izq, arriba, der, abajo) en 0-1 de la foto. Las guías se calculan con margen alrededor y con los radios
    de la foto entera, así que se ve igual que al exportar. Devuelve el mismo formato que linear_payload y la
    caja que de verdad entregó (ajustada a píxeles)."""
    full = full_linear(p)
    H, W = full.shape[:2]
    x0, x1 = (int(np.floor(np.clip(v, 0, 1) * W)) for v in (box[0], box[2]))
    y0, y1 = (int(np.floor(np.clip(v, 0, 1) * H)) for v in (box[1], box[3]))
    x1, y1 = max(x1, x0 + 1), max(y1, y0 + 1)
    pad = int(np.ceil(3 * max(develop.SIGMAS) * max(H, W) / develop.REF_EDGE)) + 4
    X0, Y0, X1, Y1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
    lin = full[Y0:Y1, X0:X1].astype(np.float32)
    g = develop.guides(lin, edge=max(H, W))[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0]
    lin = lin[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0]
    h, w = lin.shape[:2]
    a = np.concatenate([lin, g[..., :1]], -1).astype(np.float16)
    b = g[..., 1:].astype(np.float16)
    return a.tobytes() + b.tobytes(), w, h, (x0 / W, y0 / H, x1 / W, y1 / H, W, H)


def linear_preview(p: Path) -> np.ndarray:
    """Vista previa lineal Rec.2020 (float32). La primera vez revela el RAW; después la lee de la caché."""
    f = preview_file(p)
    if f.exists():
        f.touch()                                   # usada ahora: la última en borrarse
        return np.load(f).astype(np.float32)
    lin = raw.preview(p, full=full_linear(p).astype(np.float32))
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp.npy")
    np.save(tmp, lin.astype(np.float16))
    tmp.replace(f)
    prune(keep=f)
    return lin


def prune(limit: int | None = None, keep: Path | None = None) -> int:
    """Borra las vistas previas usadas hace más tiempo hasta quedar bajo el tope. Devuelve los bytes liberados."""
    limit = config.CACHE_LIMIT if limit is None else limit
    files = sorted(PREVIEWS.glob("*.npy"), key=lambda f: f.stat().st_mtime) if PREVIEWS.exists() else []
    total = sum(f.stat().st_size for f in files)
    freed = 0
    for f in files:
        if total - freed <= limit:
            break
        if f == keep:
            continue
        size = f.stat().st_size
        f.unlink(missing_ok=True)
        freed += size
    return freed


_GUIDES: dict[str, np.ndarray] = {}


def preview_guides(p: Path) -> np.ndarray:
    """Las guías de la vista previa (para textura, claridad, enfoque…), en memoria para las últimas fotos.
    Se redondean a float16, igual que las recibe la interfaz, para que los dos revelen lo mismo."""
    k = key(p)
    if k not in _GUIDES:
        if len(_GUIDES) >= 3:
            _GUIDES.pop(next(iter(_GUIDES)))
        _GUIDES[k] = develop.guides(linear_preview(p)).astype(np.float16).astype(np.float32)
    return _GUIDES[k]


def render_preview(p: Path, settings: dict | None = None) -> np.ndarray:
    return develop.render(linear_preview(p), preview_guides(p), settings)


def preview_jpeg(p: Path, settings: dict | None = None, quality: int = 90, edge: int | None = None) -> bytes:
    img = Image.fromarray(develop.to_8bit(render_preview(p, settings)))
    if edge:
        img.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def preview_png(p: Path, settings: dict | None = None) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(develop.to_8bit(render_preview(p, settings))).save(buf, "PNG", compress_level=1)
    return buf.getvalue()


def linear_payload(p: Path) -> tuple[bytes, int, int]:
    """Lo que la interfaz sube a la GPU: dos texturas RGBA float16 seguidas, (r, g, b, guía fina) y
    (guía media, guía gruesa, color r, color b)."""
    lin = linear_preview(p)
    g = preview_guides(p)
    h, w = lin.shape[:2]
    a = np.concatenate([lin, g[..., :1]], -1).astype(np.float16)
    b = g[..., 1:].astype(np.float16)
    return a.tobytes() + b.tobytes(), w, h


def histogram(p: Path, settings: dict | None = None) -> dict:
    return develop.histogram(render_preview(p, settings))


FLIP = {3: Image.Transpose.ROTATE_180, 5: Image.Transpose.ROTATE_90, 6: Image.Transpose.ROTATE_270}


def thumbnail(p: Path, edge: int = 320) -> bytes:
    """Miniatura para la tira de fotos: el JPEG de la cámara, derecho; o la vista previa si el RAW no trae uno."""
    f = THUMBS / f"{key(p)}.jpg"
    if f.exists():
        return f.read_bytes()
    found = raw.thumbnail(p)
    if found:
        data, flip = found
        img = Image.open(io.BytesIO(data))
        img.draft("RGB", (edge, edge))          # el JPEG de la cámara es de tamaño completo: se lee a 1/8
        if img.getexif().get(274, 1) != 1:
            img = ImageOps.exif_transpose(img)  # la cámara anotó la orientación en el JPEG
        elif flip in FLIP:
            img = img.transpose(FLIP[flip])     # si no, la que dice LibRaw
    else:
        img = Image.fromarray(develop.to_8bit(render_preview(p)))   # ya viene derecha
    img = img.convert("RGB")
    img.thumbnail((edge, edge))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    THUMBS.mkdir(parents=True, exist_ok=True)
    f.write_bytes(buf.getvalue())
    return buf.getvalue()
