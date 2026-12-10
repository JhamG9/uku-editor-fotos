"""Subir fotos a Uku, las tandas y el espacio en disco (como Subir y Liberar espacio en Kanu)."""
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from uku import config
from uku.core import raw
from uku.services import disk, photos, uploads

router = APIRouter(prefix="/api", tags=["biblioteca"])


class UploadBody(BaseModel):
    paths: list[str]
    tanda: str | None = None


class FreeBody(BaseModel):
    keep: list[str] = []          # rutas de las fotos en uso: su caché no se borra


def _osascript(lines: list[str]):
    if sys.platform != "darwin":
        return None
    args = [a for line in lines for a in ("-e", line)]
    r = subprocess.run(["osascript", *args], capture_output=True, text=True)
    return [x for x in r.stdout.strip().split("\n") if x] if r.returncode == 0 else []


@router.post("/choose-upload")
def choose_upload(kind: str = "files"):
    """Selector de macOS para subir: varias fotos RAW (kind=files) o una carpeta o tarjeta (kind=folder)."""
    if kind == "folder":
        lines = ['activate', 'set f to choose folder with prompt "Elige la carpeta o la tarjeta con las fotos"',
                 'POSIX path of f']
    else:
        lines = ['activate',
                 'set fs to choose file with prompt "Elige las fotos RAW para subir a Uku" of type '
                 '{"public.camera-raw-image"} with multiple selections allowed',
                 'set out to ""', 'repeat with f in fs', 'set out to out & POSIX path of f & linefeed', 'end repeat',
                 'out']
    paths = _osascript(lines)
    if paths is None:
        return JSONResponse({"error": "El selector solo está disponible en Mac"}, status_code=400)
    return {"paths": paths, "cancelled": not paths}


@router.get("/cards")
def cards():
    """Tarjetas de memoria conectadas (discos con carpeta DCIM) y cuántas fotos RAW tienen."""
    out = []
    for v in Path("/Volumes").iterdir() if Path("/Volumes").exists() else []:
        dcim = v / "DCIM"
        if dcim.is_dir():
            files, videos = uploads.collect([str(dcim)])
            out.append({"name": v.name, "path": str(dcim), "count": len(files), "videos": videos,
                        "bytes": sum(f.stat().st_size for f in files)})
    return {"cards": out}


@router.post("/upload/plan")
def upload_plan(body: UploadBody):
    return uploads.plan(body.paths, body.tanda)


@router.post("/upload")
def upload(body: UploadBody):
    return uploads.uploader.start(body.paths, body.tanda)


@router.get("/upload")
def upload_status():
    return uploads.uploader.state


@router.post("/upload/cancel")
def upload_cancel():
    uploads.uploader.cancel()
    return uploads.uploader.state


@router.get("/tandas")
def tandas():
    return {"folder": str(config.FOTOS), "tandas": uploads.tandas()}


@router.get("/space")
def space():
    return disk.usage()


@router.post("/space/free")
def space_free(body: FreeBody):
    """Liberar espacio: borra la caché que se puede regenerar, menos la de las fotos en uso."""
    keep = {photos.key(Path(p)) for p in body.keep if Path(p).is_file() and raw.is_raw(Path(p))}
    freed = disk.reclaim(keep)
    return {"freed": freed, **disk.usage()}


@router.post("/show-folder")
def show_folder():
    """Abre la carpeta de Uku en el Finder."""
    subprocess.run(["open", str(config.DATA)], check=False)
    return {"ok": True}
