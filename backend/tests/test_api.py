from uku import __version__


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "version": __version__}


def test_home_sirve_html(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert r.headers["cache-control"] == "no-store"


def test_archivo_inexistente_da_error_json(client):
    r = client.get("/no-existe.png")
    assert r.status_code == 404
    assert "error" in r.json()


def test_no_sale_de_la_carpeta_de_la_interfaz(client):
    assert client.get("/..%2Fpackage.json").status_code == 404
