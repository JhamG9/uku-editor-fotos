"""Abrir un RAW, verlo y exportarlo."""
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from uku import config
from uku.core import autofix, metadata, raw
from uku.core import settings as S
from uku.services import ai, export, photos, recipes, series, style

router = APIRouter(prefix="/api", tags=["fotos"])
NO_CACHE = {"Cache-Control": "no-store"}
CACHE = {"Cache-Control": "private, max-age=86400"}   # la URL lleva la clave del archivo: si cambia, cambia la URL


class PathBody(BaseModel):
    path: str
    settings: dict | None = None
    fix: dict | None = None


class RecipeBody(BaseModel):
    path: str
    settings: dict
    history: list | None = None
    index: int | None = None


def _photo(p: Path) -> dict:
    return {"path": str(p), "name": p.name, "key": photos.key(p), "day": photos.day(p),
            "status": recipes.status(recipes.load(p))}


@router.post("/choose")
def choose():
    """Abre el selector de archivos de macOS para elegir un RAW."""
    if sys.platform != "darwin":
        return JSONResponse({"error": "El selector de archivos solo está disponible en Mac"}, status_code=400)
    script = ['-e', 'activate',
              '-e', 'set f to choose file with prompt "Abre una foto RAW" of type {"public.camera-raw-image"}',
              '-e', 'POSIX path of f']
    r = subprocess.run(["osascript", *script], capture_output=True, text=True)
    if r.returncode != 0:
        return {"cancelled": True}
    return {"path": r.stdout.strip()}


@router.post("/open")
def open_photo(body: PathBody):
    """Abre un RAW (o el primero de una carpeta): devuelve la foto y los demás RAW de su carpeta
    (la tira de fotos), y prepara la vista previa."""
    p = photos.check(body.path, folder_ok=True)
    lin = photos.linear_preview(p)          # la primera vez revela el RAW; así ver la foto ya es rápido
    config.set_pref("last_photo", str(p))   # al volver a abrir Uku, se abre esta
    return {"photo": {**_photo(p), "preview": [lin.shape[1], lin.shape[0]]},
            "folder": str(p.parent), "photos": [_photo(f) for f in photos.folder(p)]}


@router.get("/folder")
def folder_list(path: str = Query(...)):
    """Las fotos de la carpeta de esta foto, con su día y su etiqueta (para refrescar la tira sin reabrirla)."""
    return {"photos": [_photo(f) for f in photos.folder(photos.check(path))]}


@router.get("/session")
def session():
    """La última foto abierta, para volver a donde quedó (como Lightroom). available=False si ya no está,
    por ejemplo porque el disco externo no está conectado."""
    last = config.prefs().get("last_photo")
    if not last:
        return {"last": None}
    p = Path(last)
    volume = p.parts[2] if len(p.parts) > 2 and p.parts[1] == "Volumes" else None
    return {"last": last, "name": p.name, "available": p.is_file(), "volume": volume}


@router.get("/schema")
def schema():
    """Los controles de Revelar: paneles, deslizadores, rangos y valores por defecto."""
    return S.schema()


@router.get("/recipe")
def get_recipe(path: str = Query(...)):
    return recipes.load(photos.check(path))


@router.post("/recipe")
def put_recipe(body: RecipeBody):
    p = photos.check(body.path)
    out = recipes.save(p, body.settings, body.history, body.index)
    style.note_edit(p)          # lo que corriges también enseña a Mi estilo (cuando dejas de tocar la foto)
    return out


@router.get("/linear")
def linear(path: str = Query(...)):
    """La vista previa lineal y sus guías, en float16, para revelar en vivo en la GPU."""
    p = photos.check(path)
    data, w, h = photos.linear_payload(p)
    fw, fh = raw.full_size(p)
    return Response(data, media_type="application/octet-stream",
                    headers={**CACHE, "X-Width": str(w), "X-Height": str(h), "X-Full": f"{fw},{fh}",
                             "Access-Control-Expose-Headers": "X-Width, X-Height, X-Full"})


@router.get("/info")
def info(path: str = Query(...)):
    """Cámara, lente, fecha y exposición de la foto (la información sobre la foto, tecla I)."""
    p = photos.check(path)
    fw, fh = raw.full_size(p)
    return {"name": p.name, "size": [fw, fh], **metadata.summary(metadata.read(p))}


@router.get("/detail")
def detail(path: str = Query(...), l: float = 0, t: float = 0, r: float = 1, b: float = 1):
    """Un pedazo de la foto a resolución completa (para el zoom), en el formato de /linear. X-Box: la caja
    entregada en 0-1 y el tamaño de la foto entera."""
    data, w, h, box = photos.detail_payload(photos.check(path), (l, t, r, b))
    return Response(data, media_type="application/octet-stream", headers={
        **NO_CACHE, "X-Width": str(w), "X-Height": str(h), "X-Box": ",".join(f"{v:.8g}" for v in box),
        "Access-Control-Expose-Headers": "X-Width, X-Height, X-Box"})


class RetouchBody(BaseModel):
    path: str
    prev: list = []
    retouch: list = []


@router.post("/retouch")
def retouch_patch(body: RetouchBody):
    """Pincel corrector: el pedazo de la vista previa que cambia de los trazos prev a retouch, ya corregido, en el
    formato de /linear. X-At: dónde va (x, y en píxeles de la vista previa). Sin cambios, vacío."""
    data, w, h, x, y = photos.retouch_patch(photos.check(body.path), body.prev, body.retouch)
    return Response(data, media_type="application/octet-stream", headers={
        **NO_CACHE, "X-Width": str(w), "X-Height": str(h), "X-At": f"{x},{y}",
        "Access-Control-Expose-Headers": "X-Width, X-Height, X-At"})


class SourceBody(BaseModel):
    path: str
    spot: dict
    before: list = []


@router.post("/retouch/source")
def retouch_source(body: SourceBody):
    """Corregir automático: de dónde copiar para un trazo nuevo (dx, dy en 0-1 de la foto)."""
    try:
        return photos.retouch_source(photos.check(body.path), body.spot, body.before)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@router.post("/retouch/ai")
def retouch_ai(body: SourceBody):
    """Quitar con IA: rellena un trazo nuevo con LaMa (tarda unos segundos; la primera vez carga el modelo)."""
    try:
        return photos.retouch_ai(photos.check(body.path), body.spot, body.before)
    except (ValueError, RuntimeError, FileNotFoundError) as e:
        return JSONResponse({"error": str(e)}, status_code=409)


@router.get("/ai")
def ai_status():
    """Si la IA está lista: PyTorch instalado y el modelo LaMa bajado (y cómo va si se está preparando)."""
    return ai.status()


@router.post("/ai/setup")
def ai_setup():
    """Prepara la IA: instala PyTorch y baja el modelo LaMa (206 MB) si faltan, en segundo plano."""
    return ai.setup()


@router.get("/preview")
def preview(path: str = Query(...), edge: int | None = None):
    """La vista previa con su receta guardada (para el navegador y las miniaturas)."""
    p = photos.check(path)
    return Response(photos.preview_jpeg(p, recipes.settings_of(p), edge=edge), media_type="image/jpeg", headers=NO_CACHE)


@router.post("/render")
def render(body: PathBody):
    """El revelado de referencia de la vista previa, en PNG (para comparar con la GPU)."""
    return Response(photos.preview_png(photos.check(body.path), body.settings), media_type="image/png", headers=NO_CACHE)


@router.post("/auto")
def auto(body: PathBody):
    """✦ Auto: ajustes para esta foto, con tu estilo si lo aprendiste y está activo (si no, por reglas)."""
    p = photos.check(body.path)
    return style.suggest(photos.linear_preview(p), p, body.fix)


@router.post("/straighten")
def straighten(body: PathBody):
    """El AUTO de Enderezar: el giro que endereza el horizonte (o None si la foto no tiene una línea clara)."""
    p = photos.check(body.path)
    return autofix.level(photos.linear_preview(p))


@router.get("/series")
def get_series(path: str = Query(...)):
    """Las fotos de la serie (tomadas seguidas) y si esta foto tiene una corrección para pasarles."""
    p = photos.check(path)
    return {"photos": [f.name for f in series.of(p)], "correction": series.correction(p) is not None}


@router.post("/series/apply")
def apply_series(body: PathBody):
    """Pasa la corrección de esta foto (lo que cambiaste después de ✦ Auto) a las otras de su serie."""
    def auto(f: Path):
        part = style.suggest(photos.linear_preview(f), f)
        return style.merge(S.defaults(), part), "✦ Mi estilo" if part.get("style") else "✦ Auto"
    return series.apply(photos.check(body.path), auto)


@router.get("/histogram")
def histogram(path: str = Query(...)):
    p = photos.check(path)
    return photos.histogram(p, recipes.settings_of(p))


@router.get("/thumb")
def thumb(path: str = Query(...)):
    return Response(photos.thumbnail(photos.check(path)), media_type="image/jpeg", headers=CACHE)


@router.post("/export")
def export_photo(body: PathBody):
    """Exporta a JPEG a resolución completa, en la carpeta Exportados, con los ajustes que vengan o la receta."""
    p = photos.check(body.path)
    return export.export_jpeg(p, body.settings if body.settings is not None else recipes.settings_of(p))


@router.post("/reveal")
def reveal(body: PathBody):
    """Muestra un archivo exportado en el Finder."""
    p = Path(body.path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    subprocess.run(["open", "-R", str(p)], check=False)
    return {"ok": True}
