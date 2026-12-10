"""Recetas .uku.json junto a la foto, y la API de Revelar."""
import io
import json
import os

import numpy as np
from PIL import Image

from uku.core import settings as S
from uku.services import recipes


def test_receta_junto_a_la_foto(dng):
    assert recipes.load(dng)["settings"] == S.defaults() and not recipes.load(dng)["edited"]
    hist = [{"label": "Importar", "settings": {}}, {"label": "Exposición +1,00", "settings": {"basic": {"exposure": 1}}}]
    r = recipes.save(dng, {"basic": {"exposure": 1}}, hist, 1)
    f = dng.with_name("PRUEBA_1.uku.json")
    assert r["saved"] == str(f) and f.exists()
    data = json.loads(f.read_text())
    assert data["settings"]["basic"]["exposure"] == 1 and data["raw"] == "PRUEBA_1.dng"
    back = recipes.load(dng)
    assert back["edited"] and back["index"] == 1 and back["history"][1]["label"] == "Exposición +1,00"


def test_receta_en_carpeta_de_solo_lectura(dng):
    os.chmod(dng.parent, 0o555)
    try:
        r = recipes.save(dng, {"basic": {"contrast": 20}})
        assert ".recetas" in r["saved"]
        assert recipes.load(dng)["settings"]["basic"]["contrast"] == 20
    finally:
        os.chmod(dng.parent, 0o755)


def test_receta_dañada_no_rompe(dng):
    dng.with_name("PRUEBA_1.uku.json").write_text("{no es json")
    assert recipes.load(dng)["settings"] == S.defaults()


def test_api_revelar(client, dng):
    sch = client.get("/api/schema").json()
    assert sch["defaults"]["basic"]["exposure"] == 0 and len(sch["panels"]) == 9
    r = client.get("/api/linear", params={"path": str(dng)})
    assert r.status_code == 200
    w, h = int(r.headers["x-width"]), int(r.headers["x-height"])
    assert (w, h) == (600, 400) and len(r.content) == w * h * 8 * 2
    a = np.frombuffer(r.content, np.float16)[: w * h * 4].reshape(h, w, 4)
    assert np.isfinite(a).all() and a[..., :3].max() > 0.5
    png = client.post("/api/render", json={"path": str(dng), "settings": {"basic": {"exposure": 1}}})
    assert Image.open(io.BytesIO(png.content)).size == (600, 400)
    auto = client.post("/api/auto", json={"path": str(dng)}).json()
    assert "exposure" in auto["basic"]


def test_exportar_con_la_receta(client, dng):
    def mean(ev):
        client.post("/api/recipe", json={"path": str(dng), "settings": {"basic": {"exposure": ev}}})
        out = client.post("/api/export", json={"path": str(dng)}).json()["out"]
        return np.asarray(Image.open(out).convert("L")).mean()
    assert mean(1) > mean(-1)
