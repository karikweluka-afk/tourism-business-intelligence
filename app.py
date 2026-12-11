import csv, io, ipaddress, json, os, re, socket, sqlite3, time
from datetime import datetime, timezone
from urllib.parse import urlparse, urljoin
import requests
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, HttpUrl

DB = os.getenv("DATABASE_PATH", "./data/tourism_bi.db")
TIMEOUT = float(os.getenv("FETCH_TIMEOUT_SECONDS", "8"))
MAX_BYTES = int(os.getenv("MAX_FETCH_BYTES", "1500000"))
API_KEY = os.getenv("API_KEY", "development-key-change-me")

def require_api_key(key):
    import hmac
    if not hmac.compare_digest(key or "", API_KEY):
        raise HTTPException(401, "Valid x-api-key header required")
app = FastAPI(title="Tourism Business Intelligence", version="1.0.0")

def conn():
    os.makedirs(os.path.dirname(DB) or ".", exist_ok=True)
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS audits(
      id INTEGER PRIMARY KEY, url TEXT NOT NULL, created_at TEXT NOT NULL,
      status_code INTEGER, elapsed_ms INTEGER, title TEXT, description TEXT,
      score INTEGER NOT NULL, findings TEXT NOT NULL)""")
    return c

def public_host(host):
    if not host: raise ValueError("Missing hostname")
    if host.lower() == "localhost" or host.lower().endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local or internal hostnames are not allowed")
    try: ips = [ipaddress.ip_address(host)]
    except ValueError:
        try: ips = [ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
        except socket.gaierror: raise ValueError("Hostname could not be resolved")
    if not ips: raise ValueError("Hostname has no addresses")
    for ip in ips:
        if not ip.is_global: raise ValueError("Private, reserved or non-public IP addresses are not allowed")

def safe_url(raw):
    p = urlparse(raw)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Use a public http(s) URL without embedded credentials")
    public_host(p.hostname)
    return raw

def fetch_page(url):
    started = time.monotonic()
    current = safe_url(url)
    headers = {"User-Agent": "TourismBI-Audit/1.0 (+website quality audit)"}
    for _ in range(4):
        r = requests.get(current, headers=headers, timeout=TIMEOUT, allow_redirects=False, stream=True)
        if r.is_redirect or r.is_permanent_redirect:
            target = r.headers.get("location")
            r.close()
            if not target: raise ValueError("Invalid redirect")
            current = safe_url(urljoin(current, target))
            continue
        if int(r.headers.get("content-length", "0") or 0) > MAX_BYTES:
            r.close(); raise ValueError("Page exceeds configured size limit")
        data = bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                r.close(); raise ValueError("Page exceeds configured size limit")
        elapsed = int((time.monotonic()-started)*1000)
        return r.status_code, r.headers.get("content-type",""), bytes(data), elapsed, current
    raise ValueError("Too many redirects")

class AuditIn(BaseModel):
    url: HttpUrl

@app.get("/", response_class=HTMLResponse)
def home():
    return """<html><head><title>Tourism BI</title><style>body{font:16px system-ui;max-width:850px;margin:4rem auto;padding:0 1rem;background:#101820;color:#edf2f4}input,button{padding:12px;border-radius:8px}input{width:70%}a{color:#9bd1c7}</style></head><body><h1>Tourism Business Intelligence</h1><p>Audit a public tourism or hospitality website.</p><form id=f><input id=u type=url required placeholder=https://example.com><button>Run audit</button></form><pre id=o></pre><p><a href=/docs>API documentation</a> · <a href=/api/audits>Audit history</a></p><script>f.onsubmit=async e=>{e.preventDefault();o.textContent='Auditing…';let r=await fetch('/api/audits',{method:'POST',headers:{'Content-Type':'application/json','x-api-key':prompt('Enter API key')},body:JSON.stringify({url:u.value})});o.textContent=JSON.stringify(await r.json(),null,2)}</script></body></html>"""

@app.post("/api/audits")
def create_audit(payload: AuditIn, x_api_key: str | None = Header(default=None)):
    require_api_key(x_api_key)
    try:
        status, ctype, raw, elapsed, final_url = fetch_page(str(payload.url))
    except (ValueError, requests.RequestException) as e:
        raise HTTPException(400, str(e))
    if "html" not in ctype.lower(): raise HTTPException(415, "URL did not return HTML")
    soup = BeautifulSoup(raw, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    meta = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    description = (meta.get("content") or "").strip() if meta else ""
    h1 = soup.find_all("h1")
    images = soup.find_all("img")
    missing_alt = sum(not (i.get("alt") or "").strip() for i in images)
    canonical = soup.find("link", rel=lambda x: x and "canonical" in x)
    findings = []
    def check(ok, good, bad):
        findings.append({"status":"pass" if ok else "issue","message":good if ok else bad})
    check(200 <= status < 400, "Page returned a successful HTTP status", f"HTTP status: {status}")
    check(bool(title), "Title tag is present", "Missing title tag")
    check(10 <= len(title) <= 60, "Title length is within a practical range", f"Title length is {len(title)} characters")
    check(bool(description), "Meta description is present", "Missing meta description")
    check(50 <= len(description) <= 160, "Meta description length is within a practical range", f"Description length is {len(description)} characters")
    check(len(h1)==1, "Exactly one H1 was found", f"Found {len(h1)} H1 elements")
    check(bool(canonical), "Canonical link is present", "Missing canonical link")
    check(not images or missing_alt==0, "All images have alt attributes", f"{missing_alt} of {len(images)} images lack alt text")
    check(bool(soup.find("meta", attrs={"name":re.compile("^viewport$",re.I)})), "Viewport meta tag is present", "Missing viewport meta tag")
    score = round(100*sum(x["status"]=="pass" for x in findings)/len(findings))
    created = datetime.now(timezone.utc).isoformat()
    c=conn(); cur=c.execute("INSERT INTO audits(url,created_at,status_code,elapsed_ms,title,description,score,findings) VALUES(?,?,?,?,?,?,?,?)",
       (final_url,created,status,elapsed,title,description,score,json.dumps(findings))); aid=cur.lastrowid; c.commit(); c.close()
    return {"id":aid,"url":final_url,"created_at":created,"http_status":status,"elapsed_ms":elapsed,"title":title,"description":description,"score":score,"findings":findings}

@app.get("/api/audits")
def list_audits(x_api_key: str | None = Header(default=None)):
    require_api_key(x_api_key)
    c=conn(); rows=c.execute("SELECT id,url,created_at,status_code,elapsed_ms,title,score FROM audits ORDER BY id DESC LIMIT 100").fetchall(); c.close()
    return [dict(x) for x in rows]

@app.get("/api/audits/{audit_id}")
def get_audit(audit_id:int, x_api_key: str | None = Header(default=None)):
    require_api_key(x_api_key)
    c=conn(); row=c.execute("SELECT * FROM audits WHERE id=?",(audit_id,)).fetchone(); c.close()
    if not row: raise HTTPException(404,"Audit not found")
    d=dict(row); d["findings"]=json.loads(d["findings"]); return d

@app.get("/api/export.csv")
def export_csv(x_api_key: str | None = Header(default=None)):
    require_api_key(x_api_key)
    c=conn(); rows=c.execute("SELECT id,url,created_at,status_code,elapsed_ms,title,score FROM audits ORDER BY id DESC").fetchall(); c.close()
    out=io.StringIO(); w=csv.writer(out); w.writerow(["id","url","created_at","http_status","elapsed_ms","title","score"])
    for row in rows: w.writerow(list(row))
    return StreamingResponse(iter([out.getvalue()]),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=audits.csv"})

@app.get("/health")
def health(): return {"status":"ok"}
