"""Abrir, ver y exportar por la API, con el DNG sintético."""
import io

import numpy as np
from PIL import Image

from uku import config


def test_abrir_lista_la_carpeta(client, dng):
    r = client.post("/api/open", json={"path": str(dng)})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["photo"]["name"] == "PRUEBA_1.dng" and j["photo"]["preview"] == [600, 400]
    assert [p["name"] for p in j["photos"]] == ["PRUEBA_1.dng", "PRUEBA_2.dng"]   # sin nota.txt


def test_vista_previa_jpeg(client, dng):
    r = client.get("/api/preview", params={"path": str(dng)})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(r.content)).size == (600, 400)


def test_vista_previa_usa_la_receta(client, dng):
    def mean(ev):
        r = client.post("/api/recipe", json={"path": str(dng), "settings": {"basic": {"exposure": ev}}})
        assert r.status_code == 200, r.text
        r = client.get("/api/preview", params={"path": str(dng)})
        return np.asarray(Image.open(io.BytesIO(r.content)).convert("L")).mean()
    assert mean(1) > mean(0) > mean(-1)


def test_histograma(client, dng):
    h = client.get("/api/histogram", params={"path": str(dng)}).json()
    assert sum(h["l"]) == h["pixels"] == 600 * 400
    assert h["clip_high"] > 0             # la zona quemada


def test_miniatura(client, dng):
    r = client.get("/api/thumb", params={"path": str(dng)})
    assert r.status_code == 200 and max(Image.open(io.BytesIO(r.content)).size) <= 320


def test_exportar_resolucion_completa_sin_pisar(client, dng):
    a = client.post("/api/export", json={"path": str(dng)}).json()
    b = client.post("/api/export", json={"path": str(dng)}).json()
    assert a["out"].endswith("Exportados/PRUEBA_1.jpg") and b["out"].endswith("Exportados/PRUEBA_1-2.jpg")
    assert Image.open(a["out"]).size == (600, 400) and (a["width"], a["height"]) == (600, 400)
    assert not list(config.EXPORT.glob("*.parcial"))


def test_el_raw_no_se_toca(client, dng):
    before = (dng.stat().st_mtime_ns, dng.read_bytes())
    client.post("/api/open", json={"path": str(dng)})
    client.post("/api/export", json={"path": str(dng)})
    assert (dng.stat().st_mtime_ns, dng.read_bytes()) == before


def test_errores_legibles(client, dng, tmp_path):
    assert client.post("/api/open", json={"path": "relativa.ARW"}).status_code == 400
    assert client.post("/api/open", json={"path": str(dng.parent / "nota.txt")}).status_code == 400
    assert client.post("/api/open", json={"path": str(tmp_path / "no-existe.ARW")}).status_code == 404
    falso = tmp_path / "falso.ARW"
    falso.write_bytes(b"no es un raw" * 100)
    r = client.post("/api/open", json={"path": str(falso)})
    assert r.status_code == 415 and "LibRaw" in r.json()["error"]


def test_abrir_una_carpeta_abre_su_primer_raw(client, dng, tmp_path):
    r = client.post("/api/open", json={"path": str(dng.parent)})
    assert r.status_code == 200 and r.json()["photo"]["name"] == "PRUEBA_1.dng"
    r = client.post("/api/open", json={"path": str(tmp_path)})
    assert r.status_code == 400 and "no tiene fotos RAW" in r.json()["error"]


def test_recuerda_la_ultima_foto(client, dng, tmp_path):
    client.post("/api/open", json={"path": str(dng)})
    j = client.get("/api/session").json()
    assert j["last"] == str(dng) and j["available"] is True and j["volume"] is None
    from uku import config
    config.set_pref("last_photo", "/Volumes/Disco Externo/Fotos/DSC0001.ARW")
    j = client.get("/api/session").json()
    assert j["available"] is False and j["volume"] == "Disco Externo" and j["name"] == "DSC0001.ARW"


def test_la_cache_respeta_el_tope(client, dng):
    import os
    import time

    from uku.services import photos
    client.post("/api/open", json={"path": str(dng)})
    photos.PREVIEWS.mkdir(parents=True, exist_ok=True)
    viejas = []
    for i in range(3):                       # tres vistas previas viejas de 1 MB
        f = photos.PREVIEWS / f"vieja{i}.npy"
        f.write_bytes(b"0" * 1_000_000)
        os.utime(f, (time.time() - 1000 + i, time.time() - 1000 + i))
        viejas.append(f)
    actual = photos.preview_file(dng)
    otras = sum(f.stat().st_size for f in photos.PREVIEWS.glob("*.npy") if f not in viejas)   # las de otras pruebas
    freed = photos.prune(limit=otras + 1_500_000)
    assert freed == 2_000_000
    assert not viejas[0].exists() and not viejas[1].exists() and viejas[2].exists() and actual.exists()


def test_detalle_a_resolucion_completa(client, dng):
    import numpy as np

    from uku.core import develop
    from uku.services import photos
    r = client.get("/api/detail", params={"path": str(dng), "l": 0.25, "t": 0.5, "r": 0.75, "b": 1.0})
    assert r.status_code == 200
    w, h = int(r.headers["X-Width"]), int(r.headers["X-Height"])
    box = [float(x) for x in r.headers["X-Box"].split(",")]
    assert (w, h) == (300, 200) and box[:4] == [0.25, 0.5, 0.75, 1.0] and box[4:] == [600, 400]
    assert len(r.content) == w * h * 8 * 2
    # las guías del pedazo son las de la foto entera en ese lugar (los radios no dependen del pedazo)
    a = np.frombuffer(r.content, np.float16)[: w * h * 4].reshape(h, w, 4)
    full = photos.full_linear(dng).astype(np.float32)
    g = develop.guides(full)[200:400, 150:450, 0]
    assert np.abs(a[60:-60, 60:-60, 3] - g[60:-60, 60:-60]).max() < 0.02


def test_informacion_de_la_foto(client, dng):
    j = client.get("/api/info", params={"path": str(dng)}).json()
    assert j["name"] == "PRUEBA_1.dng" and j["size"] == [600, 400]
    assert set(j) >= {"camera", "lens", "date", "exposure", "gps"}
