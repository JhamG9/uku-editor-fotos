"""Recetas: los ajustes de una foto y su historial, en un archivo junto al RAW (DSC0001.uku.json).

El RAW nunca se toca. Si la carpeta del RAW no deja escribir (una tarjeta protegida, un disco de solo
lectura), la receta se guarda en la carpeta de Uku, en .recetas/, con un nombre sacado de la ruta.
"""
import hashlib
import json
import time
from pathlib import Path

from uku import config
from uku.core import settings as S

FALLBACK = config.DATA / ".recetas"
VERSION = 1
MAX_HISTORY = 200


def sidecar(raw: Path) -> Path:
    return raw.with_name(raw.stem + ".uku.json")


def _fallback(raw: Path) -> Path:
    return FALLBACK / (hashlib.sha1(str(raw.resolve()).encode()).hexdigest()[:20] + ".uku.json")


def where(raw: Path) -> Path | None:
    """La receta de la foto; si hay dos (junto a la foto y de respaldo), la más reciente."""
    found = [f for f in (sidecar(raw), _fallback(raw)) if f.is_file()]
    return max(found, key=lambda f: f.stat().st_mtime_ns) if found else None


def load(raw: Path) -> dict:
    """{"settings": ajustes completos, "history": [{"label", "settings"}…], "index": paso actual}."""
    f = where(raw)
    data = {}
    if f:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    history = [{"label": str(h.get("label", "")), "settings": S.normalize(h.get("settings"))}
               for h in data.get("history") or [] if isinstance(h, dict)]
    settings = S.normalize(data.get("settings"))
    if not history:
        history = [{"label": "Importar", "settings": S.defaults()}]
    index = data.get("index", len(history) - 1)
    index = index if isinstance(index, int) and 0 <= index < len(history) else len(history) - 1
    return {"settings": settings, "history": history, "index": index, "edited": settings != S.defaults()}


def save(raw: Path, settings: dict, history: list | None = None, index: int | None = None) -> dict:
    settings = S.normalize(settings)
    history = [{"label": str(h.get("label", ""))[:80], "settings": S.normalize(h.get("settings"))}
               for h in (history or []) if isinstance(h, dict)][-MAX_HISTORY:]
    if not history:
        history = [{"label": "Importar", "settings": S.defaults()}]
    index = index if isinstance(index, int) and 0 <= index < len(history) else len(history) - 1
    body = json.dumps({"uku": VERSION, "raw": raw.name, "saved": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "settings": settings, "index": index, "history": history},
                      ensure_ascii=False, separators=(",", ":"))
    for target in (sidecar(raw), _fallback(raw)):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".parcial")
            tmp.write_text(body, encoding="utf-8")
            tmp.replace(target)
            if target == sidecar(raw) and _fallback(raw).exists():
                _fallback(raw).unlink()          # ya se puede junto a la foto: fuera la copia de respaldo
            return {"saved": str(target)}
        except OSError:
            continue
    raise OSError(f"No se pudo guardar la receta de {raw.name}")


AUTO_MARK = "✦"     # los pasos del historial que puso ✦ Auto (a una foto o a toda la tanda) empiezan así


def status(rec: dict) -> str:
    """La etiqueta de la foto, como en Kanu: «pendiente» (sin tocar), «auto» (tal cual la dejó ✦ Auto) o «manual»
    (la moviste tú después, o la editaste a mano). ✦ Auto en tanda no pisa las «manual»."""
    cur, hist = rec["settings"], rec["history"][: rec["index"] + 1]
    if cur == hist[0]["settings"] or not rec["edited"]:
        return "pendiente"
    last = next((h for h in reversed(hist) if h["label"].startswith(AUTO_MARK)), None)
    return "auto" if last is not None and last["settings"] == cur else "manual"


def settings_of(raw: Path) -> dict:
    return load(raw)["settings"]
