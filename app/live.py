"""Live lookups against free, open scholarly-metadata APIs.

* OpenAlex  (https://openalex.org)  - journal metadata, APC list price, OA status,
  citation metrics, topics, homepage.  No key needed; set OPENALEX_API_KEY if you have one.
* DOAJ      (https://doaj.org)      - the authoritative open-access whitelist; says
  whether an OA journal charges an APC.

Scopus and Web of Science do not offer free public APIs, so their status comes from the
curated seed / SJR import, and the UI deep-links to the official pages for confirmation.
"""
from __future__ import annotations

import os
import re
import time
from typing import Any

import httpx

OPENALEX = "https://api.openalex.org"
DOAJ = "https://doaj.org/api/search/journals"
UA = {"User-Agent": "JournalCompass/1.0 (open-source journal finder)"}
ISSN_RE = re.compile(r"^\d{4}-?\d{3}[\dXx]$")

_cache: dict[str, tuple[float, Any]] = {}
_TTL = 6 * 3600


def _cached(key: str):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    return None


def _store(key: str, value: Any):
    _cache[key] = (time.time(), value)
    return value


def norm_issn(issn: str | None) -> str | None:
    if not issn:
        return None
    s = issn.strip().upper().replace(" ", "")
    if not ISSN_RE.match(s):
        return None
    s = s.replace("-", "")
    return f"{s[:4]}-{s[4:]}"


def issn_checksum_ok(issn: str) -> bool:
    """ISSN check digit (mod 11). A wrong check digit is a classic fake-ISSN signal."""
    s = (norm_issn(issn) or "").replace("-", "")
    if len(s) != 8:
        return False
    total = sum(int(d) * w for d, w in zip(s[:7], range(8, 1, -1)))
    check = (11 - total % 11) % 11
    return s[7] == ("X" if check == 10 else str(check))


def _oa_params() -> dict:
    key = os.getenv("OPENALEX_API_KEY")
    return {"api_key": key} if key else {}


def _slim_openalex(src: dict) -> dict:
    stats = src.get("summary_stats") or {}
    topics = [t.get("display_name") for t in (src.get("topics") or [])[:6] if t.get("display_name")]
    fields = []
    for t in (src.get("topics") or [])[:6]:
        f = (t.get("field") or {}).get("display_name")
        if f and f not in fields:
            fields.append(f)
    return {
        "openalex_id": src.get("id"),
        "display_name": src.get("display_name"),
        "issn_l": src.get("issn_l"),
        "issns": src.get("issn") or [],
        "publisher": src.get("host_organization_name"),
        "homepage_url": src.get("homepage_url"),
        "country": src.get("country_code"),
        "type": src.get("type"),
        "is_oa": src.get("is_oa"),
        "is_in_doaj": src.get("is_in_doaj"),
        "apc_usd": src.get("apc_usd"),
        "works_count": src.get("works_count"),
        "cited_by_count": src.get("cited_by_count"),
        "h_index": stats.get("h_index"),
        "i10_index": stats.get("i10_index"),
        "two_yr_mean_citedness": round(stats.get("2yr_mean_citedness") or 0, 3),
        "topics": topics,
        "oa_fields": fields,
    }


def _slim_doaj(rec: dict) -> dict:
    bib = rec.get("bibjson") or {}
    apc = bib.get("apc") or {}
    prices = apc.get("max") or []
    waiver = (bib.get("waiver") or {}).get("has_waiver")
    return {
        "doaj_title": bib.get("title"),
        "has_apc": apc.get("has_apc"),
        "apc_max": [f'{p.get("price")} {p.get("currency")}' for p in prices],
        "has_waiver": waiver,
        "license": [l.get("type") for l in (bib.get("license") or [])],
        "doaj_seal": (rec.get("admin") or {}).get("seal"),
        "doaj_url": f'https://doaj.org/toc/{bib.get("eissn") or bib.get("pissn")}',
    }


async def openalex_by_issn(client: httpx.AsyncClient, issn: str) -> dict | None:
    issn = norm_issn(issn)
    if not issn:
        return None
    key = f"oa:issn:{issn}"
    if (c := _cached(key)) is not None:
        return c or None
    try:
        r = await client.get(f"{OPENALEX}/sources/issn:{issn}", params=_oa_params(), headers=UA, timeout=20)
        data = _slim_openalex(r.json()) if r.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return None
    return _store(key, data) or None


async def openalex_search(client: httpx.AsyncClient, query: str, limit: int = 8) -> list[dict]:
    key = f"oa:q:{query.lower()}:{limit}"
    if (c := _cached(key)) is not None:
        return c
    params = {"search": query, "per-page": limit, "filter": "type:journal", **_oa_params()}
    try:
        r = await client.get(f"{OPENALEX}/sources", params=params, headers=UA, timeout=20)
        r.raise_for_status()
        res = [_slim_openalex(s) for s in r.json().get("results", [])]
    except (httpx.HTTPError, ValueError):
        return []
    return _store(key, res)


async def doaj_by_issn(client: httpx.AsyncClient, issn: str) -> dict | None:
    issn = norm_issn(issn)
    if not issn:
        return None
    key = f"doaj:{issn}"
    if (c := _cached(key)) is not None:
        return c or None
    try:
        r = await client.get(f"{DOAJ}/issn:{issn}", headers=UA, timeout=20)
        results = r.json().get("results", []) if r.status_code == 200 else []
        data = _slim_doaj(results[0]) if results else {}
    except (httpx.HTTPError, ValueError):
        return None
    return _store(key, data) or None


async def lookup(client: httpx.AsyncClient, issns: list[str]) -> dict:
    """OpenAlex + DOAJ record for the first ISSN that resolves."""
    out: dict[str, Any] = {"openalex": None, "doaj": None}
    for issn in [i for i in issns if i]:
        if out["openalex"] is None:
            out["openalex"] = await openalex_by_issn(client, issn)
        if out["doaj"] is None:
            out["doaj"] = await doaj_by_issn(client, issn)
        if out["openalex"] and out["doaj"]:
            break
    return out
