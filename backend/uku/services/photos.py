"""Fotos abiertas: la carpeta de un RAW, la caché de vistas previas y las miniaturas.

La vista previa lineal se guarda en .cache/previews como float16 (unos 26 MB por foto de 33 MP; no se comprime
porque el ruido del sensor no deja), con una clave que cambia si cambia el RAW. La caché tiene un tope
(config.CACHE_LIMIT): al pasarlo se borran las vistas previas usadas hace más tiempo. El RAW nunca se toca.
"""
import hashlib
import io
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from uku import config
from uku.core import develop, raw, retouch
from uku.services import ai  # noqa: F401  (Quitar con IA: conecta el relleno a retouch)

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
    full = retouched_full(p, current_spots(p))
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
    lin, g = retouched_preview(p, retouch.normalize((settings or {}).get("retouch")))
    return develop.render(lin, g, settings)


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


# ---------- pincel corrector ----------
# La interfaz revela en la GPU la vista previa lineal: con trazos del pincel corrector se le manda solo el pedazo
# que cambió (lineal y guías), ya corregido. Aquí se guardan la vista previa y la foto entera con los trazos de
# ahora; un trazo nuevo al final solo corrige lo suyo, sin rehacer los anteriores.

_RT: dict[str, tuple[list, np.ndarray, np.ndarray]] = {}       # foto → (trazos, lineal, guías) de la vista previa
_RT_FULL: dict[str, tuple[list, np.ndarray]] = {}              # foto → (trazos, lineal a resolución completa)
_SPOTS: dict[str, list] = {}                                   # los trazos que se ven ahora (para el zoom)
_RT_LOCK = threading.RLock()                                   # las cachés se corrigen en el lugar


def _same_start(a: list, b: list) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _limit(cache: dict, k: str, n: int) -> None:
    cache.pop(k, None)
    while len(cache) >= n:
        cache.pop(next(iter(cache)))


def guide_pad(edge: int) -> int:
    """Hasta dónde llega el cambio de un píxel en las guías (el desenfoque más grande)."""
    return int(np.ceil(3 * max(develop.SIGMAS) * edge / develop.REF_EDGE)) + 4


def _union(boxes: list[tuple[int, int, int, int]], pad: int, W: int, H: int):
    if not boxes:
        return None
    x0, y0 = min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad
    x1, y1 = max(b[2] for b in boxes) + pad, max(b[3] for b in boxes) + pad
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def _refresh_guides(lin: np.ndarray, g: np.ndarray, boxes: list) -> None:
    """Rehace las guías donde cambió la foto (cada caja con su margen), igual que preview_guides."""
    H, W = lin.shape[:2]
    pad = guide_pad(max(H, W))
    for b in boxes:
        inner = _union([b], pad, W, H)
        outer = _union([b], 2 * pad, W, H)
        if not inner or not outer:
            continue
        G = develop.guides(lin[outer[1]:outer[3], outer[0]:outer[2]], edge=max(H, W))
        G = G.astype(np.float16).astype(np.float32)
        g[inner[1]:inner[3], inner[0]:inner[2]] = G[inner[1] - outer[1]:inner[3] - outer[1],
                                                     inner[0] - outer[0]:inner[2] - outer[0]]


def retouched_preview(p: Path, spots: list) -> tuple[np.ndarray, np.ndarray]:
    """La vista previa lineal y sus guías con los trazos del pincel corrector."""
    with _RT_LOCK:
        return _retouched_preview(p, spots)


def _retouched_preview(p: Path, spots: list) -> tuple[np.ndarray, np.ndarray]:
    if not spots:
        return linear_preview(p), preview_guides(p)
    k = key(p)
    old = _RT.get(k)
    if old and old[0] == spots:
        return old[1], old[2]
    H, W = linear_preview(p).shape[:2]
    if old and _same_start(old[0], spots) == len(old[0]):
        lin, g, changed = old[1], old[2], spots[len(old[0]):]               # solo los trazos nuevos
        retouch.apply(lin, changed, copy=False)
    else:
        n = _same_start(old[0], spots) if old else 0
        lin = retouch.apply(linear_preview(p), spots)
        g = old[2] if old else preview_guides(p).copy()
        changed = (old[0][n:] if old else []) + spots[n:]
    _refresh_guides(lin, g, [retouch.box(sp, W, H) for sp in changed])
    _limit(_RT, k, 2)
    _RT[k] = (list(spots), lin, g)
    return lin, g


def retouched_full(p: Path, spots: list) -> np.ndarray:
    """La foto entera (float16) con los trazos: para el zoom."""
    with _RT_LOCK:
        return _retouched_full(p, spots)


def _retouched_full(p: Path, spots: list) -> np.ndarray:
    if not spots:
        return full_linear(p)
    k = key(p)
    old = _RT_FULL.get(k)
    if old and old[0] == spots:
        return old[1]
    if old and _same_start(old[0], spots) == len(old[0]):
        arr = retouch.apply(old[1], spots[len(old[0]):], copy=False)
    else:
        arr = retouch.apply(full_linear(p), spots)
    _limit(_RT_FULL, k, 1)
    _RT_FULL[k] = (list(spots), arr)
    return arr


def current_spots(p: Path) -> list:
    k = key(p)
    if k not in _SPOTS:
        from uku.services import recipes
        _SPOTS[k] = recipes.settings_of(p).get("retouch") or []
    return _SPOTS[k]


def retouch_patch(p: Path, prev, spots) -> tuple[bytes, int, int, int, int]:
    """El pedazo de la vista previa (formato de linear_payload) que cambia al pasar de los trazos prev a spots,
    ya corregido, y dónde va (x0, y0 en píxeles de la vista previa). Sin cambios: w = h = 0."""
    prev, spots = retouch.normalize(prev), retouch.normalize(spots)
    _SPOTS[key(p)] = spots
    lin, g = retouched_preview(p, spots)
    H, W = lin.shape[:2]
    n = _same_start(prev, spots)
    b = _union([retouch.box(sp, W, H) for sp in prev[n:] + spots[n:]], guide_pad(max(H, W)), W, H)
    if not b:
        return b"", 0, 0, 0, 0
    x0, y0, x1, y1 = b
    a = np.concatenate([lin[y0:y1, x0:x1], g[y0:y1, x0:x1, :1]], -1).astype(np.float16)
    c = g[y0:y1, x0:x1, 1:].astype(np.float16)
    return a.tobytes() + c.tobytes(), x1 - x0, y1 - y0, x0, y0


def retouch_source(p: Path, spot: dict, before) -> dict:
    """Corregir automático: de dónde copiar para este trazo (sobre la foto con los trazos anteriores)."""
    sp = retouch.normalize([spot])
    if not sp:
        raise ValueError("Trazo vacío")
    lin, _ = retouched_preview(p, retouch.normalize(before))
    dx, dy = retouch.find_source(lin, sp[0])
    return {"dx": round(dx, 6), "dy": round(dy, 6)}


def retouch_ai(p: Path, spot: dict, before) -> dict:
    """Quitar con IA: calcula el relleno del trazo nuevo (sobre la foto con los trazos anteriores)."""
    import time as _t
    sp = retouch.normalize([{**spot, "mode": "ai"}])
    if not sp:
        raise ValueError("Trazo vacío")
    t = _t.time()
    lin, _ = retouched_preview(p, retouch.normalize(before))
    ai.prepare(lin, sp[0])
    return {"seconds": round(_t.time() - t, 2)}
