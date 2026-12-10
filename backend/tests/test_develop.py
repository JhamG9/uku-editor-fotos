"""Las fórmulas del revelado, con números conocidos."""
import numpy as np

from uku.core import develop


def test_srgb_encode_valores_conocidos():
    v = develop.srgb_encode(np.array([0.0, 0.0031308, 0.18, 0.5, 1.0, 2.0]))
    np.testing.assert_allclose(v, [0.0, 0.04045, 0.4613, 0.7354, 1.0, 1.0], atol=2e-4)


def test_gris_sigue_gris():
    # las filas de la matriz suman 1: un gris neutro de Rec.2020 es el mismo gris en sRGB
    np.testing.assert_allclose(develop.REC2020_TO_SRGB.sum(axis=1), 1.0, atol=1e-4)
    out = develop.develop(np.full((2, 2, 3), 0.18, np.float32), {"basic": {"profile": "lineal"}})
    np.testing.assert_allclose(out, 0.4613, atol=2e-3)
    out = develop.develop(np.full((4, 4, 3), 0.18, np.float32))          # con el perfil Uku: sigue gris
    np.testing.assert_allclose(out[..., 0], out[..., 1], atol=1e-5)
    np.testing.assert_allclose(out[..., 2], out[..., 1], atol=1e-5)


def test_exposicion_un_paso_duplica_la_luz():
    lin = np.full((1, 1, 3), 0.1, np.float32)
    a = develop.develop(lin, {"basic": {"exposure": 1.0}})
    b = develop.develop(lin * 2)
    np.testing.assert_allclose(a, b, atol=1e-6)


def test_histograma():
    img = np.zeros((10, 10, 3), np.float32)
    img[:5] = 1.0
    h = develop.histogram(img)
    assert len(h["r"]) == len(h["l"]) == 256
    assert sum(h["r"]) == h["pixels"] == 100
    assert h["r"][0] == 50 and h["r"][255] == 50
    assert h["clip_low"] == 0.5 and h["clip_high"] == 0.5


def test_a_8_y_16_bits():
    img = np.array([[[0.0, 0.5, 1.0]]], np.float32)
    assert develop.to_8bit(img).tolist() == [[[0, 128, 255]]]
    assert develop.to_16bit(img).tolist() == [[[0, 32768, 65535]]]
