"""Mi estilo: subir pares RAW + JPG final, aprender cómo editas y aplicarlo con ✦ Auto."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from uku.services import style

from .library import _osascript

router = APIRouter(prefix="/api/style", tags=["mi estilo"])


class PathsBody(BaseModel):
    paths: list[str]


class ConfigBody(BaseModel):
    enabled: bool


class DeleteBody(BaseModel):
    name: str | None = None
    all: bool = False


class ApplyBody(BaseModel):
    folder: str
    overwrite: bool = False
    fix: dict | None = None


@router.get("")
def status():
    return style.status()


@router.post("/choose")
def choose(kind: str = "files"):
    """Selector de macOS: tus RAW y tus finales juntos (kind=files), o una carpeta con los dos (kind=folder)."""
    if kind == "folder":
        lines = ['activate', 'set f to choose folder with prompt "Elige la carpeta con tus RAW y tus JPG finales"',
                 'POSIX path of f']
    else:
        lines = ['activate',
                 'set fs to choose file with prompt "Elige tus RAW y sus JPG finales (pueden ir juntos)" of type '
                 '{"public.camera-raw-image", "public.jpeg", "public.tiff", "public.png", "public.heic"} '
                 'with multiple selections allowed',
                 'set out to ""', 'repeat with f in fs', 'set out to out & POSIX path of f & linefeed', 'end repeat',
                 'out']
    paths = _osascript(lines)
    if paths is None:
        return JSONResponse({"error": "El selector solo está disponible en Mac"}, status_code=400)
    if not paths:
        return {"cancelled": True, **style.status()}
    return style.add(paths)


@router.post("/add")
def add(body: PathsBody):
    return style.add(body.paths)


@router.post("/learn")
def learn():
    if not style.learn():
        return JSONResponse({"error": "Uku ya está trabajando en tu estilo; espera a que termine"}, status_code=409)
    return style.status()


@router.post("/config")
def set_config(body: ConfigBody):
    return style.set_config(body.enabled)


@router.post("/delete")
def delete(body: DeleteBody):
    if body.all:
        return style.delete(None)
    if not body.name:
        return JSONResponse({"error": "falta qué borrar"}, status_code=400)
    return style.delete(body.name)


@router.post("/apply")
def apply(body: ApplyBody):
    """✦ Auto (color con tu estilo, ruido y enderezar, según fix) a las fotos de una tanda. Sin overwrite no toca
    las que moviste a mano."""
    if not style.apply_folder(body.folder, body.overwrite, body.fix):
        return JSONResponse({"error": "Uku ya está trabajando en tu estilo; espera a que termine"}, status_code=409)
    return style.status()
