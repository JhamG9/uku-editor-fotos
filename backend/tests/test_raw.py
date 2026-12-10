"""Lectura del RAW con el DNG sintético: sale lo que hay en la escena, en lineal."""
import numpy as np
import pytest

from conftest import GREY_PATCH, HOT_PATCH, RED_PATCH
from uku.core import raw


def center(img, patch):
    return img[patch][10:-10, 10:-10].reshape(-1, 3).mean(axis=0)


def test_decode_es_lineal_y_completo(dng):
    img = raw.decode(dng)
    assert img.shape == (400, 600, 3) and img.dtype == np.float32
    red = center(img, RED_PATCH)
    assert red[0] > 5 * red[1] and red[0] > 5 * red[2]          # el parche rojo sale rojo
    grey = center(img, GREY_PATCH)
    assert np.ptp(grey) < 0.02 * grey.mean()                     # el gris sale neutro
    np.testing.assert_allclose(center(img, HOT_PATCH), 1.0, atol=0.02)   # lo quemado llega justo al blanco


def test_media_resolucion(dng):
    assert raw.decode(dng, half=True).shape == (200, 300, 3)


def test_vista_previa_achica_al_lado_mayor(dng):
    assert raw.preview(dng, long_edge=150).shape == (100, 150, 3)
    assert raw.preview(dng).shape == (400, 600, 3)               # el RAW entero; ya es menor que 2560: no se agranda


def test_archivo_que_no_es_raw(tmp_path):
    f = tmp_path / "falso.ARW"
    f.write_bytes(b"esto no es un raw" * 100)
    with pytest.raises(raw.RawUnsupported, match="tools/rawpy/compilar.sh"):
        raw.decode(f)


def test_is_raw(tmp_path):
    assert raw.is_raw(tmp_path / "a.ARW") and raw.is_raw(tmp_path / "b.dng")
    assert not raw.is_raw(tmp_path / "c.jpg") and not raw.is_raw(tmp_path / "._d.ARW")
