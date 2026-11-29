"""Import a Journal Citation Reports (JCR) export: Journal Impact Factor, JIF quartile and WoS edition.

Needs a JCR subscription (usually through your university library):
1. Open https://jcr.clarivate.com (on campus / VPN or via "Institutional sign in").
2. Browse journals -> filter (e.g. Edition: SCIE + SSCI, or by category) -> Export -> CSV or XLSX.
   Large lists may need several exports (e.g. one per category); import them all at once.
3. Save the files in data\\raw with "jcr" in the name, or run
   .venv\\Scripts\\python scripts\\import_jcr.py data\\raw\\jcr_export1.csv data\\raw\\jcr_export2.xlsx

Writes data/jcr.json: {ISSN: {"jif": 4.2, "jif_year": "2025", "jif_q": "Q1", "editions": ["SCIE"], "title": ...}}.
The edition also marks the journal as Web of Science indexed in the app.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _tabular import find_col, norm_issn, num, read_table  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "jcr.json"
EDITIONS = {"SCIE": "SCIE", "SSCI": "SSCI", "AHCI": "AHCI", "ESCI": "ESCI",
            "SCIENCE CITATION INDEX EXPANDED": "SCIE", "SOCIAL SCIENCES CITATION INDEX": "SSCI",
            "ARTS & HUMANITIES CITATION INDEX": "AHCI", "EMERGING SOURCES CITATION INDEX": "ESCI"}
QRANK = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}


def edition_codes(v: str) -> set[str]:
    up = (v or "").upper()
    return {code for k, code in EDITIONS.items() if k in up}


def main(paths: list[str]):
    index: dict[str, dict] = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for path in paths:
        rows = read_table(path, must_have=("issn", "jif"))
        h = list(rows[0].keys()) if rows else []
        c_title = find_col(h, "journal name") or find_col(h, "journal") or find_col(h, "title")
        c_issn, c_eissn = find_col(h, "issn", exclude=("eissn", "e-issn")), find_col(h, "eissn") or find_col(h, "e-issn")
        c_jif = next((c for c in h if re.fullmatch(r"(\d{4}\s+)?jif", c.strip().lower())), None) \
            or find_col(h, "jif", exclude=("quartile", "rank", "percentile", "5", "without", "%"))
        c_q = find_col(h, "jif quartile") or find_col(h, "quartile")
        c_ed = find_col(h, "edition") or find_col(h, "index")
        year = (re.search(r"(20\d\d)", c_jif or "") or [None, None])[1]
        n = 0
        for r in rows:
            issns = [i for i in (norm_issn(r.get(c_issn)), norm_issn(r.get(c_eissn))) if i]
            jif = num(r.get(c_jif))
            if not issns:
                continue
            q = (r.get(c_q) or "").strip().upper()
            for i in issns:
                rec = index.setdefault(i, {"title": r.get(c_title), "editions": []})
                if jif is not None:
                    rec["jif"], rec["jif_year"] = jif, year or rec.get("jif_year")
                if q in QRANK and QRANK[q] < QRANK.get(rec.get("jif_q"), 9):
                    rec["jif_q"] = q  # best quartile across categories
                rec["editions"] = sorted(set(rec["editions"]) | edition_codes(r.get(c_ed, "")))
            n += 1
        print(f"{path}: {n} rows (JIF column: {c_jif!r}, edition column: {c_ed!r})")
    OUT.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    print(f"{len(index)} ISSNs with JCR data -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
