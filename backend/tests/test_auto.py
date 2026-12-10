"""✦ Auto además del color: enderezar, quitar ruido, y las etiquetas Pendiente / Auto / Manual."""
import math

import numpy as np

from uku.core import autofix as A
from uku.core import develop as D
from uku.core import settings as S
from uku.services import recipes, style
from tests.conftest import write_dng


def _horizonte(deg: float, H=600, W=900):
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    t = math.radians(deg)
    d = np.clip((y - (H * 0.5 - (x - W / 2) * math.tan(t))) * math.cos(t) / 1.2, -30, 30)
    lin = (0.05 + 0.55 / (1 + np.exp(d)))[..., None] * np.ones(3, np.float32)
    return (lin * (1 + 0.03 * np.random.default_rng(0).standard_normal((H, W, 1)))).astype(np.float32)


def test_endereza_el_horizonte():
    lin = _horizonte(2.5)
    g = A.straighten(lin)
    assert g and abs(g["rotate"] - 2.5) < 0.2 and 0 < g["crop_l"] < 0.05 and g["crop_r"] == 1 - g["crop_l"]
    e = D.develop(lin, S.normalize({"geometry": {"rotate": g["rotate"]}}))
    assert abs(A.tilt(e[120:-120, 200:-200] + 1e-3)[0]) < 0.3          # queda derecho
    assert A.straighten(_horizonte(0.0)) is None                         # derecha: no se toca
    bosque = np.abs(D.gauss(np.random.default_rng(1).standard_normal((600, 900)).astype(np.float32), 3))
    assert A.straighten((bosque[..., None] * np.ones(3) + 0.02).astype(np.float32)) is None   # sin líneas: no se toca


def test_ruido_segun_iso():
    assert A.noise(None, 0) == {} and A.noise(200, 0)["nr_luma"] == 0
    assert 0 < A.noise(1600, 0)["nr_luma"] < A.noise(1600, 1.5)["nr_luma"] <= 45


def test_etiquetas(tmp_path):
    f = write_dng(tmp_path / "E.dng", 40, 60)
    assert recipes.status(recipes.load(f)) == "pendiente"
    auto = S.normalize({"basic": {"exposure": 1}})
    h = [{"label": "Importar", "settings": S.defaults()}, {"label": "✦ Auto", "settings": auto}]
    recipes.save(f, auto, h, 1)
    assert recipes.status(recipes.load(f)) == "auto"
    mine = S.normalize({"basic": {"exposure": 1.3}})
    recipes.save(f, mine, [*h, {"label": "Exposición", "settings": mine}], 2)
    assert recipes.status(recipes.load(f)) == "manual"


def test_tanda_no_pisa_las_manuales(tmp_path):
    a, b = write_dng(tmp_path / "A.dng", 60, 90), write_dng(tmp_path / "B.dng", 60, 90)
    mine = S.normalize({"basic": {"exposure": 1.3}})
    recipes.save(a, mine, [{"label": "Importar", "settings": S.defaults()}, {"label": "Exposición", "settings": mine}], 1)
    assert style.apply_folder(str(tmp_path), fix={"noise": True, "straighten": True})
    while style.STATE["running"]:
        pass
    assert style.STATE["result"] == 1 and not style.STATE["error"]
    assert recipes.load(a)["settings"] == mine                           # la tuya no se tocó
    rb = recipes.load(b)
    assert recipes.status(rb) == "auto" and rb["history"][-1]["label"].startswith("✦")


def test_auto_de_enderezar():
    assert abs(A.level(_horizonte(-3.2))["rotate"] + 3.2) < 0.2
    bosque = np.abs(D.gauss(np.random.default_rng(2).standard_normal((600, 900)).astype(np.float32), 3))
    assert A.level((bosque[..., None] * np.ones(3) + 0.02).astype(np.float32))["rotate"] is None
