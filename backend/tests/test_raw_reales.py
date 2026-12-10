"""Con los RAW reales de pruebas-raw/ (o UKU_PRUEBAS_RAW). Se saltan si no hay o si LibRaw no los lee."""
import time

import numpy as np
import pytest

from conftest import real_raws
from uku.core import raw
from uku.services import export

RAWS = real_raws()


def _decode_or_skip(p, **kw):
    try:
        return raw.decode(p, **kw)
    except raw.RawUnsupported as e:
        pytest.skip(str(e))


@pytest.mark.skipif(not RAWS, reason="no hay RAW reales en pruebas-raw/")
@pytest.mark.parametrize("p", RAWS, ids=lambda p: p.name)
def test_vista_previa_real(p):
    t = time.time()
    _decode_or_skip(p, half=True)
    lin = raw.preview(p)
    secs = time.time() - t
    assert max(lin.shape[:2]) <= raw.PREVIEW_EDGE and lin.min() >= 0
    assert 0.001 < float(np.median(lin)) < 0.9                     # ni negra ni quemada entera
    print(f"\n{p.name}: vista previa {lin.shape[1]}×{lin.shape[0]} en {secs:.1f} s")


@pytest.mark.skipif(not RAWS, reason="no hay RAW reales en pruebas-raw/")
def test_exportar_real(tmp_path):
    p = RAWS[0]
    _decode_or_skip(p, half=True)
    r = export.export_jpeg(p, folder=tmp_path)
    assert r["width"] * r["height"] > 10_000_000
    print(f"\n{p.name}: exportado {r['width']}×{r['height']} en {r['seconds']} s")
