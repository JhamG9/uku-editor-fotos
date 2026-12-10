"""Exportación a resolución completa: el revelado de verdad, con las mismas fórmulas de core/develop.py."""
import time
from pathlib import Path

from PIL import Image, ImageCms

from uku import config
from uku.core import develop, metadata, raw, retouch
from uku.services import ai  # noqa: F401  (Quitar con IA: conecta el relleno a retouch)

SRGB_ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def out_path(src: Path, folder: Path, ext: str = ".jpg") -> Path:
    """Nombre libre en la carpeta de exportación: DSC0001.jpg, DSC0001-2.jpg…; nunca pisa un archivo."""
    out = folder / f"{src.stem}{ext}"
    n = 2
    while out.exists():
        out = folder / f"{src.stem}-{n}{ext}"
        n += 1
    return out


def export_jpeg(src: Path, settings: dict | None = None, folder: Path | None = None, quality: int = 92) -> dict:
    t = time.time()
    folder = folder or config.EXPORT
    folder.mkdir(parents=True, exist_ok=True)
    lin = retouch.apply(raw.decode(src), retouch.normalize((settings or {}).get("retouch")), copy=False)
    img = develop.develop(lin, settings)                   # guías a resolución completa: se ve igual que en vivo
    out = out_path(src, folder)
    tmp = out.with_name(out.name + ".parcial")
    h, w = img.shape[:2]
    ex = metadata.exif(metadata.read(src), w, h)        # fecha, cámara, lente y GPS del RAW
    Image.fromarray(develop.to_8bit(img)).save(tmp, "JPEG", quality=quality, subsampling=0, optimize=True,
                                               exif=ex.tobytes(), icc_profile=SRGB_ICC)
    tmp.replace(out)
    return {"out": str(out), "width": img.shape[1], "height": img.shape[0], "seconds": round(time.time() - t, 2)}
