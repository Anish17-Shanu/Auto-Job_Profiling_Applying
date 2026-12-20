#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${1:-http://localhost:8000}"
EMAIL="${2:-admin@autojob.local}"
PASSWORD="${3:-ChangeMe123!}"

python3 - "$BASE_URL" "$EMAIL" "$PASSWORD" <<'PY'
import json
import sys
import urllib.request

base, email, password = sys.argv[1:4]


def request(path, data=None, token=None):
    body = json.dumps(data).encode() if data is not None else None
    headers = {"Content-Type": "application/json"} if body else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read())


health = request("/health")
ready = request("/ready")
if health.get("status") != "ok":
    sys.exit(f"API health check failed: {health}")
if ready.get("status") != "ready":
    sys.exit(f"API readiness check failed: {ready}")

login = request("/api/v1/auth/login", {"email": email, "password": password})
token = login["access_token"]
me = request("/api/v1/auth/me", token=token)
dashboard = request("/api/v1/dashboard", token=token)
jobs = request("/api/v1/jobs?limit=5", token=token)
sources = request("/api/v1/sources", token=token)
providers = request("/api/v1/jobs/providers", token=token)

print(f"Health:        {health['status']} (db: {health['database']})")
print(f"Ready:         {ready['status']}")
print(f"User:          {me['email']}")
print(f"Imported jobs: {dashboard.get('imported_jobs')}")
print(f"Candidates:    {dashboard.get('candidates')}")
print(f"Applications:  {dashboard.get('application_targets')} ({dashboard.get('submitted_applications')} submitted)")
print(f"Jobs page:     {len(jobs.get('items', []))} item(s) of {jobs.get('total')}")
print(f"Sources:       {len(sources)} connected")
print(f"Providers:     {len(providers)} available")
print("Smoke test completed.")
PY
