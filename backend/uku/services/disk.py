"""Espacio en disco, como en Kanu: cuánto hay libre, cuánto ocupa Uku y liberar lo que se puede regenerar.

«Liberar espacio» borra solo la caché (vistas previas y miniaturas): se vuelve a generar sola cuando hace
falta. Nunca toca las fotos subidas, las recetas ni los exportados.
"""
import shutil
from pathlib import Path

from uku import config

GB = 1024 ** 3


def free(path: Path | None = None) -> int:
    p = Path(path or config.DATA)
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free


def size(folder: Path) -> int:
    if not folder.exists():
        return 0
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


def usage() -> dict:
    return {"free": free(), "margin": config.MARGIN, "folder": str(config.DATA),
            "fotos": size(config.FOTOS), "cache": size(config.CACHE), "exports": size(config.EXPORT)}


def reclaim(keep: set[str] = frozenset()) -> int:
    """Borra las vistas previas y miniaturas guardadas, menos las de las fotos en uso (keep: sus claves).
    Devuelve los bytes liberados."""
    freed = 0
    for sub in ("previews", "thumbs"):
        for f in (config.CACHE / sub).glob("*"):
            if not f.is_file() or f.name.split(".")[0].split("-")[0] in keep:
                continue
            try:
                sz = f.stat().st_size
                f.unlink()
                freed += sz
            except OSError:
                pass
    return freed
