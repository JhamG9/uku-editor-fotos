"""Subir fotos a Uku, como «Subir» en Kanu: se copian a Fotos/<tanda>/ en la Mac y se trabaja sobre esa copia.

Cada foto se copia a un .parcial mientras se calcula su huella (BLAKE2), luego se vuelve a leer la copia y se
compara: solo si coinciden queda con su nombre. Así, al terminar, se sabe que la tarjeta se puede formatear.
Una foto que ya está en la tanda (mismo nombre y tamaño) no se sube dos veces.
"""
import hashlib
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from uku import config
from uku.core import raw
from uku.services import disk, recipes

VIDEO_EXT = {".mp4", ".mov", ".mts", ".m2ts", ".mxf", ".avi"}
CHUNK = 8 * 1024 * 1024


def _hidden(p: Path) -> bool:
    return any(part.startswith(".") for part in p.parts)


def collect(paths: list[str]) -> tuple[list[Path], int]:
    """Los RAW de lo que se soltó o eligió (archivos o carpetas, con subcarpetas) y cuántos videos había."""
    found, videos = [], 0
    for x in paths:
        p = Path(x).expanduser()
        items = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file() and not _hidden(f.relative_to(p)))
        for f in items:
            if raw.is_raw(f):
                found.append(f)
            elif f.suffix.lower() in VIDEO_EXT:
                videos += 1
    seen, out = set(), []
    for f in found:                          # sin repetidos si se soltó una carpeta y un archivo de adentro
        if f.resolve() not in seen:
            seen.add(f.resolve())
            out.append(f)
    return out, videos


def card_name(files: list[Path]) -> str | None:
    """Nombre de la tarjeta (/Volumes/<nombre>/DCIM/…) si las fotos vienen de una."""
    for f in files:
        parts = f.parts
        if len(parts) > 3 and parts[1] == "Volumes" and "DCIM" in parts:
            return parts[2]
    return None


def default_tanda(files: list[Path]) -> str:
    """Nombre de la tanda por defecto: la fecha de la primera foto (la cámara la deja en el archivo)."""
    when = min((f.stat().st_mtime for f in files), default=time.time())
    return datetime.fromtimestamp(when).strftime("%Y-%m-%d")


def safe_tanda(name: str) -> str:
    name = re.sub(r'[/\\:*?"<>|]', "-", (name or "").strip()).strip(". ")
    return name[:80] or datetime.now().strftime("%Y-%m-%d")


def inside_fotos(p: Path) -> bool:
    try:
        p.resolve().relative_to(config.FOTOS.resolve())
        return True
    except ValueError:
        return False


def plan(paths: list[str], tanda: str | None = None) -> dict:
    files, videos = collect(paths)
    tanda = safe_tanda(tanda) if tanda else default_tanda(files)
    dest = config.FOTOS / tanda
    already = [f for f in files if (dest / f.name).is_file() and (dest / f.name).stat().st_size == f.stat().st_size]
    total = sum(f.stat().st_size for f in files)
    new = total - sum(f.stat().st_size for f in already)
    fr = disk.free(config.FOTOS)
    return {"tanda": tanda, "folder": str(dest), "count": len(files), "bytes": total, "already": len(already),
            "new_bytes": new, "free": fr, "margin": config.MARGIN, "ok": fr - new >= config.MARGIN,
            "card": card_name(files), "videos": videos,
            "inside": bool(files) and all(inside_fotos(f) for f in files),
            "first": str(files[0]) if files else None}


def _hash(path: Path) -> str:
    h = hashlib.blake2b(digest_size=32)
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def copy_verified(src: Path, dest: Path) -> None:
    """Copia src a dest pasando por dest.parcial y comprueba que la copia en disco sea idéntica."""
    tmp = dest.with_name(dest.name + ".parcial")
    h = hashlib.blake2b(digest_size=32)
    with open(src, "rb") as fi, open(tmp, "wb") as fo:
        while chunk := fi.read(CHUNK):
            h.update(chunk)
            fo.write(chunk)
        fo.flush()
        os.fsync(fo.fileno())
    if _hash(tmp) != h.hexdigest():
        tmp.unlink(missing_ok=True)
        raise OSError(f"La copia de {src.name} no coincide con el original")
    os.utime(tmp, (src.stat().st_atime, src.stat().st_mtime))   # conserva la fecha de la foto
    tmp.replace(dest)


def _target(dest_dir: Path, src: Path) -> Path | None:
    """Dónde queda la foto. None si ya está (mismo nombre y tamaño). Si hay otra con ese nombre: DSC0001_2.ARW."""
    t = dest_dir / src.name
    if t.is_file() and t.stat().st_size == src.stat().st_size:
        return None
    i = 2
    while t.exists():
        t = dest_dir / f"{src.stem}_{i}{src.suffix}"
        i += 1
    return t


class Uploader:
    """Una subida a la vez, en segundo plano. state se lee desde la API para la barra de progreso."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"status": "inactivo"}
        self._cancel = False

    def busy(self) -> bool:
        return self.state.get("status") == "subiendo"

    def start(self, paths: list[str], tanda: str | None = None, wait: bool = False) -> dict:
        with self.lock:
            if self.busy():
                raise ValueError("Ya hay una subida en curso")
            p = plan(paths, tanda)
            if not p["count"]:
                raise ValueError("No hay fotos RAW en lo que elegiste")
            if not p["ok"]:
                raise ValueError(f"No hay espacio: faltan {(p['new_bytes'] + p['margin'] - p['free']) / disk.GB:.1f} GB. "
                                 "Usa «Liberar espacio» o borra exportados que ya no necesites.")
            self._cancel = False
            self.state = {"status": "subiendo", **p, "done": 0, "copied": 0, "skipped": 0, "bytes_done": 0,
                          "current": None, "errors": [], "first_dest": None, "started": time.time()}
        t = threading.Thread(target=self._run, args=(paths, p["tanda"]), daemon=True)
        t.start()
        if wait:
            t.join()
        return self.state

    def cancel(self) -> None:
        self._cancel = True

    def _run(self, paths: list[str], tanda: str) -> None:
        st = self.state
        files, _ = collect(paths)
        dest_dir = config.FOTOS / tanda
        dest_dir.mkdir(parents=True, exist_ok=True)
        for src in files:
            if self._cancel:
                st["status"] = "cancelado"
                return
            st["current"] = src.name
            try:
                t = _target(dest_dir, src)
                if t is None:
                    st["skipped"] += 1
                    t = dest_dir / src.name
                else:
                    if disk.free(dest_dir) - src.stat().st_size < config.MARGIN:
                        raise OSError("Se acabó el espacio en la Mac")
                    copy_verified(src, t)
                    st["copied"] += 1
                st["first_dest"] = st["first_dest"] or str(t)
            except OSError as e:
                st["errors"].append({"name": src.name, "error": str(e)})
                if "espacio" in str(e):
                    break
            st["done"] += 1
            st["bytes_done"] += src.stat().st_size
        st["current"] = None
        st["seconds"] = round(time.time() - st["started"], 1)
        st["status"] = "listo" if not st["errors"] and st["done"] == st["count"] else "con errores"
        # la tarjeta se puede formatear solo si todo quedó copiado y verificado
        st["safe_to_format"] = bool(st["card"]) and st["status"] == "listo"


def tandas() -> list[dict]:
    """Las tandas subidas (carpetas de Fotos/), la más nueva primero."""
    out = []
    for d in config.FOTOS.iterdir() if config.FOTOS.exists() else []:
        if not d.is_dir() or d.name.startswith("."):
            continue
        files = sorted((f for f in d.iterdir() if f.is_file() and raw.is_raw(f)), key=lambda f: f.name.lower())
        if files:
            st = {"pendiente": 0, "auto": 0, "manual": 0}
            for f in files:
                st[recipes.status(recipes.load(f))] += 1
            out.append({"name": d.name, "count": len(files), "bytes": sum(f.stat().st_size for f in files),
                        "first": str(files[0]), "folder": str(d), "mtime": max(f.stat().st_mtime for f in files),
                        "status": st})
    return sorted(out, key=lambda t: t["mtime"], reverse=True)


uploader = Uploader()
