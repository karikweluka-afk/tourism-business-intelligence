import app
from fastapi.testclient import TestClient

def test_health():
    assert app.health()["status"] == "ok"

def test_blocks_local_hosts():
    for url in ["http://127.0.0.1", "http://localhost", "http://10.0.0.2"]:
        try: app.safe_url(url)
        except ValueError: pass
        else: assert False, url

def test_rejects_non_http():
    try: app.safe_url("file:///etc/passwd")
    except ValueError: pass
    else: assert False

def test_audit_persists_findings(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", str(tmp_path / "audits.db"))
    html = b'<html><head><title>Safari tours</title><meta name="description" content="Explore Kenya with local safari guides."><meta name="viewport" content="width=device-width"><link rel="canonical" href="https://example.org/"></head><body><h1>Kenya safaris</h1><img src="lion.jpg" alt="Lion"></body></html>'
    monkeypatch.setattr(app, "fetch_page", lambda url: (200, "text/html", html, 42, "https://example.org/"))
    client = TestClient(app.app)
    created = client.post("/api/audits", headers={"x-api-key": app.API_KEY}, json={"url":"https://example.org/"})
    assert created.status_code == 200
    audit_id = created.json()["id"]
    fetched = client.get(f"/api/audits/{audit_id}", headers={"x-api-key": app.API_KEY})
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Safari tours"
    assert isinstance(fetched.json()["findings"], list)
