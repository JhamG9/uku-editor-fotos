"""Cada control del revelado hace lo que dice, con una imagen sintética (degradado de grises y colores)."""
import numpy as np
import pytest

from uku.core import develop as D
from uku.core import settings as S


@pytest.fixture(scope="module", autouse=True)
def escala():
    # los radios de las guías son para fotos de 2560 px; aquí la foto mide 144: se escalan igual
    old = D.REF_EDGE
    D.REF_EDGE = 144
    yield
    D.REF_EDGE = old


@pytest.fixture(scope="module")
def lin(escala):
    h, w = 96, 144
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :].repeat(h, 0)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None].repeat(w, 1)
    img = np.stack([x ** 2.2 * 0.9, x ** 2.2 * 0.6 + 0.02 * y, (1 - x) ** 2.2 * 0.5 * y], -1)
    rng = np.random.default_rng(1)
    img += rng.normal(0, 0.004, img.shape).astype(np.float32)      # algo de ruido para enfoque y reducción
    img[40:56, 60:84] = [0.6, 0.1, 0.08]                             # un parche rojo
    return np.clip(img, 0, None).astype(np.float32)


@pytest.fixture(scope="module")
def gd(lin, escala):
    return D.guides(lin)


def dev(lin, gd, **panels):
    return D.render(lin, gd, panels)


def luma(e):
    return float((e @ D.LUMA709).mean())


def test_ajustes_por_defecto_y_rangos():
    s = S.normalize({"basic": {"exposure": 99, "contrast": "x", "nuevo": 1, "treatment": "sepia"},
                     "hsl": {"hue": [500, -500]}, "curve": {"points": {"rgb": [[0.5, 0.7]]}}})
    assert s["basic"]["exposure"] == 5 and s["basic"]["contrast"] == 0 and "nuevo" not in s["basic"]
    assert s["basic"]["treatment"] == "color"
    assert s["hsl"]["hue"] == [100, -100, 0, 0, 0, 0, 0, 0]
    assert s["curve"]["points"]["rgb"] == [[0.0, 0.7], [0.5, 0.7], [1.0, 0.7]]
    assert S.normalize(None) == S.defaults() == S.normalize(S.defaults())
    sch = S.schema()
    assert [p["title"] for p in sch["panels"]][:3] == ["Básicos", "Curva de tonos", "Mezcla de colores"]
    assert len(sch["hsl_colors"]) == 8 and len(sch["panels"]) == 9


@pytest.mark.parametrize("panel,key,value,expect", [
    ("basic", "exposure", 1.0, "+"), ("basic", "exposure", -1.0, "-"),
    ("basic", "contrast", 80, "spread"), ("basic", "contrast", -80, "narrow"),
    ("basic", "shadows", 80, "+"), ("basic", "highlights", -80, "-"),
    ("basic", "whites", 60, "+"), ("basic", "blacks", -60, "-"),
    ("basic", "dehaze", 60, "-"), ("curve", "lights", 80, "+"), ("curve", "darks", -80, "-"),
    ("effects", "vignette", -80, "-"), ("optics", "vignetting", 80, "+"),
])
def test_controles_de_tono(lin, gd, panel, key, value, expect):
    a = dev(lin, gd)
    b = dev(lin, gd, **{panel: {key: value}})
    la, lb = luma(a), luma(b)
    if expect == "+":
        assert lb > la + 0.005
    elif expect == "-":
        assert lb < la - 0.005
    else:
        sa, sb = float((a @ D.LUMA709).std()), float((b @ D.LUMA709).std())
        assert (sb > sa * 1.05) if expect == "spread" else (sb < sa * 0.95)


def sat(e):
    return float((e.max(-1) - e.min(-1)).mean())


def test_color(lin, gd):
    a = dev(lin, gd)
    assert sat(dev(lin, gd, basic={"saturation": 60})) > sat(a) * 1.05
    assert sat(dev(lin, gd, basic={"saturation": -100})) < 0.01
    assert sat(dev(lin, gd, basic={"vibrance": 60})) > sat(a)
    bw = dev(lin, gd, basic={"treatment": "bw"})
    assert np.abs(bw[..., 0] - bw[..., 2]).max() < 1e-5
    warm = dev(lin, gd, basic={"temp": 60})
    assert (warm[..., 0] - warm[..., 2]).mean() > (a[..., 0] - a[..., 2]).mean() + 0.02


def test_mezcla_de_colores_solo_toca_su_color(lin, gd):
    a = dev(lin, gd)
    b = dev(lin, gd, hsl={"sat": [-100, 0, 0, 0, 0, 0, 0, 0]})        # rojos sin saturación
    patch = (slice(42, 54), slice(62, 82))
    assert sat(b[patch]) < sat(a[patch]) * 0.3
    h = D.rgb2hsv(a)[0]
    lejos = (h > 120) & (h < 225)                                     # verdes y azules: ni se enteran
    assert lejos.sum() > 100
    np.testing.assert_allclose(b[lejos], a[lejos], atol=2e-3)


def test_gradacion_y_calibracion(lin, gd):
    a = dev(lin, gd)
    b = dev(lin, gd, grading={"shadows": {"hue": 220, "sat": 80, "lum": 0}})
    dark = a @ D.LUMA709 < 0.25
    assert (b[..., 2] - a[..., 2])[dark].mean() > 0.01               # sombras más azules
    np.testing.assert_allclose(D.calibration_matrix(S.defaults()["calibration"]), np.eye(3), atol=1e-7)
    m = D.calibration_matrix({**S.defaults()["calibration"], "red_hue": 50, "blue_sat": -40})
    np.testing.assert_allclose(m.sum(1), 1, atol=1e-6)                 # el blanco sigue blanco


def test_curvas():
    ident = D.curve_lut([[0, 0], [1, 1]])
    np.testing.assert_allclose(ident, np.linspace(0, 1, 256), atol=1e-6)
    s = D.curve_lut([[0, 0], [0.25, 0.15], [0.75, 0.85], [1, 1]])
    assert np.all(np.diff(s) >= -1e-7) and s[64] < 0.25 and s[191] > 0.75   # curva en S, monótona
    x = np.array([-0.1, 0.0, 0.5, 1.0, 1.3], np.float32)
    np.testing.assert_allclose(D.lut_apply(ident, x), x, atol=1e-6)        # fuera de 0-1 sigue la recta


def test_detalle(lin, gd):
    def rough(e):
        y = e @ D.LUMA709
        return float(np.abs(np.diff(y, axis=1)).mean())
    base = dev(lin, gd, detail={"sharpen": 0, "nr_color": 0})
    assert rough(dev(lin, gd, detail={"sharpen": 150, "nr_color": 0})) > rough(base) * 1.1
    assert rough(dev(lin, gd, detail={"sharpen": 0, "nr_color": 0, "nr_luma": 100})) < rough(base) * 0.9
    assert rough(dev(lin, gd, basic={"texture": 100})) > rough(dev(lin, gd))
    assert rough(dev(lin, gd, basic={"clarity": -100})) != rough(dev(lin, gd))


def test_geometria(lin, gd):
    a = dev(lin, gd)
    b = dev(lin, gd, geometry={"scale": 100.0000001})                  # casi identidad pero por el camino lento
    np.testing.assert_allclose(a[2:-2, 2:-2], b[2:-2, 2:-2], atol=2e-3)
    r = dev(lin, gd, geometry={"rotate": 10})
    assert r[0, 0].max() == 0 and r.shape == a.shape                    # la esquina queda fuera de la foto
    z = dev(lin, gd, geometry={"scale": 150})
    assert z[0, 0].max() > 0 and not np.allclose(z, a, atol=0.02)


def test_grano_determinista(lin, gd):
    a = dev(lin, gd, effects={"grain": 60})
    b = dev(lin, gd, effects={"grain": 60})
    assert np.array_equal(a, b) and not np.allclose(a, dev(lin, gd), atol=0.005)


def test_auto_aclara_una_foto_oscura(lin, gd):
    s = D.auto(lin * 0.1)
    assert s["basic"]["exposure"] > 1.5
    assert luma(D.render(lin * 0.1, D.guides(lin * 0.1), s)) > luma(D.render(lin * 0.1, D.guides(lin * 0.1), {}))


def test_misma_imagen_a_otra_resolucion(lin):
    # la vista previa y la exportación se ven igual: las guías se escalan con el tamaño
    s = {"basic": {"clarity": 60, "texture": 40, "dehaze": 30}}
    small = D.develop(lin[::2, ::2], s)
    big = D.develop(lin, s)[::2, ::2]
    assert abs(luma(small) - luma(big)) < 0.01
