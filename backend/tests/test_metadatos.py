"""Los datos de la foto (cámara, fecha, lente, GPS) llegan al JPG exportado."""
import io

from PIL import Image

from uku.core import metadata


def test_exportar_lleva_los_datos_de_la_camara(client, dng):
    other = dng.with_name("PRUEBA_2.dng")        # otra foto: la exportación de PRUEBA_1 la cuentan otras pruebas
    out = client.post("/api/export", json={"path": str(other)}).json()["out"]
    im = Image.open(out)
    e = im.getexif()
    assert e[0x010F] == "Uku" and e[0x0110] == "Prueba"          # la marca y el modelo del DNG
    assert e[0x0131] == "Uku" and e[0x0112] == 1
    assert e.get_ifd(metadata.EXIF_IFD)[0xA002] == im.width
    assert im.info.get("icc_profile")                             # con perfil sRGB


def test_gps_y_exposicion_van_al_jpg():
    meta = {"Make": "SONY", "Model": "ILCE-7M5", "DateTimeOriginal": "2026:08:16 10:13:39",
            "OffsetTimeOriginal": "-05:00", "ExposureTime": (1, 160), "FNumber": (13, 1), "ISOSpeedRatings": 1250,
            "FocalLength": (70, 1), "LensModel": "FE 28-70mm F3.5-5.6 OSS II",
            "GPSLatitudeRef": "N", "GPSLatitude": [(4, 1), (36, 1), (2150, 100)],
            "GPSLongitudeRef": "W", "GPSLongitude": [(74, 1), (3, 1), (3000, 100)],
            "GPSAltitudeRef": 0, "GPSAltitude": (3150, 1)}
    buf = io.BytesIO()
    Image.new("RGB", (40, 30)).save(buf, "JPEG", exif=metadata.exif(meta, 40, 30).tobytes())
    e = Image.open(io.BytesIO(buf.getvalue())).getexif()
    ex, gps = e.get_ifd(metadata.EXIF_IFD), e.get_ifd(metadata.GPS_IFD)
    assert e[0x0110] == "ILCE-7M5" and e[0x0132] == "2026:08:16 10:13:39"
    assert ex[0x9003] == "2026:08:16 10:13:39" and float(ex[0x829A]) == 1 / 160 and ex[0x8827] == 1250
    assert ex[0xA434] == "FE 28-70mm F3.5-5.6 OSS II"
    assert gps[1] == "N" and [float(v) for v in gps[2]] == [4, 36, 21.5] and gps[3] == "W"
    assert float(gps[6]) == 3150


def test_un_archivo_raro_no_rompe_nada(tmp_path):
    f = tmp_path / "x.ARW"
    f.write_bytes(b"no es un raw")
    assert metadata.read(f) == {}
    assert metadata.exif({}, 10, 10)[0x0131] == "Uku"
