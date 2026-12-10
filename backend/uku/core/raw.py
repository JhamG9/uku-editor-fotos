"""Lectura del RAW con LibRaw (rawpy): siempre a RGB lineal Rec.2020 en float32, con el balance de la cámara.

Lineal quiere decir sin curva de la cámara ni gamma: 1.0 es el blanco del sensor. Todas las fórmulas
de core/develop.py trabajan sobre esto, y los shaders de la interfaz harán lo mismo.
"""
from pathlib import Path

import numpy as np
import rawpy
from PIL import Image

RAW_EXT = {".arw", ".cr2", ".cr3", ".nef", ".nrw", ".raf", ".dng", ".orf", ".rw2", ".pef", ".srw", ".3fr", ".iiq"}
PREVIEW_EDGE = 2560          # lado mayor de la vista previa con la que se edita en vivo


class RawUnsupported(Exception):
    """LibRaw no sabe leer este archivo (cámara demasiado nueva o archivo dañado)."""


def is_raw(path: Path) -> bool:
    return path.suffix.lower() in RAW_EXT and not path.name.startswith("._")


def _open(path: Path):
    try:
        return rawpy.imread(str(path))
    except (rawpy.LibRawFileUnsupportedError, rawpy.LibRawIOError) as e:
        raise RawUnsupported(
            f"LibRaw {'.'.join(map(str, rawpy.libraw_version))} no puede leer {path.name}. "
            "Si es de una cámara reciente, compila rawpy con LibRaw nuevo: tools/rawpy/compilar.sh") from e


def decode(path: Path, half: bool = False) -> np.ndarray:
    """RAW → RGB lineal Rec.2020, float32 (alto, ancho, 3). half=True: mitad de resolución, 4 veces más rápido.

    Con margen en las luces: el balance de la cámara multiplica el rojo y el azul (hasta ×2,4) y, si LibRaw
    recorta después de eso, un cielo que el sensor sí guardó sale blanco plano o rosado. Se pide sin recortar
    (Blend: lo que el sensor de verdad saturó lo funde a neutro) y se vuelve al brillo de siempre en float,
    así que lo más claro puede pasar de 1 y las altas luces lo recuperan, como en Lightroom."""
    with _open(path) as raw:
        wb = np.array(raw.camera_whitebalance[:3], dtype=np.float64)
        if not (wb > 0).all():
            wb = np.array(raw.daylight_whitebalance[:3], dtype=np.float64)
        gain = float(wb.max() / wb.min()) if (wb > 0).all() else 1.0
        rgb = raw.postprocess(
            output_color=rawpy.ColorSpace.Rec2020, gamma=(1, 1), no_auto_bright=True, output_bps=16,
            use_camera_wb=True, half_size=half, highlight_mode=rawpy.HighlightMode.Blend,
            demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
        )
    return rebuild_highlights(rgb.astype(np.float32) * np.float32(gain / 65535.0))


def rebuild_highlights(rgb: np.ndarray) -> np.ndarray:
    """Donde el sensor saturó el verde, el rojo y el azul siguen contando y el cielo sale rosado. Algunas
    cámaras (las Sony con RAW comprimido) lo llenan antes del nivel de blanco que declaran, así que LibRaw no se
    entera: el verde se queda en ~0,85-0,95. La firma: verde alto y rojo y azul tan altos o más que él (una hoja
    verde no la tiene). Ahí el píxel se lleva a un gris con el brillo de su canal mayor: el detalle de las nubes
    queda (lo dan el rojo y el azul) y el color es neutro, como reconstruye Lightroom."""
    r, g, b = rgb[..., 0:1], rgb[..., 1:2], rgb[..., 2:3]
    t = np.clip((g - 0.75) / 0.15, 0.0, 1.0) * np.clip((np.minimum(r, b) / np.maximum(g, 1e-6) - 0.8) / 0.15, 0.0, 1.0)
    t = t * t * (3 - 2 * t)
    m = rgb.max(-1, keepdims=True)
    return (rgb + (m - rgb) * t).astype(np.float32)


def resize(img: np.ndarray, long_edge: int) -> np.ndarray:
    """Achica una imagen float (alto, ancho, 3) para que su lado mayor sea long_edge. Si ya es menor, no la toca."""
    h, w = img.shape[:2]
    scale = long_edge / max(h, w)
    if scale >= 1:
        return img
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    chans = [np.asarray(Image.fromarray(np.ascontiguousarray(img[..., c])).resize(size, Image.Resampling.LANCZOS))
             for c in range(3)]
    return np.clip(np.stack(chans, axis=-1), 0, None)


def preview(path: Path, long_edge: int = PREVIEW_EDGE, full: np.ndarray | None = None) -> np.ndarray:
    """Vista previa lineal para editar en vivo: el RAW revelado entero (con todo su detalle, no a media
    resolución, que junta 4 píxeles en uno y ablanda los bordes) y luego achicado a long_edge con Lanczos."""
    return resize(decode(path) if full is None else full, long_edge)


def full_size(path: Path) -> tuple[int, int]:
    """(ancho, alto) del RAW revelado entero, sin revelarlo (lo que da decode, ya derecho)."""
    with _open(path) as raw:
        z = raw.sizes
        return (z.height, z.width) if z.flip in (5, 6) else (z.width, z.height)


def thumbnail(path: Path) -> tuple[bytes, int] | None:
    """El JPEG que la cámara guarda dentro del RAW (para la tira de fotos) y la orientación de la foto
    según LibRaw (0 normal, 3 de cabeza, 5 girada a la izquierda, 6 a la derecha). None si no trae."""
    try:
        with _open(path) as raw:
            th = raw.extract_thumb()
            flip = raw.sizes.flip
    except (RawUnsupported, rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError):
        return None
    return (th.data, flip) if th.format == rawpy.ThumbFormat.JPEG else None
