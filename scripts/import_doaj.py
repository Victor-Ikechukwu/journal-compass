"""Import the DOAJ journal CSV so the app knows which open-access journals charge APCs.

1. Download the CSV yourself from https://doaj.org/docs/public-data-dump/ (or https://doaj.org/csv).
2. .venv\\Scripts\\python scripts\\import_doaj.py "C:\\Downloads\\journalcsv.csv"

Writes data/doaj_index.json keyed by ISSN: {"has_apc": bool, "apc": "...", "title": "..."}.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "doaj_index.json"


def col(header: list[str], *needles: str, exclude: str | None = None) -> str | None:
    for h in header:
        lh = h.lower()
        if all(n in lh for n in needles) and not (exclude and exclude in lh):
            return h
    return None


def main(path: str):
    csv.field_size_limit(10**7)
    index = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        h = reader.fieldnames or []
        c_title = col(h, "journal title")
        c_p, c_e = col(h, "issn", "print"), col(h, "eissn") or col(h, "issn", "online")
        c_apc = col(h, "apc", exclude="amount") or "APC"
        c_amt = col(h, "apc amount")
        for r in reader:
            has = (r.get(c_apc) or "").strip().lower() in {"yes", "true", "y"}
            rec = {"title": r.get(c_title), "has_apc": has, "apc": (r.get(c_amt) or "").strip() if c_amt else ""}
            for c in (c_p, c_e):
                v = (r.get(c) or "").strip().upper() if c else ""
                if len(v.replace("-", "")) == 8:
                    v = v.replace("-", "")
                    index[f"{v[:4]}-{v[4:]}"] = rec
    OUT.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    free = sum(1 for v in index.values() if not v["has_apc"])
    print(f"Indexed {len(index)} ISSNs ({free} without APC) -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
