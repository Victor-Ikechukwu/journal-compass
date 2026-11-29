"""Import the SCImago Journal Rank (Scopus-based) export: quartiles and journal metrics for every source.

1. Download the CSV yourself from https://www.scimagojr.com/journalrank.php ("Download data").
2. .venv\\Scripts\\python scripts\\import_sjr.py "data\\raw\\scimagojr 2025.csv"
   (run.ps1 does this automatically for any newer scimagojr*.csv saved in data\\raw)

Writes data/sjr.json. On next start the app overrides curated quartiles with SJR ones and adds every
source to the catalogue. Pair it with scripts/import_doaj.py for reliable APC status.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "sjr.json"


def fmt_issn(raw: str) -> list[str]:
    out = []
    for part in re.split(r"[,\s]+", raw or ""):
        p = part.strip().upper().replace("-", "")
        if len(p) == 8 and p != "00000000":
            out.append(f"{p[:4]}-{p[4:]}")
    return out


def num(s: str | None) -> float | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)
    except ValueError:
        return None


def integer(s: str | None) -> int | None:
    v = num(s)
    return int(v) if v is not None else None


def yesno(v: str | None) -> bool | None:
    v = (v or "").strip().lower()
    return True if v == "yes" else False if v == "no" else None


def col(r: dict, *names: str):
    """First present column among several spellings (SCImago renames columns between years)."""
    for n in names:
        if n in r:
            return r[n]
        for k in r:
            if k and k.startswith(n):  # e.g. "Total Docs. (2025)"
                return r[k]
    return None


def main(path: str):
    p = Path(path)
    year = (re.search(r"(20\d\d)", p.name) or [None, None])[1]
    rows = []
    with p.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            issns = fmt_issn(r.get("Issn", ""))
            if not issns:
                continue
            q = (r.get("SJR Best Quartile") or "").strip()
            cats = [c.strip() for c in (r.get("Categories") or "").split(";") if c.strip()]
            rows.append({
                "sourceid": r.get("Sourceid"), "rank": integer(r.get("Rank")),
                "title": r.get("Title"), "issns": issns, "type": (r.get("Type") or "").lower(),
                "sjr": num(r.get("SJR")), "quartile": q if q in {"Q1", "Q2", "Q3", "Q4"} else None,
                "h_index": integer(r.get("H index")),
                "docs_year": integer(col(r, "Total Docs. (2")),
                "docs_3y": integer(col(r, "Total Docs. (3years)")),
                "refs": integer(col(r, "Total Refs.")),
                "cites_3y": integer(col(r, "Total Citations (3years)", "Total Cites (3years)")),
                "citable_3y": integer(col(r, "Citable Docs. (3years)")),
                "cites_per_doc": num(col(r, "Citations / Doc. (2years)", "Cites / Doc. (2years)")),
                "refs_per_doc": num(col(r, "Ref. / Doc.")),
                "female_pct": num(col(r, "%Female")),
                "overton": integer(col(r, "Overton")),
                "open_access": yesno(r.get("Open Access")),      # 2025+ exports
                "oa_diamond": yesno(r.get("Open Access Diamond")),
                "country": r.get("Country"), "region": r.get("Region"),
                "publisher": r.get("Publisher"), "coverage": r.get("Coverage"),
                "categories": [re.sub(r"\s*\(Q\d\)$", "", c) for c in cats],
                "areas": [a.strip() for a in (r.get("Areas") or "").split(";") if a.strip()],
            })
    OUT.write_text(json.dumps({"year": year, "journals": rows}, ensure_ascii=False), encoding="utf-8")
    q12 = sum(1 for r in rows if r["quartile"] in ("Q1", "Q2"))
    print(f"Imported {len(rows)} sources ({q12} Q1/Q2) from SJR {year} -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
