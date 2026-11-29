"""Import Clarivate Web of Science journal lists (SCIE, SSCI, AHCI, ESCI) to mark WoS-indexed journals.

1. Sign in (free account) at https://mjl.clarivate.com/collection-list-downloads and download the CSV
   for each collection you need, e.g. "Science Citation Index Expanded".
2. Save them in data\\raw with the collection in the name (scie*.csv, ssci*.csv, ahci*.csv, esci*.csv), then
   .venv\\Scripts\\python scripts\\import_wos.py data\\raw\\scie_2026.csv data\\raw\\ssci_2026.csv
   (run.ps1 does this automatically)

Writes data/wos.json: {ISSN: ["SCIE", ...]}. Collection is taken from the file name, or pass NAME=path.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "wos.json"
COLLECTIONS = ("SCIE", "SSCI", "AHCI", "ESCI")


def collection_for(path: str) -> tuple[str, str]:
    if "=" in path and path.split("=", 1)[0].upper() in COLLECTIONS:
        name, path = path.split("=", 1)
        return name.upper(), path
    low = Path(path).name.lower()
    for c in COLLECTIONS:
        if c.lower() in low:
            return c, path
    if "science citation" in low:
        return "SCIE", path
    if "social science" in low:
        return "SSCI", path
    sys.exit(f"Cannot tell which collection {path} is. Put SCIE/SSCI/AHCI/ESCI in the file name or use SCIE=path")


def norm(v: str) -> str | None:
    v = (v or "").strip().upper().replace("-", "")
    return f"{v[:4]}-{v[4:]}" if re.fullmatch(r"\d{7}[\dX]", v) else None


def main(paths: list[str]):
    index: dict[str, set[str]] = {}
    if OUT.exists():
        index = {k: set(v) for k, v in json.loads(OUT.read_text(encoding="utf-8")).items()}
    csv.field_size_limit(10**7)
    for raw in paths:
        coll, path = collection_for(raw)
        n = 0
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            issn_cols = [h for h in (reader.fieldnames or []) if "issn" in h.lower()]
            if not issn_cols:
                sys.exit(f"{path}: no ISSN/eISSN column found (columns: {reader.fieldnames})")
            for r in reader:
                for c in issn_cols:
                    if (i := norm(r.get(c))):
                        index.setdefault(i, set()).add(coll)
                        n += 1
        print(f"{coll}: {n} ISSNs from {path}")
    OUT.write_text(json.dumps({k: sorted(v) for k, v in index.items()}), encoding="utf-8")
    print(f"{len(index)} ISSNs marked as Web of Science -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
