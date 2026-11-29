"""Import a Scopus source list: CiteScore (and SNIP), plus titles Scopus has discontinued.

Two free sources work (both are Elsevier files you download yourself):
* CiteScore list: https://www.scopus.com/sources -> "Download Scopus Source List" (sign in with a free
  Scopus Preview account if asked). The file has CiteScore, SNIP and ISSNs for every source.
* Scopus title list: https://www.elsevier.com/products/scopus/content -> "Download the Scopus source list"
  (ext_list_*.xlsx). Includes the "discontinued due to quality issues" flag used by the predatory check.

Save in data\\raw with "scopus", "citescore" or "ext_list" in the name, or run
    .venv\\Scripts\\python scripts\\import_scopus.py data\\raw\\citescore_2025.xlsx

Writes data/scopus.json keyed by ISSN and by Scopus source id.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _tabular import find_col, norm_issn, num, read_table  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "scopus.json"


def main(paths: list[str]):
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"by_issn": {}, "by_id": {}}
    for path in paths:
        rows = read_table(path, must_have=("issn",))
        h = list(rows[0].keys()) if rows else []
        c_id = find_col(h, "source", "id") or find_col(h, "sourcerecord")
        c_title = find_col(h, "source title") or find_col(h, "title")
        c_p = find_col(h, "print", "issn") or find_col(h, "issn", exclude=("e-issn", "eissn", "electronic"))
        c_e = find_col(h, "e-issn") or find_col(h, "eissn") or find_col(h, "electronic", "issn")
        c_cs = next((c for c in h if re.search(r"citescore(\s*\d{4})?$", c.strip().lower())), None) \
            or find_col(h, "citescore", exclude=("tracker", "rank", "percentile", "highest"))
        c_snip = find_col(h, "snip")
        c_disc = find_col(h, "discontinued")
        year = (re.search(r"(20\d\d)", c_cs or "") or [None, None])[1]
        n = 0
        for r in rows:
            rec = {}
            if c_cs and (cs := num(r.get(c_cs))) is not None:
                rec.update({"citescore": cs, "citescore_year": year})
            if c_snip and (sn := num(r.get(c_snip))) is not None:
                rec["snip"] = sn
            if c_disc and str(r.get(c_disc) or "").strip() not in ("", "0", "No", "no", "None"):
                rec["discontinued"] = str(r.get(c_disc)).strip()
            if not rec:
                continue
            sid = str(r.get(c_id) or "").strip().split(".")[0] if c_id else ""
            if sid:
                data["by_id"].setdefault(sid, {}).update(rec)
            for i in (norm_issn(r.get(c_p)) if c_p else None, norm_issn(r.get(c_e)) if c_e else None):
                if i:
                    data["by_issn"].setdefault(i, {}).update(rec)
            n += 1
        print(f"{path}: {n} rows (CiteScore column: {c_cs!r}, discontinued column: {c_disc!r})")
    OUT.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"{len(data['by_issn'])} ISSNs / {len(data['by_id'])} source ids -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
