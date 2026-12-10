"""Los datos de la foto (EXIF y GPS): se leen del RAW y van al JPG exportado.

Los bancos de stock y los buscadores de fotos usan la fecha, la cámara, el lente y la ubicación, así que un JPG
sin ellos vale menos. El JPEG que la cámara guarda dentro del RAW casi no los trae, por eso se leen del RAW
mismo (exifread entiende ARW, CR2, CR3, NEF, RAF y DNG).
"""
from fractions import Fraction
from pathlib import Path

import exifread
from PIL import Image
from PIL.TiffImagePlugin import IFDRational

EXIF_IFD, GPS_IFD = 0x8769, 0x8825

# (nombre en exifread, etiqueta EXIF, en qué parte va)
TAGS = [
    ("Image Make", 0x010F, "ifd0"), ("Image Model", 0x0110, "ifd0"),
    ("Image Artist", 0x013B, "ifd0"), ("Image Copyright", 0x8298, "ifd0"),
    ("Image ImageDescription", 0x010E, "ifd0"),
    ("EXIF DateTimeOriginal", 0x9003, "exif"), ("EXIF DateTimeDigitized", 0x9004, "exif"),
    ("EXIF OffsetTime", 0x9010, "exif"), ("EXIF OffsetTimeOriginal", 0x9011, "exif"),
    ("EXIF OffsetTimeDigitized", 0x9012, "exif"), ("EXIF SubSecTimeOriginal", 0x9291, "exif"),
    ("EXIF ExposureTime", 0x829A, "exif"), ("EXIF FNumber", 0x829D, "exif"),
    ("EXIF ExposureProgram", 0x8822, "exif"), ("EXIF ISOSpeedRatings", 0x8827, "exif"),
    ("EXIF ExposureBiasValue", 0x9204, "exif"), ("EXIF MeteringMode", 0x9207, "exif"),
    ("EXIF Flash", 0x9209, "exif"), ("EXIF FocalLength", 0x920A, "exif"),
    ("EXIF FocalLengthIn35mmFilm", 0xA405, "exif"), ("EXIF WhiteBalance", 0xA403, "exif"),
    ("EXIF BodySerialNumber", 0xA431, "exif"), ("EXIF LensMake", 0xA433, "exif"),
    ("EXIF LensModel", 0xA434, "exif"), ("EXIF LensSpecification", 0xA432, "exif"),
    ("GPS GPSVersionID", 0x0000, "gps"), ("GPS GPSLatitudeRef", 0x0001, "gps"), ("GPS GPSLatitude", 0x0002, "gps"),
    ("GPS GPSLongitudeRef", 0x0003, "gps"), ("GPS GPSLongitude", 0x0004, "gps"),
    ("GPS GPSAltitudeRef", 0x0005, "gps"), ("GPS GPSAltitude", 0x0006, "gps"),
    ("GPS GPSTimeStamp", 0x0007, "gps"), ("GPS GPSSpeedRef", 0x000C, "gps"), ("GPS GPSSpeed", 0x000D, "gps"),
    ("GPS GPSImgDirectionRef", 0x0010, "gps"), ("GPS GPSImgDirection", 0x0011, "gps"),
    ("GPS GPSMapDatum", 0x0012, "gps"), ("GPS GPSDateStamp", 0x001D, "gps"),
]
NAMES = {name.split(" ", 1)[1]: (tag, part) for name, tag, part in TAGS}


def _plain(v):
    """Un valor de exifread → algo simple de guardar en JSON: texto, número, fracción (num, den) o lista."""
    vals = v.values
    if isinstance(vals, (bytes, str)):
        s = vals.decode("utf-8", "ignore") if isinstance(vals, bytes) else vals
        return s.strip("\x00 ").strip()
    out = [(int(x.num), int(x.den)) if hasattr(x, "num") else int(x) for x in vals]
    return out[0] if len(out) == 1 else out


def read(path: Path) -> dict:
    """Los datos que trae el archivo, con nombres cortos (Make, LensModel, GPSLatitude…). Vacío si no se pueden
    leer: exportar nunca falla por esto."""
    try:
        with open(path, "rb") as f:
            tags = exifread.process_file(f, details=False)
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for name, _, _ in TAGS:
        if name in tags:
            v = _plain(tags[name])
            if v not in ("", [], None):
                out[name.split(" ", 1)[1]] = v
    return out


def _value(v):
    if isinstance(v, tuple) and len(v) == 2:
        return IFDRational(v[0], v[1] or 1)
    if isinstance(v, list):
        return tuple(_value(x) for x in v)
    if isinstance(v, float):
        f = Fraction(v).limit_denominator(100000)
        return IFDRational(f.numerator, f.denominator)
    return v


def exif(meta: dict, width: int, height: int) -> Image.Exif:
    """El bloque EXIF del JPG exportado: lo de la cámara y el GPS, más el tamaño y la orientación ya aplicada."""
    e = Image.Exif()
    exif_ifd, gps = {}, {}
    for k, v in meta.items():
        if k not in NAMES:
            continue
        tag, part = NAMES[k]
        if k == "ISOSpeedRatings" and isinstance(v, list):
            v = v[0]
        if k == "GPSVersionID" and isinstance(v, list):
            v = bytes(v)
        if part == "ifd0":
            e[tag] = _value(v)
        elif part == "exif":
            exif_ifd[tag] = _value(v)
        else:
            gps[tag] = _value(v)
    e[0x0131] = "Uku"                                    # Software
    e[0x0112] = 1                                        # Orientation: los píxeles ya van derechos
    exif_ifd[0xA002], exif_ifd[0xA003] = width, height   # PixelXDimension, PixelYDimension
    exif_ifd[0xA001] = 1                                 # ColorSpace: sRGB
    if "DateTimeOriginal" in meta:
        e[0x0132] = meta["DateTimeOriginal"]             # DateTime
    e.get_ifd(EXIF_IFD).update(exif_ifd)
    if gps:
        e.get_ifd(GPS_IFD).update(gps)
    return e


def summary(meta: dict) -> dict:
    """Lo que muestra la información sobre la foto (tecla I): cámara, lente, fecha y exposición, en texto."""
    def num(v):
        return v[0] / v[1] if isinstance(v, tuple) and len(v) == 2 and v[1] else v if isinstance(v, (int, float)) else None

    def short(x: float) -> str:
        return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")

    parts = []
    t = num(meta.get("ExposureTime"))
    if t:
        parts.append(f"1/{round(1 / t)} s" if t < 0.5 else f"{short(t)} s")
    f = num(meta.get("FNumber"))
    if f:
        parts.append(f"f/{short(f)}")
    if meta.get("ISOSpeedRatings"):
        parts.append(f"ISO {meta['ISOSpeedRatings']}")
    mm = num(meta.get("FocalLength"))
    if mm:
        parts.append(f"{round(mm)} mm")
    ev = num(meta.get("ExposureBiasValue"))
    if ev:
        parts.append(f"{'+' if ev > 0 else '−'}{short(abs(ev))} EV")
    make, model = str(meta.get("Make", "")).strip(), str(meta.get("Model", "")).strip()
    camera = model if model.lower().startswith(make.lower()) else f"{make.title()} {model}".strip()
    date = str(meta.get("DateTimeOriginal", ""))
    if len(date) >= 16:
        d, h = date.split(" ", 1)
        y, mo, da = d.split(":")
        date = f"{int(da)}/{int(mo)}/{y} {h[:5]}"
    return {"camera": camera, "lens": str(meta.get("LensModel", "")), "date": date, "exposure": " · ".join(parts),
            "gps": "GPSLatitude" in meta}
