"""Verify and enrich the curated seed list against OpenAlex and DOAJ.

    .venv\\Scripts\\python scripts\\enrich_seed.py

Writes data/journals_enriched.json and prints every entry whose curated publishing
model disagrees with what OpenAlex/DOAJ report, so a human can fix the seed.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.live import issn_checksum_ok, lookup  # noqa: E402

SEED = ROOT / "data" / "journals_seed.json"
OUT = ROOT / "data" / "journals_enriched.json"
FREE_OA = {"diamond", "s2o", "scoap3"}


def conflicts(j: dict, oa: dict | None, doaj: dict | None) -> list[str]:
    issues = []
    for k in ("issn", "eissn"):
        if j.get(k) and not issn_checksum_ok(j[k]):
            issues.append(f"{k} {j[k]} fails ISSN checksum")
    if not oa:
        issues.append("not found in OpenAlex by ISSN")
        return issues
    t1 = j["t"].lower().replace("the ", "").replace("&", "and")
    t2 = (oa.get("display_name") or "").lower().replace("the ", "").replace("&", "and")
    if t1[:14] not in t2 and t2[:14] not in t1:
        issues.append(f'title mismatch: OpenAlex says "{oa.get("display_name")}"')
    m = j["m"]
    if doaj and doaj.get("has_apc") and m in FREE_OA:
        issues.append(f"curated {m} but DOAJ lists an APC {doaj.get('apc_max')}")
    if doaj and doaj.get("has_apc") is False and m == "gold":
        issues.append("curated gold (APC) but DOAJ says no APC")
    if m in {"hybrid", "subscription"} and (oa.get("is_in_doaj") or doaj):
        issues.append("curated hybrid/subscription but journal is in DOAJ (fully OA now?)")
    return issues


async def main():
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    journals = seed["journals"]
    sem = asyncio.Semaphore(4)
    async with httpx.AsyncClient(follow_redirects=True) as client:
        async def one(j):
            async with sem:
                res = await lookup(client, [j.get("issn"), j.get("eissn")])
                return j, res

        results = await asyncio.gather(*(one(j) for j in journals))

    flagged = 0
    out = []
    for j, res in results:
        oa, doaj = res["openalex"], res["doaj"]
        issues = conflicts(j, oa, doaj)
        if issues:
            flagged += 1
            print(f"- {j['t']}: " + "; ".join(issues))
        out.append({**j, "openalex": oa, "doaj": doaj, "verify_issues": issues})
    OUT.write_text(json.dumps({"generated": date.today().isoformat(), "journals": out}, indent=1,
                              ensure_ascii=False), encoding="utf-8")
    found = sum(1 for r in out if r["openalex"])
    print(f"\n{len(out)} journals, {found} matched in OpenAlex, "
          f"{sum(1 for r in out if r['doaj'])} in DOAJ, {flagged} flagged -> {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
