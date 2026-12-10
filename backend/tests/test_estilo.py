"""Mi estilo: emparejar RAW con su final, aprender cómo editas y aplicarlo con ✦ Auto."""
import time

import numpy as np
import pytest
from PIL import Image

from uku.core import settings as S
from uku.core import develop as D
from uku.core import raw
from uku.core import style as St
from uku.services import recipes, style

MI_ESTILO = {"temp": 25, "tint": 5, "contrast": 30, "saturation": -20, "sh_x": -20, "sh_y": -15}


def _wait():
    for _ in range(600):
        if not style.STATE["running"]:
            break
        time.sleep(0.1)
    assert not style.STATE["error"], style.STATE["error"]


@pytest.fixture
def sin_estilo():
    style.delete(None)
    yield
    style.delete(None)


def test_emparejar_por_nombre():
    rs = ["DSC01250", "DSC0125", "IMG_1"]
    assert style.match("DSC01250", rs) == "DSC01250"
    assert style.match("DSC01250-Editar", rs) == "DSC01250"
    assert style.match("dsc01250 (2)", rs) == "DSC01250"
    assert style.match("DSC012501", rs) is None
    assert style.match("otra", rs) is None


def test_aprende_curva_y_color(dng):
    lin = raw.preview(dng, long_edge=600)
    base = St.base_numbers(lin)
    truth = {"curve": [-0.05, -0.04, 0.0, 0.06, 0.06, 0.03, 0.0], "temp": 20, "saturation": -25}
    full = D.develop(lin, St.to_settings({**base, **truth}))
    p = St.fit(St.Sample(lin), full, base=base)
    assert p["loss"] < 0.08
    assert p["curve"][0] < -0.01 and p["curve"][3] > 0.02         # sombras más oscuras, medios más claros
    assert p["temp"] > 8 and p["saturation"] < -5


def test_balance_automatico_solo_si_la_camara_se_equivoco():
    rng = np.random.default_rng(0)
    gris = rng.uniform(0.05, 0.6, (200, 300, 1)) * np.ones(3)
    selva = gris * np.array([0.8, 1.3, 0.8])          # escena verde: no se toca
    magenta = gris * np.array([1.8, 1.0, 1.7])        # la cámara mal puesta: se corrige
    assert St.auto_wb(selva.astype(np.float32)) == {"temp": 0.0, "tint": 0.0}
    assert St.auto_wb(magenta.astype(np.float32))["tint"] < -60


def test_mi_estilo_de_punta_a_punta(client, dng, tmp_path, sin_estilo):
    # tu final: el RAW con tu edición, exportado a JPG con otro nombre (como lo deja Lightroom)
    lin = raw.preview(dng, long_edge=style.EDGE)
    fin = D.develop(lin, St.to_settings({**St.auto_numbers(lin), **MI_ESTILO}))
    jpg = tmp_path / "PRUEBA_1-Editar.jpg"
    Image.fromarray(D.to_8bit(fin)).save(jpg, quality=95)

    r = client.post("/api/style/add", json={"paths": [str(dng), str(jpg)]}).json()
    assert r["raws"] == 1 and r["finals"] == 1
    _wait()
    st = client.get("/api/style").json()
    assert st["ready"] == 1 and st["pairs"][0]["name"] == "PRUEBA_1" and st["pairs"][0]["raw"] == "PRUEBA_1.dng"
    assert style.load_model() == {}            # todavía no aprendió

    assert client.post("/api/style/learn").status_code == 200
    _wait()
    st = client.get("/api/style").json()
    assert st["learned"] == 1 and st["pairs"][0]["learned"] and st["pending"] == 0
    m = style.load_model()["pairs"][0]
    # (la prueba es un RAW sintético de 300 px: solo lo robusto; la calidad se mide con tus fotos reales)
    assert m["params"]["saturation"] < -5 and len(m["params"]["curve"]) == 7

    # ✦ Auto en otra foto: lleva tu estilo (más cálida y menos saturada que por reglas)
    other = dng.with_name("PRUEBA_2.dng")
    styled = client.post("/api/auto", json={"path": str(other)}).json()
    assert styled["style"]["like"] == ["PRUEBA_1"] and len(styled["curve"]["points"]["rgb"]) == 9
    # se juzga cómo se ve (a la misma meta se puede llegar con distintos deslizadores)
    lin2 = raw.preview(other, long_edge=style.EDGE)
    plain = D.develop(lin2, St.to_settings(St.auto_numbers(lin2)))
    mine = D.develop(lin2, style.merge(S.defaults(), styled))
    chroma = lambda e: float((e.max(-1) - e.min(-1)).mean())   # noqa: E731
    assert chroma(mine) < chroma(plain) - 0.005

    # apagado: ✦ Auto vuelve a las reglas
    client.post("/api/style/config", json={"enabled": False})
    a = client.post("/api/auto", json={"path": str(other)}).json()
    assert "style" not in a and "temp" not in a["basic"]
    client.post("/api/style/config", json={"enabled": True})

    # a toda la tanda: no toca las que ya editaste
    recipes.save(dng, {"basic": {"exposure": 1}}, [{"label": "Importar", "settings": {}},
                                                   {"label": "Exposición +1,00", "settings": {"basic": {"exposure": 1}}}], 1)
    assert client.post("/api/style/apply", json={"folder": str(dng.parent)}).status_code == 200
    _wait()
    assert style.STATE["result"] == 1
    assert recipes.load(dng)["settings"]["basic"]["exposure"] == 1
    r2 = recipes.load(other)
    assert r2["history"][-1]["label"] == "✦ Mi estilo" and r2["settings"]["basic"]["temp"] == styled["basic"]["temp"]

    # quitar el par
    st = client.post("/api/style/delete", json={"name": "PRUEBA_1"}).json()
    assert st["pairs"] == [] and st["learned"] == 0


def test_final_recortado_aprende_igual(dng, sin_estilo):
    lin = raw.preview(dng, long_edge=style.EDGE)
    fin = D.develop(lin, St.to_settings({**St.base_numbers(lin), **MI_ESTILO}))
    h, w = fin.shape[:2]
    a = style.learn_pair(lin, fin)["params"]
    b = style.learn_pair(lin, fin[h // 6:, w // 8:])["params"]        # recortada: aprende lo mismo (más cálida, menos saturada)
    assert a["temp"] > 8 and b["temp"] > 8 and a["saturation"] < 0 and b["saturation"] < 0
