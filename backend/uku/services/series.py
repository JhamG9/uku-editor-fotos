"""Series: las fotos que tomaste seguidas en el mismo lugar, y pasarles tu corrección.

Una serie son las fotos de la misma carpeta tomadas una tras otra, sin más de GAP segundos entre una y la
siguiente (por la hora de la cámara). Tu corrección es lo que cambiaste a mano después de ✦ Auto: si a una
foto le subiste la temperatura 8 y le bajaste las altas luces, a las otras de la serie se les sube 8 y se les
bajan las altas luces encima de lo que ya tenían (cada una conserva su propio ✦ Auto). El recorte y los
giros no se pasan: cada foto tiene su encuadre.
"""
import copy
import time
from datetime import datetime
from pathlib import Path

import exifread

from uku.core import raw
from uku.core import settings as S
from uku.services import recipes

GAP = 120.0          # segundos entre una foto y la siguiente para seguir en la misma serie
AUTO = "✦"           # los pasos del historial que puso ✦ Auto empiezan así
_TIMES: dict[tuple[str, int], float | None] = {}


def capture_time(p: Path) -> float | None:
    """La hora de la toma (segundos), o None si el archivo no la trae."""
    try:
        k = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return None
    if k not in _TIMES:
        t = None
        try:
            with open(p, "rb") as f:
                tags = exifread.process_file(f, details=False, stop_tag="SubSecTimeOriginal")
            d = tags.get("EXIF DateTimeOriginal") or tags.get("Image DateTime")
            if d:
                t = datetime.strptime(str(d).strip("\x00 "), "%Y:%m:%d %H:%M:%S").timestamp()
                sub = str(tags.get("EXIF SubSecTimeOriginal") or "").strip("\x00 ")
                if sub.isdigit():
                    t += float("0." + sub)
        except (OSError, ValueError, KeyError):
            t = None
        _TIMES[k] = t
    return _TIMES[k]


def of(p: Path) -> list[Path]:
    """Las fotos de la serie de p, en orden de toma (p incluida). Solo p si no tiene hora."""
    t0 = capture_time(p)
    if t0 is None:
        return [p]
    fotos = [(capture_time(f), f) for f in p.parent.iterdir() if f.is_file() and raw.is_raw(f) and not f.name.startswith(".")]
    fotos = sorted((t, f) for t, f in fotos if t is not None)
    i = next(k for k, (_, f) in enumerate(fotos) if f == p)
    a = b = i
    while a > 0 and fotos[a][0] - fotos[a - 1][0] <= GAP:
        a -= 1
    while b < len(fotos) - 1 and fotos[b + 1][0] - fotos[b][0] <= GAP:
        b += 1
    return [f for _, f in fotos[a:b + 1]]


def reference(rec: dict) -> dict:
    """Desde dónde cuenta tu corrección: el último paso de ✦ Auto antes del paso actual (si no hubo, la foto
    sin tocar)."""
    hist = rec["history"][: rec["index"] + 1]
    for h in reversed(hist):
        if h["label"].startswith(AUTO):
            return h["settings"]
    return S.defaults()


def _diff(a, b):
    """Lo que cambió de b a a, solo lo que se puede sumar (números y listas de números); None si nada."""
    if isinstance(a, dict):
        out = {k: d for k in a if k in b and (d := _diff(a[k], b[k])) is not None}
        return out or None
    if isinstance(a, list) and a and all(isinstance(x, (int, float)) for x in a):
        d = [x - y for x, y in zip(a, b)]
        return d if any(abs(x) > 1e-9 for x in d) else None
    if isinstance(a, (int, float)) and not isinstance(a, bool) and isinstance(b, (int, float)):
        return a - b if abs(a - b) > 1e-9 else None
    return None


def correction(p: Path) -> dict | None:
    """Tu corrección a mano de esta foto: {"delta": lo que sumar, "curve": curvas nuevas o None, "basic_set": opciones
    cambiadas (blanco y negro, perfil)}. None si no corregiste nada después de ✦ Auto."""
    rec = recipes.load(p)
    cur, ref = rec["settings"], reference(rec)
    cur_c, ref_c = copy.deepcopy(cur), copy.deepcopy(ref)
    for s in (cur_c, ref_c):
        s.pop("geometry", None)
        s.pop("curve", None)
    delta = _diff(cur_c, ref_c)
    curve = cur["curve"] if cur["curve"] != ref["curve"] else None
    choices = {k: cur["basic"][k] for k in S.CHOICES if cur["basic"][k] != ref["basic"][k]}
    if not delta and curve is None and not choices:
        return None
    return {"delta": delta or {}, "curve": curve, "choices": choices}


def _add(s, d):
    for k, v in d.items():
        if isinstance(v, dict):
            _add(s[k], v)
        elif isinstance(v, list):
            s[k] = [x + y for x, y in zip(s[k], v)]
        else:
            s[k] = s[k] + v


def apply(p: Path, auto=None) -> dict:
    """Pasa tu corrección de p a las otras fotos de su serie. auto(foto) da los ajustes de ✦ Auto para una foto
    que todavía no editaste (para que la corrección vaya encima de su propio ✦ Auto, como en la tuya)."""
    c = correction(p)
    if c is None:
        raise ValueError("Esta foto no tiene correcciones después de ✦ Auto")
    done = []
    for f in of(p):
        if f == p:
            continue
        rec = recipes.load(f)
        s, hist, idx = rec["settings"], rec["history"][: rec["index"] + 1], rec["index"]
        if not rec["edited"] and auto is not None:
            s, label = auto(f)
            hist, idx = [*hist, {"label": label, "settings": s}], idx + 1
        s = copy.deepcopy(s)
        _add(s, c["delta"])
        if c["curve"] is not None:
            s["curve"] = copy.deepcopy(c["curve"])
        s["basic"].update(c["choices"])
        s = S.normalize(s)
        recipes.save(f, s, [*hist, {"label": f"Corrección de {p.stem}", "settings": s}], idx + 1)
        done.append(f.name)
    return {"applied": done, "at": time.strftime("%H:%M:%S")}
