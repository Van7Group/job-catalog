#!/usr/bin/env python3
"""Check every link in data.json, one light request per site. Changes nothing in the catalog.

Run: python tools/check_links.py          (about one minute)
Writes reports/links_<date>.json (not in git) and prints the links that need a look.

  hijacked  the page looks like gambling or pirate streaming
  dead      the domain does not resolve, or HTTP 404/410
  parked    the domain is expired or for sale
  moved     redirects to another domain
  error     TLS problem, server error or no answer: may be temporary, check again later
  blocked   the site refuses automated checks: open it by hand

Look at a link in a browser before removing it: one failed check is not proof.
"""
from __future__ import annotations

import collections
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (compatible; job-catalog-link-check/1.0)"
WORKERS = 60
TIMEOUT = 8
HIJACK = re.compile(r"\b(casino|kasiino|kasyno|slot gacor|togel|toto|sportsbook|betting|"
                    r"s[aá]zkov\w*|xoilac|b[oó]ng [dđ][aá])\b", re.I)
PARKED = re.compile(r"domain (?:name )?is for sale|buy this domain|is for sale</|sedoparking|parkingcrew|"
                    r"hugedomains|/lander\b", re.I)


def site(url: str) -> str:
    """Rough site name: the last two labels of the host."""
    return ".".join((urlsplit(url).hostname or "").split(".")[-2:])


def classify(url: str, final: str, body: str) -> str:
    title = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
    head = (title.group(1) if title else "") + " " + (urlsplit(final).hostname or "")
    # Real job boards of the betting industry say "jobs" in the title.
    if HIJACK.search(head) and not re.search(r"job|career|hiring", head, re.I):
        return "hijacked"
    if PARKED.search(body) or "forsale" in final.lower():
        return "parked"
    return "ok" if site(url) == site(final) else "moved"


def resolves(host: str) -> bool:
    for attempt in range(2):
        try:
            socket.getaddrinfo(host, 443)
            return True
        except OSError:
            time.sleep(1 if attempt == 0 else 0)
    return False


def check(item: dict) -> dict:
    url = item["url"]
    out = {"id": item["id"], "name": item["name"], "url": url, "final": url}
    if not resolves(urlsplit(url).hostname or ""):
        return {**out, "verdict": "dead", "detail": "domain does not resolve"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read(20000).decode("utf-8", "replace")
            return {**out, "final": r.geturl(), "verdict": classify(url, r.geturl(), body),
                    "detail": f"HTTP {r.status}"}
    except urllib.error.HTTPError as e:
        verdict = "dead" if e.code in (404, 410) else "error" if e.code >= 500 and e.code != 999 else "blocked"
        return {**out, "verdict": verdict, "detail": f"HTTP {e.code}"}
    except Exception as e:  # one broken site must not stop the whole run
        return {**out, "verdict": "error", "detail": str(getattr(e, "reason", e))[:120]}


def main() -> int:
    items = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))["items"]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(check, items))
    out = ROOT / "reports" / f"links_{date.today().isoformat()}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.reconfigure(errors="replace")
    for verdict in ("hijacked", "dead", "parked", "moved", "error"):
        for r in (x for x in results if x["verdict"] == verdict):
            arrow = f" -> {r['final']}" if verdict in ("moved", "hijacked") else ""
            print(f"{verdict:9s} {r['name'][:34]:34s} {r['url']}{arrow}  [{r['detail']}]")
    print(dict(collections.Counter(r["verdict"] for r in results)), "->", out)
    return 1 if any(r["verdict"] == "hijacked" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
