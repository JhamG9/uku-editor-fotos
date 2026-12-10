"""Mi estilo, como en Kanu: subes tus RAW y tus JPG finales (exportados de Lightroom o de donde sea), Uku aprende
cómo editas el color y ✦ Auto lo aplica a cada foto según su tipo de escena, una a una o a una tanda entera.

Carpetas, en DATA/Estilo/:
    originales/<nombre>.npy   el RAW revelado plano a 1280 px (no se guarda el RAW: ocupa mucho y no hace falta)
    originales/<nombre>.json  de qué archivo salió
    finales/<nombre>.jpg      tu versión final, tal cual la subiste
    modelo.json               lo aprendido
    config.json               {"enabled": true}

Un final se empareja con su RAW por el nombre: DSC01250.jpg, DSC01250-Editar.jpg o «DSC01250 (2).jpg» van con
DSC01250.ARW.
"""
import io
import json
import multiprocessing
import os
import shutil
import threading
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps

from uku import config
from uku.core import autofix, raw
from uku.core import settings as S
from uku.core import style as St
from uku.services import photos, recipes

DIR = config.DATA / "Estilo"
ORIG, FIN = DIR / "originales", DIR / "finales"
MODEL, CONFIG = DIR / "modelo.json", DIR / "config.json"
IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp"}
EDGE = 1280

STATE = {"running": False, "kind": "", "done": 0, "total": 0, "stage": "", "error": None, "result": None}
_lock = threading.Lock()


# ---------- archivos ----------

def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parcial")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def config_() -> dict:
    return {"enabled": bool(_read_json(CONFIG, {}).get("enabled", True))}


def set_config(enabled: bool) -> dict:
    _write_json(CONFIG, {"enabled": bool(enabled)})
    return status()


def load_model() -> dict:
    return _read_json(MODEL, {})


def match(final_stem: str, raw_stems: list[str]) -> str | None:
    """A qué RAW corresponde un final: el nombre igual, o el del RAW seguido de algo que no sea letra ni número."""
    f = final_stem.lower()
    best = None
    for r in raw_stems:
        rl = r.lower()
        if f == rl:
            return r
        if f.startswith(rl) and not f[len(rl)].isalnum() and (best is None or len(r) > len(best)):
            best = r
    return best


def _raws() -> dict[str, Path]:
    return {p.stem: p for p in sorted(ORIG.glob("*.npy"))} if ORIG.exists() else {}


def _finals() -> dict[str, Path]:
    return {p.stem: p for p in sorted(FIN.iterdir()) if p.suffix.lower() in IMG_EXT and not p.name.startswith(".")} \
        if FIN.exists() else {}


def pairs() -> list[dict]:
    rs, fs = _raws(), _finals()
    model = {p["name"]: p for p in load_model().get("pairs", [])}
    used, out = set(), []
    for fstem, fp in fs.items():
        r = match(fstem, list(rs))
        if r:
            used.add(r)
        m = model.get(r or fstem)
        src = _read_json(ORIG / f"{r}.json", {}) if r else {}
        out.append({"name": r or fstem, "raw": src.get("file") if r else None, "final": fp.name,
                    "learned": bool(m and m.get("params") and m.get("final") == fp.name and m.get("v") == VERSION),
                    "error": (m or {}).get("error"), "bw": bool(((m or {}).get("params") or {}).get("bw"))})
    for r in rs:
        if r not in used:
            src = _read_json(ORIG / f"{r}.json", {})
            out.append({"name": r, "raw": src.get("file", r), "final": None, "learned": False, "error": None, "bw": False})
    return sorted(out, key=lambda p: p["name"].lower())


def status() -> dict:
    m = load_model()
    ok = [p for p in m.get("pairs", []) if p.get("params") and not p.get("error") and p.get("v") == VERSION]
    ps = pairs()
    return {"pairs": ps, "config": config_(), "learned": len(ok), "date": m.get("date"),
            "ready": sum(1 for p in ps if p["raw"] and p["final"]),
            "pending": sum(1 for p in ps if p["raw"] and p["final"] and not p["learned"]),
            "state": dict(STATE), "folder": str(DIR), "from_uku": sum(1 for p in ps if p["name"].startswith("uku-")),
            "last_edit": dict(LAST_EDIT)}


def collect(paths: list[str]) -> tuple[list[Path], list[Path]]:
    """Los RAW y las imágenes finales de lo que se eligió o soltó (archivos o carpetas, con subcarpetas)."""
    rs, fs = [], []
    for x in paths:
        p = Path(x).expanduser()
        items = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file()) if p.is_dir() else []
        for f in items:
            if f.name.startswith("."):
                continue
            if raw.is_raw(f):
                rs.append(f)
            elif f.suffix.lower() in IMG_EXT:
                fs.append(f)
    return rs, fs


def _start(kind: str, total: int, target, *args) -> bool:
    with _lock:
        if STATE["running"]:
            return False
        STATE.update(running=True, kind=kind, done=0, total=total, stage="", error=None, result=None)
    threading.Thread(target=_run, args=(target, *args), daemon=True).start()
    return True


def _run(target, *args):
    try:
        STATE["result"] = target(*args)
        STATE["stage"] = "listo"
    except Exception as e:  # noqa: BLE001 - se muestra en la interfaz
        STATE.update(error=str(e)[-300:], stage="error")
    STATE["running"] = False


def add(paths: list[str]) -> dict:
    """Sube ejemplos: los finales se copian; de cada RAW se guarda su revelado plano (en segundo plano)."""
    rs, fs = collect(paths)
    if not rs and not fs:
        raise ValueError("No hay RAW ni JPG en lo que elegiste")
    FIN.mkdir(parents=True, exist_ok=True)
    for f in fs:
        store_final(f)
    _start("subir", len(rs), _add_raws, rs)
    return {"raws": len(rs), "finals": len(fs), **status()}


FINAL_EDGE = 2048


def store_final(f: Path) -> Path:
    """Guarda tu final en Estilo/finales/ a 2048 px como mucho (para aprender basta 1280): un JPG de 30 MB pasa a
    ~1 MB. Conserva su perfil de color y lo deja derecho (aplica la orientación EXIF). Tu archivo no se toca."""
    for old in FIN.glob(f"{f.stem}.*"):
        old.unlink(missing_ok=True)
    im = Image.open(f)
    icc = im.info.get("icc_profile")
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((FINAL_EDGE, FINAL_EDGE), Image.Resampling.LANCZOS)
    tmp, dest = FIN / f"{f.stem}.parcial", FIN / f"{f.stem}.jpg"
    im.save(tmp, "JPEG", quality=95, icc_profile=icc) if icc else im.save(tmp, "JPEG", quality=95)
    tmp.replace(dest)
    return dest


def _add_raws(rs: list[Path]) -> int:
    ORIG.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(rs):
        STATE.update(done=i, stage=f.name)
        lin = raw.preview(f, long_edge=EDGE)
        tmp = ORIG / f"{f.stem}.parcial.npy"
        np.save(tmp, lin.astype(np.float16))
        tmp.replace(ORIG / f"{f.stem}.npy")
        _write_json(ORIG / f"{f.stem}.json", {"file": f.name, "from": str(f)})
    STATE["done"] = len(rs)
    return len(rs)


def delete(name: str | None) -> dict:
    """Quita un par (o todo el estilo si name es None)."""
    if name is None:
        shutil.rmtree(DIR, ignore_errors=True)
        return status()
    for p in list(ORIG.glob(f"{name}.*")) if ORIG.exists() else []:
        p.unlink(missing_ok=True)
    fs = _finals()
    for fstem, fp in fs.items():
        if fstem == name or match(fstem, [name]) == name:
            fp.unlink(missing_ok=True)
    m = load_model()
    if m:
        m["pairs"] = [p for p in m.get("pairs", []) if p["name"] != name]
        _write_json(MODEL, m)
    return status()


# ---------- aprender ----------

def final_image(path: Path) -> np.ndarray:
    """Tu final en sRGB 0-1 (alto, ancho, 3), a lo sumo de 1280 px. Si trae otro perfil de color (Display P3,
    Adobe RGB…), se convierte a sRGB; si viene girado por EXIF, se endereza."""
    im = ImageOps.exif_transpose(Image.open(path))
    icc = im.info.get("icc_profile")
    im = im.convert("RGB")
    if icc:
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            im = ImageCms.profileToProfile(im, src, ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (OSError, ImageCms.PyCMSError):
            pass
    im.thumbnail((EDGE, EDGE), Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float32) / 255.0


def learn_pair(lin: np.ndarray, fin: np.ndarray) -> dict:
    """Lo que hiciste en un par: tu curva y tu color (frente a la base automática) y el tipo de escena.
    Se comparan tonos y colores, no píxeles, así que da igual que hayas recortado, enderezado o retocado."""
    base = St.base_numbers(lin)
    sample = St.Sample(lin)
    features = St.scene_features(St.Sample(lin, n=4000).render(St.to_settings(base)))
    params = St.fit(sample, fin, base=base)
    loss = params.pop("loss")
    e = sample.render(St.to_settings(base))
    r4 = lambda a: [round(float(v), 4) for v in a]   # noqa: E731
    return {"params": params, "auto": base, "features": features, "loss": loss,
            "rich": St.rich_features(sample, e, lin, features), "sig_base": r4(sample.sig(e)),
            "sig_final": r4(sample.target(fin))}


def learn() -> bool:
    todo = [p for p in pairs() if p["raw"] and p["final"]]
    if not todo:
        raise ValueError("Sube al menos un RAW con su JPG final")
    return _start("aprender", len(todo), _learn, todo)


def _learn_one(name: str, final: str) -> dict:
    """Aprende un par (corre en otro proceso: así se aprenden varios a la vez, uno por núcleo)."""
    try:
        lin = np.load(ORIG / f"{name}.npy").astype(np.float32)
        return {"name": name, "final": final, "v": VERSION, **learn_pair(lin, final_image(FIN / final))}
    except Exception as e:  # noqa: BLE001
        return {"name": name, "final": final, "error": str(e)[-200:]}


def _learn(todo: list[dict]) -> int:
    old = {p["name"]: p for p in load_model().get("pairs", [])}
    out, new = [], []
    for p in todo:
        prev = old.get(p["name"])
        if prev and prev.get("params") and prev.get("final") == p["final"] and prev.get("v") == VERSION:
            out.append(prev)                      # ya aprendido con este mismo final
        else:
            new.append(p)
    STATE.update(done=len(out))
    workers = max(1, min(len(new), (os.cpu_count() or 2) - 2))
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as ex:
        futures = {ex.submit(_learn_one, p["name"], p["final"]): p for p in new}
        for k, f in enumerate(as_completed(futures)):
            out.append(f.result())
            STATE.update(done=len(out), stage=futures[f]["name"])
            if k % 20 == 19:
                _write_json(MODEL, {"date": time.strftime("%Y-%m-%d %H:%M"), "pairs": out})   # lo aprendido hasta ahora
    _write_json(MODEL, {"date": time.strftime("%Y-%m-%d %H:%M"), "pairs": out})
    STATE["done"] = len(todo)
    return len(out)


VERSION = 16  # sube si cambia cómo se aprende: se vuelve a aprender todo


# ---------- aprender de lo que corriges en Uku ----------

EDIT_WAIT = 20.0      # segundos sin tocar la foto antes de aprender de ella (para no aprender a medio editar)
_edits: dict[str, threading.Timer] = {}
LAST_EDIT: dict = {}


def edit_name(p: Path) -> str:
    return f"uku-{p.stem}"


def note_edit(p: Path) -> None:
    """Guardaste la receta de una foto en Uku: si la corregiste después de ✦ Auto (o la editaste a mano), cuando
    dejes de tocarla un rato se vuelve un ejemplo más de Mi estilo, como si hubieras subido su JPG final."""
    if not config_()["enabled"] or not load_model().get("pairs"):
        return
    old = _edits.pop(str(p), None)
    if old:
        old.cancel()
    t = threading.Timer(EDIT_WAIT, learn_edit, (p,))
    t.daemon = True
    _edits[str(p)] = t
    t.start()


def learn_edit(p: Path, wait: bool = False) -> bool:
    """Guarda la foto y cómo te quedó como un par (uku-<nombre>) y lo aprende. Si ya no tiene corrección (volviste
    a ✦ Auto), quita el par. wait: esperar a que termine (para las pruebas)."""
    from uku.core import develop as D
    from uku.services import series
    _edits.pop(str(p), None)
    name = edit_name(p)
    if series.correction(p) is None:
        if (ORIG / f"{name}.npy").exists():
            delete(name)
        return False
    lin = raw.resize(photos.full_linear(p).astype(np.float32), EDGE)
    fin = D.develop(lin, recipes.settings_of(p))
    ORIG.mkdir(parents=True, exist_ok=True)
    FIN.mkdir(parents=True, exist_ok=True)
    np.save(ORIG / f"{name}.parcial.npy", lin.astype(np.float16))
    (ORIG / f"{name}.parcial.npy").replace(ORIG / f"{name}.npy")
    _write_json(ORIG / f"{name}.json", {"file": p.name, "from": str(p), "uku": True})
    Image.fromarray(D.to_8bit(fin)).save(FIN / f"{name}.parcial", "JPEG", quality=95)
    (FIN / f"{name}.parcial").replace(FIN / f"{name}.jpg")
    LAST_EDIT.update(name=p.name, at=time.strftime("%H:%M"))
    ok = learn()      # solo aprende lo nuevo; si ya está aprendiendo, queda pendiente para la próxima vez
    if ok and wait:
        while STATE["running"]:
            time.sleep(0.1)
    return ok



FIX = {"noise": True, "straighten": True}    # lo que ✦ Auto arregla además del color (ver core/autofix.py)


def suggest(lin: np.ndarray, path: Path | None = None, fix: dict | None = None) -> dict:
    """✦ Auto para una foto: el color por reglas o, si hay estilo aprendido y activo, con tu estilo; y además
    quita el ruido (según el ISO de la foto en path) y la endereza si encuentra el horizonte (fix dice cuáles).
    Devuelve las partes de los ajustes que cambian ({"basic", "grading"?, "hsl"?, "curve"?, "detail"?,
    "geometry"?}) y "style" (de qué pares salió)."""
    part = _color(lin)
    fix = {**FIX, **(fix or {})}
    if fix["noise"] and path is not None:
        from uku.core import metadata
        iso = metadata.read(path).get("ISOSpeedRatings")
        nr = autofix.noise(float(iso) if isinstance(iso, (int, float)) else None, float(part["basic"].get("exposure", 0)))
        if nr:
            part["detail"] = nr
    if fix["straighten"]:
        g = autofix.straighten(lin)
        if g:
            part["geometry"] = g
    return part


def _color(lin: np.ndarray) -> dict:
    auto = St.auto_numbers(lin)
    m = load_model().get("pairs", [])
    if not config_()["enabled"] or not any(p.get("params") and p.get("v") == VERSION for p in m):
        return {"basic": auto}
    base = St.base_numbers(lin)
    features = St.scene_features(St.Sample(lin, n=4000).render(St.to_settings(base)))
    sample = St.Sample(lin)
    e = sample.render(St.to_settings(base))
    r = St.predict_target([p for p in m if p.get("v") == VERSION], St.rich_features(sample, e, lin, features),
                          list(sample.sig(e)))
    if not r:
        return {"basic": auto}
    target, names, conf, bw = r
    # los deslizadores que llevan esta foto a cómo se vería tu final
    # la claridad hasta 40 (más deja halos en los bordes contra el cielo): con ese tope ya dentro del ajuste, los
    # otros deslizadores compensan el contraste y el color que no pone
    nums = {**base, **St.fit(sample, None, base=base, rounds=1, target=target, bw=bw, limits={"clarity": (-30, 40)})}
    nums.pop("loss", None)
    s = St.to_settings(nums)
    basic = {k: s["basic"][k] for k in [*St.TONE, *St.COLOR, *St.LOCALC]}
    basic["treatment"] = s["basic"]["treatment"]
    return {"basic": basic, "grading": {z: s["grading"][z] for z in ("shadows", "highlights")},
            "hsl": {k: s["hsl"][k] for k in ("hue", "sat", "lum")}, "curve": {"points": {"rgb": s["curve"]["points"]["rgb"]}},
            "style": {"like": names, "confidence": conf}}


def merge(settings: dict, part: dict) -> dict:
    s = S.normalize(settings)
    s["basic"].update(part.get("basic", {}))
    for z, v in (part.get("grading") or {}).items():
        s["grading"][z].update(v)
    for k, v in (part.get("hsl") or {}).items():
        s["hsl"][k] = v
    for c, pts in ((part.get("curve") or {}).get("points") or {}).items():
        s["curve"]["points"][c] = pts
    s["detail"].update(part.get("detail", {}))
    if part.get("geometry") and untouched_geometry(s):     # tu encuadre no se pisa
        s["geometry"].update(part["geometry"])
    return S.normalize(s)


def untouched_geometry(s: dict) -> bool:
    d = S.defaults()["geometry"]
    return all(s["geometry"][k] == d[k] for k in ("rotate", "crop_l", "crop_t", "crop_r", "crop_b"))


def apply_folder(folder: str, overwrite: bool = False, fix: dict | None = None) -> bool:
    """✦ Auto (con tu estilo) a todas las fotos de una carpeta o tanda. Las que moviste a mano («manual») no se
    tocan, salvo con overwrite; las «auto» se vuelven a calcular (por si aprendió algo nuevo)."""
    d = Path(folder).expanduser()
    if not d.is_dir():
        raise FileNotFoundError(folder)
    files = [f for f in sorted(d.iterdir(), key=lambda f: f.name.lower()) if f.is_file() and raw.is_raw(f)]
    if not overwrite:
        files = [f for f in files if recipes.status(recipes.load(f)) != "manual"]
    return _start("tanda", len(files), _apply, files, fix)


def _apply(files: list[Path], fix: dict | None = None) -> int:
    for i, f in enumerate(files):
        STATE.update(done=i, stage=f.name)
        rec = recipes.load(f)
        part = suggest(photos.linear_preview(f), f, fix)
        # desde la foto sin tocar (o desde su última versión de ✦ Auto), y queda en el historial para deshacer
        s = merge(S.defaults(), part)
        label = "✦ Mi estilo" if part.get("style") else "✦ Auto"
        hist = rec["history"][: rec["index"] + 1]
        recipes.save(f, s, [*hist, {"label": label, "settings": s}], len(hist))
    STATE["done"] = len(files)
    return len(files)

