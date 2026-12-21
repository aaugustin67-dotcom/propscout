#!/usr/bin/env python3
"""Shared free-source HTTP helpers for PropScout (stdlib only, no API keys).

ESPN's public site API lives on site.api.espn.com; some hosts / networks refuse that
hostname (Akamai 403), so every ESPN call retries on site.web.api.espn.com, which
serves the same payload. The working host is remembered for the rest of the run.
"""
import json
import re
import time
import urllib.error
import urllib.request

UA = "PropScout/1.0 (personal research)"
ESPN_HOSTS = ["https://site.api.espn.com", "https://site.web.api.espn.com"]
NHL_API = "https://api-web.nhle.com/v1"
_espn_host = 0


def fetch_text(url, timeout=30, tries=3, headers=None):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept": "application/json, text/csv, */*", **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace"), dict(r.headers)
        except Exception as e:  # noqa: BLE001 - keep the last error and retry
            last = e
            if isinstance(e, urllib.error.HTTPError) and e.code in (400, 401, 403, 404):
                break
            time.sleep(1.2 * (i + 1))
    raise last


def fetch_json(url, timeout=30, tries=3):
    raw, _ = fetch_text(url, timeout=timeout, tries=tries)
    return json.loads(raw)


def espn_json(path, timeout=30, tries=2):
    """GET an ESPN site API path (starts with /apis/...), with host fallback."""
    global _espn_host
    order = list(range(len(ESPN_HOSTS)))
    if _espn_host in order:
        order.remove(_espn_host)
        order.insert(0, _espn_host)
    last = None
    for i in order:
        try:
            d = fetch_json(ESPN_HOSTS[i] + path, timeout=timeout, tries=tries)
            _espn_host = i
            return d
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


def nhl_json(path, timeout=30, tries=3):
    return fetch_json(NHL_API + path, timeout=timeout, tries=tries)


def norm(name):
    """Same normalization the browser app uses for player names."""
    n = (name or "").lower()
    n = re.sub(r"[.'`’\-]", "", n)
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", n)
    return re.sub(r"\s+", " ", n).strip()


def slug(text):
    """URL/ID-safe slug: 'A.J. Brown' -> 'aj-brown'."""
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s or "player"


def to_num(v, default=0):
    """Parse '8-15' -> 8, '35:12' -> 35.2, '23' -> 23, '' -> default."""
    if v is None:
        return default
    s = str(v).strip()
    if not s:
        return default
    try:
        if "-" in s and not s.startswith("-"):
            return int(float(s.split("-")[0]))
        if ":" in s:
            mm, ss = s.split(":", 1)
            return round(int(mm) + int(ss) / 60, 1)
        f = float(s)
        return int(f) if f.is_integer() else round(f, 1)
    except (TypeError, ValueError):
        return default
