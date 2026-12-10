"""Series (fotos tomadas seguidas) y aprender de lo que corriges en Uku."""
import time

import numpy as np
from PIL import Image

from uku.core import develop as D
from uku.core import raw
from uku.core import settings as S
from uku.core import style as St
from uku.services import recipes, series, style
from tests.conftest import write_dng


def _rec(f, label_auto, auto, now):
    recipes.save(f, now, [{"label": "Importar", "settings": S.defaults()}, {"label": label_auto, "settings": auto},
                          {"label": "Temperatura", "settings": now}], 2)


def test_serie_por_hora_de_toma(tmp_path, monkeypatch):
    a, b, c, d = (write_dng(tmp_path / f"S{i}.dng", 40, 60) for i in range(4))
    horas = {a: 0.0, b: 70.0, c: 150.0, d: 900.0}           # a, b y c seguidas (menos de 2 min entre una y otra)
    monkeypatch.setattr(series, "capture_time", lambda p: horas.get(p))
    assert series.of(b) == [a, b, c] and series.of(d) == [d]


def test_pasar_correccion_a_la_serie(tmp_path, monkeypatch):
    a, b, c = (write_dng(tmp_path / f"S{i}.dng", 40, 60) for i in range(3))
    horas = {a: 0.0, b: 30.0, c: 5000.0}
    monkeypatch.setattr(series, "capture_time", lambda p: horas.get(p))
    auto = S.normalize({"basic": {"exposure": 1, "temp": 10}})
    now = S.normalize({"basic": {"exposure": 1, "temp": 18, "highlights": -20},
                       "geometry": {"crop_l": 0.1}, "hsl": {"hue": [0, 0, 12, 0, 0, 0, 0, 0]}})
    _rec(a, "✦ Mi estilo", auto, now)
    c_ = series.correction(a)
    assert c_["delta"]["basic"] == {"temp": 8, "highlights": -20} and "geometry" not in c_["delta"]

    # b no estaba editada: primero su propio ✦ Auto, encima tu corrección; c no es de la serie
    r = series.apply(a, auto=lambda f: (S.normalize({"basic": {"temp": -4, "exposure": 0.5}}), "✦ Mi estilo"))
    assert r["applied"] == ["S1.dng"]
    rb = recipes.load(b)
    assert rb["settings"]["basic"]["temp"] == 4 and rb["settings"]["basic"]["highlights"] == -20
    assert rb["settings"]["basic"]["exposure"] == 0.5 and rb["settings"]["hsl"]["hue"][2] == 12
    assert rb["settings"]["geometry"]["crop_l"] == 0               # el recorte no se pasa
    assert [h["label"] for h in rb["history"]] == ["Importar", "✦ Mi estilo", "Corrección de S0"]
    assert not recipes.load(c)["edited"]
    # sin correcciones no hay nada que pasar
    recipes.save(a, auto, [{"label": "Importar", "settings": S.defaults()}, {"label": "✦ Auto", "settings": auto}], 1)
    assert series.correction(a) is None


def test_aprende_de_lo_que_corriges(client, dng, tmp_path):
    style.delete(None)
    try:
        lin = raw.preview(dng, long_edge=style.EDGE)
        fin = D.develop(lin, St.to_settings({**St.auto_numbers(lin), "temp": 20}))
        jpg = tmp_path / "PRUEBA_1.jpg"
        Image.fromarray(D.to_8bit(fin)).save(jpg, quality=95)
        style.add([str(dng), str(jpg)])
        for _ in range(300):
            if not style.STATE["running"]:
                break
            time.sleep(0.1)
        assert sorted(f.name for f in style.ORIG.iterdir()) == ["PRUEBA_1.json", "PRUEBA_1.npy"], style.STATE
        style.learn()
        for _ in range(600):
            if not style.STATE["running"]:
                break
            time.sleep(0.1)
        assert style.status()["learned"] == 1, (style.STATE, style.load_model())

        # en Uku: ✦ Mi estilo y después la corriges a mano (más fría)
        other = dng.with_name("PRUEBA_2.dng")
        auto = S.normalize({"basic": {"temp": 10}})
        _rec(other, "✦ Mi estilo", auto, S.normalize({"basic": {"temp": -30}}))
        assert style.learn_edit(other, wait=True)
        st = style.status()
        assert st["learned"] == 2 and st["from_uku"] == 1 and st["last_edit"]["name"] == "PRUEBA_2.dng"
        m = {p["name"]: p for p in style.load_model()["pairs"]}
        assert m["uku-PRUEBA_2"]["params"]["temp"] < m["PRUEBA_1"]["params"]["temp"]   # aprendió que la quieres fría
        assert np.isfinite(m["uku-PRUEBA_2"]["loss"])

        # volviste a ✦ Auto: deja de ser un ejemplo
        recipes.save(other, auto, [{"label": "Importar", "settings": S.defaults()}, {"label": "✦ Auto", "settings": auto}], 1)
        assert not style.learn_edit(other)
        assert style.status()["from_uku"] == 0
    finally:
        style.delete(None)
