"""Subir fotos a Uku (copia verificada) y liberar espacio."""
import shutil

import pytest

from conftest import write_dng
from uku import config
from uku.services import disk, photos, uploads


@pytest.fixture
def tarjeta(tmp_path):
    """Una «tarjeta» con dos RAW, un video y archivos ocultos de macOS."""
    dcim = tmp_path / "DCIM" / "100MSDCF"
    dcim.mkdir(parents=True)
    write_dng(dcim / "DSC0001.dng")
    write_dng(dcim / "DSC0002.dng", h=200, w=300)
    (dcim / "C0001.MP4").write_bytes(b"video")
    (dcim / "._DSC0001.dng").write_bytes(b"basura de macOS")
    (tmp_path / ".Trashes").mkdir()
    (tmp_path / ".Trashes" / "DSC9999.dng").write_bytes(b"x")
    yield tmp_path
    shutil.rmtree(config.FOTOS, ignore_errors=True)
    config.FOTOS.mkdir()


def test_plan(tarjeta):
    p = uploads.plan([str(tarjeta)], "Las Moyas")
    assert p["count"] == 2 and p["videos"] == 1 and p["already"] == 0 and p["ok"]
    assert p["folder"].endswith("Fotos/Las Moyas") and not p["inside"]


def test_sube_verifica_y_no_repite(tarjeta):
    up = uploads.Uploader()
    st = up.start([str(tarjeta)], "Las Moyas", wait=True)
    assert st["status"] == "listo" and st["copied"] == 2 and st["errors"] == []
    dest = config.FOTOS / "Las Moyas"
    for name in ("DSC0001.dng", "DSC0002.dng"):
        src = next(tarjeta.rglob(name))
        assert (dest / name).read_bytes() == src.read_bytes()
        assert (dest / name).stat().st_mtime == src.stat().st_mtime        # conserva la fecha de la foto
    assert not list(dest.glob("*.parcial")) and not (dest / "C0001.MP4").exists()
    again = up.start([str(tarjeta)], "Las Moyas", wait=True)               # otra vez: nada que copiar
    assert again["copied"] == 0 and again["skipped"] == 2 and again["status"] == "listo"
    assert uploads.plan([str(tarjeta)], "Las Moyas")["already"] == 2
    t = uploads.tandas()
    assert t[0]["name"] == "Las Moyas" and t[0]["count"] == 2


def test_mismo_nombre_distinta_foto_no_pisa(tarjeta, tmp_path):
    dest = config.FOTOS / "T"
    dest.mkdir(parents=True)
    (dest / "DSC0001.dng").write_bytes(b"otra foto")
    uploads.Uploader().start([str(next(tarjeta.rglob("DSC0001.dng")))], "T", wait=True)
    assert (dest / "DSC0001.dng").read_bytes() == b"otra foto" and (dest / "DSC0001_2.dng").exists()


def test_copia_danada_se_detecta(tarjeta, monkeypatch):
    real = uploads._hash
    monkeypatch.setattr(uploads, "_hash", lambda p: "dañada" if p.name.endswith(".parcial") else real(p))
    st = uploads.Uploader().start([str(tarjeta)], "T", wait=True)
    assert st["status"] == "con errores" and len(st["errors"]) == 2 and not st["safe_to_format"]
    assert not list((config.FOTOS / "T").glob("*"))        # ni la copia ni el .parcial quedan


def test_sin_espacio_no_empieza(tarjeta, monkeypatch):
    monkeypatch.setattr(disk, "free", lambda path=None: config.MARGIN)       # justo el margen: no cabe nada
    with pytest.raises(ValueError, match="No hay espacio"):
        uploads.Uploader().start([str(tarjeta)], "T")


def test_tarjeta_se_puede_formatear_solo_si_todo_salio(monkeypatch, tarjeta):
    monkeypatch.setattr(uploads, "card_name", lambda files: "SONY")
    st = uploads.Uploader().start([str(tarjeta)], "T", wait=True)
    assert st["safe_to_format"] is True and st["card"] == "SONY"


def test_api_subir_y_liberar_espacio(client, tarjeta):
    import time
    r = client.post("/api/upload", json={"paths": [str(tarjeta)], "tanda": "Viaje"})
    assert r.status_code == 200, r.text
    for _ in range(100):
        st = client.get("/api/upload").json()
        if st["status"] != "subiendo":
            break
        time.sleep(0.05)
    assert st["status"] == "listo"
    a, b = (config.FOTOS / "Viaje" / n for n in ("DSC0001.dng", "DSC0002.dng"))
    for f in (a, b):
        client.post("/api/open", json={"path": str(f)})
        client.get("/api/thumb", params={"path": str(f)})
    assert (photos.preview_file(a)).exists() and (photos.preview_file(b)).exists()
    r = client.post("/api/space/free", json={"keep": [str(a)]}).json()     # a está abierta: se conserva
    assert r["freed"] > 0 and r["free"] > 0
    assert (photos.preview_file(a)).exists()
    assert not (photos.preview_file(b)).exists()
    assert a.exists() and b.exists()                                        # las fotos nunca se tocan
    assert client.get("/api/tandas").json()["tandas"][0]["name"] == "Viaje"
    sp = client.get("/api/space").json()
    assert sp["fotos"] > 0 and {"free", "cache", "exports", "margin"} <= sp.keys()
    assert client.post("/api/upload", json={"paths": [str(tarjeta / "nada")]}).status_code == 400
