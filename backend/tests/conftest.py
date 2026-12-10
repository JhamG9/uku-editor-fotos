"""Los tests usan una carpeta de datos temporal: nunca tocan las fotos ni las recetas reales."""
import os
import tempfile
from pathlib import Path

import numpy as np
import pytest

# los procesos que lanza Mi estilo para aprender vuelven a importar este archivo: usan la misma carpeta
DATA = Path(os.environ.get("UKU_TEST_DATA") or tempfile.mkdtemp(prefix="uku-tests-"))
os.environ["UKU_TEST_DATA"] = os.environ["UKU_DATA"] = str(DATA)          # antes de importar uku

# RAW reales para probar (no van al repositorio). Por defecto, la carpeta pruebas-raw/ en la raíz.
REAL_RAWS = Path(os.environ.get("UKU_PRUEBAS_RAW", Path(__file__).resolve().parents[2] / "pruebas-raw"))

# Escena del DNG sintético (lineal, 0 a 1): parche rojo, gris medio y una zona quemada
RED_PATCH = (slice(100, 200), slice(100, 200))
GREY_PATCH = (slice(250, 350), slice(250, 350))
HOT_PATCH = (slice(20, 60), slice(500, 580))


def write_dng(path: Path, h: int = 400, w: int = 600) -> Path:
    """DNG Bayer RGGB de 14 bits con matriz identidad: lo que hay en la escena es lo que debe salir."""
    import tifffile
    y, x = np.mgrid[0:h, 0:w]
    r = 0.05 + 0.5 * x / w
    g = 0.05 + 0.4 * y / h
    b = np.full_like(r, 0.2)
    for ch, v in zip((r, g, b), (0.6, 0.05, 0.05)):
        ch[RED_PATCH] = v
    for ch in (r, g, b):
        ch[GREY_PATCH] = 0.18
        ch[HOT_PATCH] = 1.2                 # más que el blanco del sensor: se recorta
    cfa = np.empty((h, w))
    cfa[0::2, 0::2], cfa[0::2, 1::2] = r[0::2, 0::2], g[0::2, 1::2]
    cfa[1::2, 0::2], cfa[1::2, 1::2] = g[1::2, 0::2], b[1::2, 1::2]
    black, white = 512, 16383
    data = (black + np.clip(cfa, 0, 1) * (white - black)).astype(np.uint16)
    ident = [v for k in (1, 0, 0, 0, 1, 0, 0, 0, 1) for v in (k * 10000, 10000)]
    tags = [
        (254, "I", 1, 0, False),
        (33421, "H", 2, (2, 2), False), (33422, "B", 4, (0, 1, 1, 2), False),
        (50706, "B", 4, (1, 4, 0, 0), False), (50707, "B", 4, (1, 1, 0, 0), False),
        (50708, "s", 0, "Uku Prueba", False),
        (50714, "H", 1, black, False), (50717, "H", 1, white, False),
        (50721, "2i", 9, ident, False),
        (50728, "2I", 3, (10000, 10000) * 3, False),
        (50778, "H", 1, 21, False),
        (271, "s", 0, "Uku", False), (272, "s", 0, "Prueba", False),
    ]
    tifffile.imwrite(path, data, photometric=32803, bitspersample=16, extratags=tags, compression=None)
    return path


@pytest.fixture(scope="session")
def dng(tmp_path_factory):
    folder = tmp_path_factory.mktemp("fotos")
    write_dng(folder / "PRUEBA_2.dng")      # otra foto en la carpeta, para la tira de fotos
    (folder / "nota.txt").write_text("no es un RAW")
    return write_dng(folder / "PRUEBA_1.dng")


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from uku.api.app import app
    return TestClient(app)


def real_raws():
    return sorted(p for p in REAL_RAWS.glob("*") if p.suffix.lower() in {".arw", ".cr3", ".nef", ".raf", ".dng"}) \
        if REAL_RAWS.is_dir() else []


@pytest.fixture(autouse=True)
def sin_recetas(dng):
    """Cada prueba empieza sin recetas (el DNG de prueba se comparte en toda la sesión)."""
    from uku.services import recipes
    for f in [*dng.parent.glob("*.uku.json"), *recipes.FALLBACK.glob("*.uku.json")]:
        f.unlink()
    yield
