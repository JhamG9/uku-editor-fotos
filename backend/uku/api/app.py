"""Aplicación FastAPI de Uku: la API del motor y la interfaz compilada (apps/ui/dist)."""
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from uku import __version__, config
from uku.core.raw import RawUnsupported

from .routes import library, photos, style

FALTA_UI = """<!doctype html><meta charset="utf-8"><title>Uku</title>
<body style="background:#111214;color:#e9e9ec;font:14px -apple-system,sans-serif;padding:40px">
<h2>Falta compilar la interfaz</h2>
<p>Corre <code>tools/app/build.sh</code>, o <code>cd apps/ui &amp;&amp; npm install &amp;&amp; npm run build</code>.</p>
<p>Para trabajar en la interfaz con recarga en vivo: <code>cd apps/ui &amp;&amp; npm run dev</code>.</p>"""


def create_app() -> FastAPI:
    app = FastAPI(title="Uku", version=__version__,
                  description="Motor de Uku: revelado RAW, ajustes, pinceles, máscaras y exportación.")

    # la interfaz espera {"error": "..."} en cualquier fallo
    @app.exception_handler(FileNotFoundError)
    async def not_found(_: Request, e: FileNotFoundError):
        return JSONResponse({"error": f"no encontrado: {e}"}, status_code=404)

    @app.exception_handler(RawUnsupported)
    async def unsupported(_: Request, e: RawUnsupported):
        return JSONResponse({"error": str(e)}, status_code=415)

    @app.exception_handler(ValueError)
    async def bad_value(_: Request, e: ValueError):
        return JSONResponse({"error": str(e)}, status_code=400)

    @app.exception_handler(Exception)
    async def failed(_: Request, e: Exception):
        return JSONResponse({"error": str(e)}, status_code=500)

    @app.get("/api/health", tags=["sistema"])
    def health():
        return {"ok": True, "version": __version__}

    app.include_router(photos.router)
    app.include_router(style.router)
    app.include_router(library.router)

    index = config.UI / "index.html"
    if (config.UI / "assets").is_dir():
        # Vite pone un hash en el nombre de cada archivo, así que se pueden guardar en caché sin miedo
        app.mount("/assets", StaticFiles(directory=config.UI / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def home():
        if not index.exists():
            return HTMLResponse(FALTA_UI, headers={"Cache-Control": "no-store"})
        # index.html nunca se guarda: tras actualizar Uku la ventana no se queda con la interfaz vieja
        return FileResponse(index, headers={"Cache-Control": "no-store"})

    @app.get("/{name}", include_in_schema=False)
    def public_file(name: str):
        # archivos de apps/ui/public (ícono, etc.), copiados tal cual a dist/
        f = config.UI / name
        if name.startswith((".", "api")) or not f.is_file():
            raise FileNotFoundError(name)
        return FileResponse(f)

    return app


app = create_app()
