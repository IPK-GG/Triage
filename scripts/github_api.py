"""Tiny GitHub API helper for repository maintenance.

Token resolution order:
1. GITHUB_TOKEN / GH_TOKEN environment variable
2. ~/.triage/github_token (created by the device-flow authorization, never committed)

Usage:
    python scripts/github_api.py GET /repos/IPK-GG/Triage
    python scripts/github_api.py PUT /repos/IPK-GG/Triage/pulls/1/merge '{"merge_method":"squash"}'
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

TOKEN_FILE = Path.home() / ".triage" / "github_token"


def get_token() -> str:
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    raise SystemExit(f"no GitHub token: set GITHUB_TOKEN or create {TOKEN_FILE}")


def api(method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "triage-github-helper",
        "Authorization": f"Bearer {token or get_token()}",
    }
    if data:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        "https://api.github.com" + path, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read().decode()
            return response.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:500]


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    method, path = argv[1], argv[2]
    body = json.loads(argv[3]) if len(argv) > 3 else None
    status, payload = api(method, path, body)
    print(status)
    print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000] if not isinstance(payload, str) else payload)
    return 0 if status < 400 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
