"""Compute review / publication speed for catalogue journals from Crossref and PubMed history dates.

    .venv\\Scripts\\python scripts\\compute_speed.py            # all Q1/Q2 journals (resumes where it stopped)
    .venv\\Scripts\\python scripts\\compute_speed.py --all      # every journal
    .venv\\Scripts\\python scripts\\compute_speed.py --refresh  # recompute everything

Pass 1 asks Crossref (5 requests in parallel). Pass 2 asks PubMed (about 3 requests/second, NCBI's limit
without an API key) for journals Crossref could not time. Progress is saved to data/speed.json every
100 journals, so it can be stopped and restarted. A full Q1/Q2 run takes roughly 1-2 hours.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.catalog import Catalog  # noqa: E402
from app.speed import from_crossref, from_pubmed  # noqa: E402

OUT = ROOT / "data" / "speed.json"
PUBMED_FIELDS = {"medicine", "biology", "biomedical", "agri", "chemistry", "materials", "cs-ai", "engineering",
                 "earth-env", "social", "physics", "energy"}


def load() -> dict:
    if OUT.exists():
        return json.loads(OUT.read_text(encoding="utf-8"))
    return {"journals": {}, "tried": {}}


def save(state: dict):
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, separators=(",", ":")), encoding="utf-8")
    for attempt in range(20):  # Windows: the file may be briefly locked by a reader (server, git, antivirus)
        try:
            tmp.replace(OUT)
            return
        except PermissionError:
            time.sleep(0.5 * (attempt + 1))
    print("  warning: could not update speed.json (locked); will retry at next checkpoint", flush=True)


async def main(scope_all: bool, refresh: bool):
    cat = Catalog()
    journals = [j for j in cat.journals if j["type"] == "journal"
                and (scope_all or j.get("quartile") in ("Q1", "Q2"))]
    journals.sort(key=lambda j: (not j["curated"], not j["free_route"], -(j.get("sjr") or 0)))
    state = {"journals": {}, "tried": {}} if refresh else load()
    done, tried = state["journals"], state["tried"]
    print(f"{len(journals)} journals in scope; {len(done)} already timed")

    async with httpx.AsyncClient(follow_redirects=True) as client:
        # ---- pass 1: Crossref
        todo = [j for j in journals if j["issn"] not in done and "crossref" not in tried.get(j["issn"], [])]
        sem, n, t0 = asyncio.Semaphore(5), 0, time.time()

        async def cr(j):
            nonlocal n
            async with sem:
                res = None
                for issn in [i for i in (j["issn"], j.get("eissn")) if i]:
                    res = await from_crossref(client, issn)
                    if res:
                        break
            tried.setdefault(j["issn"], []).append("crossref")
            if res:
                done[j["issn"]] = res
            n += 1
            if n % 100 == 0:
                save(state)
                print(f"  crossref {n}/{len(todo)}  timed={len(done)}  {time.time() - t0:.0f}s", flush=True)

        for i in range(0, len(todo), 500):
            await asyncio.gather(*(cr(j) for j in todo[i:i + 500]))
        save(state)
        print(f"pass 1 done: {len(done)} journals timed")

        # ---- pass 2: PubMed (sequential: NCBI allows ~3 requests/s without a key)
        todo = [j for j in journals if j["issn"] not in done and "pubmed" not in tried.get(j["issn"], [])
                and set(j["fields"]) & PUBMED_FIELDS]
        for k, j in enumerate(todo, 1):
            res = None
            for issn in [i for i in (j["issn"], j.get("eissn")) if i]:
                res = await from_pubmed(client, issn)
                if res:
                    break
            tried.setdefault(j["issn"], []).append("pubmed")
            if res:
                done[j["issn"]] = res
            if k % 100 == 0:
                save(state)
                print(f"  pubmed {k}/{len(todo)}  timed={len(done)}", flush=True)
        save(state)
    print(f"finished: {len(done)} journals with speed data -> {OUT}")


if __name__ == "__main__":
    asyncio.run(main("--all" in sys.argv, "--refresh" in sys.argv))
