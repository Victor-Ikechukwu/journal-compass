"""Fetch Web of Science index membership (SCIE / SSCI / AHCI / ESCI) from Wikidata - free, CC0, no login.

    .venv\\Scripts\\python scripts\\import_wikidata_wos.py

Wikidata records it as "indexed in bibliographic review" (P8875). It is community-maintained, so coverage
is partial (roughly 85-90% of SCIE) and can lag Clarivate's changes. The app labels this source and keeps
pointing users to the official MJL record. Statements with an end date or deprecated rank are skipped.
Writes data/wos_wikidata.json: {ISSN: ["SCIE", ...]}.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1] / "data" / "wos_wikidata.json"
INDEXES = {"Q104047209": "SCIE", "Q1090953": "SSCI", "Q713927": "AHCI", "Q22908122": "ESCI"}
QUERY = """SELECT ?issn ?idx WHERE {
  VALUES ?idx { %s }
  ?j p:P8875 ?st . ?st ps:P8875 ?idx .
  FILTER NOT EXISTS { ?st pq:P582 ?end }
  FILTER NOT EXISTS { ?st wikibase:rank wikibase:DeprecatedRank }
  ?j wdt:P236 ?issn .
}"""


def main():
    values = " ".join(f"wd:{q}" for q in INDEXES)
    r = httpx.post("https://query.wikidata.org/sparql", data={"query": QUERY % values, "format": "json"},
                   headers={"User-Agent": "JournalCompass/1.0 (open-source journal finder)",
                            "Accept": "application/sparql-results+json"}, timeout=180)
    r.raise_for_status()
    index: dict[str, set[str]] = {}
    for b in r.json()["results"]["bindings"]:
        issn = b["issn"]["value"].strip().upper()
        coll = INDEXES.get(b["idx"]["value"].rsplit("/", 1)[1])
        if coll and len(issn) == 9:
            index.setdefault(issn, set()).add(coll)
    OUT.write_text(json.dumps({"fetched": date.today().isoformat(),
                               "issns": {k: sorted(v) for k, v in index.items()}}), encoding="utf-8")
    counts = {c: sum(c in v for v in index.values()) for c in INDEXES.values()}
    print(f"{len(index)} ISSNs from Wikidata {counts} -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(__doc__)
    main()
