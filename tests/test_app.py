import app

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
