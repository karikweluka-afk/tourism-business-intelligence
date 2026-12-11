# Tourism Business Intelligence

A self-hostable website audit and monitoring MVP for tour operators, safari companies, hotels and destination businesses.

## Features
- Public website audit with bounded fetches and basic SEO, metadata, heading, image-alt, canonical and performance checks.
- SSRF-oriented URL/IP checks, redirect validation, response-size and timeout limits.
- Persisted audit history in SQLite; JSON API and HTML dashboard.
- CSV export of audit history.
- No paid API or AI provider required.

## Run locally
Python 3.11+
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```
Open http://127.0.0.1:8000 and /docs.

Set `DATABASE_PATH` and a long random `API_KEY` in the environment. Send it as the `x-api-key` header to create audits and read private audit history. The built-in page prompts for the key. Change `DATABASE_PATH` to change the SQLite file. Set `MAX_FETCH_BYTES` and `FETCH_TIMEOUT_SECONDS` to tune limits.

## Important boundaries
This is an MVP audit, not a substitute for a full crawler, Lighthouse, legal review or a security scanner. It scans one URL per audit. It does not guarantee search ranking improvements. Run it only against websites you are authorised to assess. For production, place it behind HTTPS, authentication, tenant isolation, rate limiting, a job queue and a hardened outbound-fetch proxy. The IP validation is defense-in-depth; production deployments should enforce egress restrictions at network level too.

## API
- `POST /api/audits` JSON: `{"url":"https://example.com"}`
- `GET /api/audits`
- `GET /api/audits/{id}`
- `GET /api/export.csv`
