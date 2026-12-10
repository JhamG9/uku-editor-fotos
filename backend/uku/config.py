"""Rutas de Uku, en un solo lugar.

UKU_DATA: carpeta de datos del usuario. En desarrollo es la raíz del repositorio; la app instalada la pone en
~/Pictures/Uku. Todo vive en la Mac, como en Kanu: las fotos subidas (Fotos/), los exportados, la caché y las
preferencias.
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]                # raíz del repositorio (o Resources/uku en la app)
DATA = Path(os.environ.get("UKU_DATA", ROOT)).expanduser()
FOTOS = DATA / "Fotos"                                     # las fotos subidas, una carpeta por tanda
CACHE = DATA / ".cache"                                    # vistas previas y miniaturas, regenerables
MODELS = Path(os.environ.get("UKU_MODELS", DATA / "Modelos")).expanduser()   # modelos de IA (se bajan al usarlos)
EXPORT = DATA / "Exportados"                               # JPEG exportados
PREFS = DATA / "preferencias.json"                         # preferencias y la última foto abierta
CACHE_LIMIT = int(os.environ.get("UKU_CACHE_GB", "2")) * 1024**3   # tope de las vistas previas guardadas
UI = ROOT / "apps" / "ui" / "dist"                         # interfaz compilada por Vite

MARGIN = int(float(os.environ.get("UKU_MIN_FREE_GB", "15")) * 1024**3)   # siempre libre para el sistema

for d in (DATA, FOTOS, CACHE):
    d.mkdir(parents=True, exist_ok=True)


def prefs() -> dict:
    try:
        return json.loads(PREFS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_pref(key: str, value) -> None:
    p = prefs()
    if value is None:
        p.pop(key, None)
    else:
        p[key] = value
    tmp = PREFS.with_suffix(".tmp")
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PREFS)
