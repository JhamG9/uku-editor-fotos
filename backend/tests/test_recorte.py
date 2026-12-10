"""Recortar, girar 90° y voltear: la salida tiene el tamaño y la orientación correctos."""
import numpy as np

from uku.core import develop as D
from uku.core import settings as S


def _photo(h=40, w=60):
    """Una foto plana gris con una mancha roja arriba a la izquierda."""
    lin = np.full((h, w, 3), 0.18, np.float32)
    lin[2:8, 2:8] = (0.8, 0.02, 0.02)
    return lin


def _geo(**g):
    s = S.defaults()
    s["geometry"].update(g)
    for z in ("detail",):
        s[z]["sharpen"] = 0
        s[z]["nr_color"] = 0
    return s


def _red(img):
    """Dónde está la mancha roja (fila, columna) relativa al tamaño: 0-1."""
    m = (img[..., 0] - img[..., 1]) > 0.3
    ys, xs = np.nonzero(m)
    return ys.mean() / img.shape[0], xs.mean() / img.shape[1]


def test_sin_geometria_es_igual():
    lin = _photo()
    a = D.develop(lin, _geo())
    assert a.shape == (40, 60, 3)
    y, x = _red(a)
    assert y < 0.2 and x < 0.15


def test_girar_a_la_derecha():
    e = D.develop(_photo(), _geo(turn=1))
    assert e.shape == (60, 40, 3)                  # vertical
    y, x = _red(e)
    assert y < 0.15 and x > 0.8                    # arriba a la izquierda → arriba a la derecha


def test_girar_a_la_izquierda_y_de_cabeza():
    y, x = _red(D.develop(_photo(), _geo(turn=3)))
    assert y > 0.85 and x < 0.2                    # → abajo a la izquierda
    y, x = _red(D.develop(_photo(), _geo(turn=2)))
    assert y > 0.8 and x > 0.85                    # → abajo a la derecha


def test_voltear():
    y, x = _red(D.develop(_photo(), _geo(flip_h=1)))
    assert y < 0.2 and x > 0.85
    y, x = _red(D.develop(_photo(), _geo(flip_v=1)))
    assert y > 0.8 and x < 0.15


def test_recortar():
    e = D.develop(_photo(), _geo(crop_l=0.0, crop_t=0.0, crop_r=0.5, crop_b=0.5))
    assert e.shape == (20, 30, 3)
    y, x = _red(e)
    assert y < 0.4 and x < 0.3
    # el recorte va en el cuadro ya girado
    e = D.develop(_photo(), _geo(turn=1, crop_l=0.5, crop_t=0.0, crop_r=1.0, crop_b=0.25))
    assert e.shape == (15, 20, 3) and _red(e)[1] > 0.5


def test_recetas_viejas_y_valores_raros():
    s = S.normalize({"geometry": {"rotate": 3}})
    assert s["geometry"]["turn"] == 0 and s["geometry"]["crop_r"] == 1.0
    s = S.normalize({"geometry": {"turn": 5, "flip_h": True, "crop_l": 0.6, "crop_r": 0.6}})
    assert s["geometry"]["turn"] == 1 and s["geometry"]["flip_h"] == 1
    assert s["geometry"]["crop_l"] == 0.0 and s["geometry"]["crop_r"] == 1.0    # recorte vacío: sin recorte


def test_exportar_sale_recortada_y_girada(dng, tmp_path):
    from PIL import Image

    from uku.services import export
    s = _geo(turn=1, crop_l=0.0, crop_t=0.0, crop_r=1.0, crop_b=0.5)
    r = export.export_jpeg(dng, s, folder=tmp_path)
    im = Image.open(r["out"])
    assert im.size == (400, 300) == (r["width"], r["height"])      # 600 × 400 girada → 400 × 600, la mitad de arriba
