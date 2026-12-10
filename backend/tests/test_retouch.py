"""Pincel corrector: corregir y clonar sobre el lineal, el origen automático y la API."""
import numpy as np

from uku.core import retouch
from uku.core import settings as S


def _scene(h=200, w=300, seed=1):
    """Un fondo con degradado y grano (como una pared o un cielo) y una mancha oscura en (150, 100)."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    base = (0.1 + 0.2 * x / w + 0.1 * y / h)[..., None] * np.array([1.0, 0.9, 0.7], np.float32)
    base = base * (1 + 0.05 * rng.standard_normal((h, w, 1)).astype(np.float32))
    dirty = base.copy()
    d = np.hypot(x - 150, y - 100)
    dirty *= (1 - 0.8 * np.clip(7 - d, 0, 1))[..., None]
    return base, dirty


def _err(a, b):
    r = (slice(90, 111), slice(140, 161))
    return float(np.abs(np.log2(a[r].mean((0, 1))) - np.log2(b[r].mean((0, 1)))).max())


def test_normaliza_los_trazos():
    s = retouch.normalize([{"pts": [[0.5, 0.5]], "r": 9, "mode": "raro"}, {"pts": []}, "basura", {"pts": "x"}])
    assert len(s) == 1 and s[0]["mode"] == "heal" and s[0]["r"] == 0.25 and s[0]["feather"] == 50
    assert S.normalize({"retouch": [{"pts": [[0.1, 0.2]], "r": 0.01}]})["retouch"][0]["pts"] == [[0.1, 0.2]]
    assert S.defaults()["retouch"] == []


def test_corregir_quita_la_mancha_con_origen_automatico():
    base, dirty = _scene()
    sp = retouch.normalize([{"pts": [[150.5 / 300, 100.5 / 200]], "r": 10 / 300}])[0]
    dx, dy = retouch.find_source(dirty, sp)
    assert abs(dx * 300) + abs(dy * 200) > 15            # no copia desde encima de la mancha
    out = retouch.apply(dirty, [{**sp, "dx": dx, "dy": dy}])
    assert _err(dirty, base) > 0.3 and _err(out, base) < 0.05
    assert np.array_equal(out[:50], dirty[:50])          # lejos del trazo no cambia nada
    assert not np.array_equal(out, dirty) and np.array_equal(dirty, _scene()[1])   # no toca la original


def test_corregir_empata_el_tono_y_clonar_no():
    # el origen está en una zona más clara: corregir lo empata con el borde, clonar lo copia tal cual
    base, dirty = _scene()
    sp = retouch.normalize([{"pts": [[150.5 / 300, 100.5 / 200]], "r": 10 / 300, "dx": 120 / 300, "dy": 0}])[0]
    heal = retouch.apply(dirty, [sp])
    clone = retouch.apply(dirty, [{**sp, "mode": "clone"}])
    assert _err(heal, base) < 0.05 < _err(clone, base)


def test_rellenar_es_suave():
    known = np.ones((40, 40), bool)
    known[10:30, 10:30] = False
    y, x = np.mgrid[0:40, 0:40].astype(np.float32)
    v = (x / 40)[..., None]
    f = retouch.fill(v, known)
    assert np.allclose(f[known], v[known]) and np.abs(f - v).max() < 0.15


def test_api_parche_y_origen(client, dng):
    sp = {"pts": [[0.5, 0.5]], "r": 0.02}
    r = client.post("/api/retouch/source", json={"path": str(dng), "spot": sp})
    assert r.status_code == 200, r.text
    sp = {**sp, **r.json()}
    r = client.post("/api/retouch", json={"path": str(dng), "prev": [], "retouch": [sp]})
    assert r.status_code == 200, r.text
    w, h = int(r.headers["X-Width"]), int(r.headers["X-Height"])
    x, y = map(int, r.headers["X-At"].split(","))
    assert 0 < w < 600 and 0 < h < 400 and x > 0 and y > 0
    assert len(r.content) == w * h * 8 * 2              # dos texturas RGBA float16
    r = client.post("/api/retouch", json={"path": str(dng), "prev": [sp], "retouch": [sp]})
    assert r.headers["X-Width"] == "0"                   # nada cambió
    client.post("/api/retouch", json={"path": str(dng), "prev": [sp], "retouch": []})


def test_exportar_con_trazos(client, dng):
    sp = {"pts": [[0.5, 0.5]], "r": 0.02, "dx": 0.2, "dy": 0.0, "mode": "clone"}
    r = client.post("/api/recipe", json={"path": str(dng), "settings": {"retouch": [sp]}})
    assert r.status_code == 200, r.text
    r = client.post("/api/export", json={"path": str(dng)})
    assert r.status_code == 200, r.text


def test_quitar_con_ia_usa_el_relleno_y_lo_guarda(monkeypatch, tmp_path):
    from uku.ai import lama
    from uku.services import ai
    calls = []

    def fake(rgb, hole):                       # en vez de LaMa: rellena con el promedio de alrededor
        calls.append(rgb.shape)
        out = rgb.copy()
        out[hole] = rgb[~hole].mean(0)
        return out[::2, ::2]                   # a menor escala, como el modelo
    monkeypatch.setattr(lama, "fill_lowres", fake)
    monkeypatch.setattr(ai, "CACHE", tmp_path)
    monkeypatch.setattr(ai, "ready", lambda: True)
    ai._mem.clear()
    base, dirty = _scene()
    sp = retouch.normalize([{"mode": "ai", "id": "abc", "pts": [[150.5 / 300, 100.5 / 200]], "r": 10 / 300,
                             "feather": 0}])[0]
    assert sp["id"] == "abc" and sp["mode"] == "ai"
    ai.prepare(dirty, sp)
    out = retouch.apply(dirty, [sp])
    assert len(calls) == 1 and list(tmp_path.glob("*.npy"))     # se calculó una vez y quedó guardado
    assert _err(out, base) < _err(dirty, base) / 3
    ai._mem.clear()
    retouch.apply(dirty, [sp])
    assert len(calls) == 1                                        # leído de la caché, sin volver a calcular


def test_estado_de_la_ia(client):
    r = client.get("/api/ai")
    assert r.status_code == 200 and {"ready", "torch", "model", "setup"} <= set(r.json())
