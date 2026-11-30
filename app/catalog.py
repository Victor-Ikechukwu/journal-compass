"""Journal catalogue: loading, merging optional imports, filtering, scoring and matching."""
from __future__ import annotations

import json
import math
import re
from bisect import bisect_left
from collections import Counter
from difflib import get_close_matches
from pathlib import Path

from .countries import ISO2

DATA = Path(__file__).resolve().parents[1] / "data"

FIELDS = {
    "cs-ai": "Computer Science & AI",
    "engineering": "Engineering",
    "energy": "Energy",
    "physics": "Physics & Astronomy",
    "chemistry": "Chemistry",
    "materials": "Materials Science",
    "mathematics": "Mathematics",
    "biology": "Biological Sciences",
    "biomedical": "Biomedical Eng. & Medical Physics",
    "medicine": "Medicine & Health",
    "earth-env": "Earth & Environmental",
    "agri": "Agriculture & Food",
    "social": "Social Sciences & Education",
    "business": "Business & Economics",
}

MODELS = {
    "diamond": {"label": "Diamond OA", "free": True,
                "desc": "Open access with no APC: free to publish and free to read."},
    "s2o": {"label": "Subscribe-to-Open", "free": True,
            "desc": "Open access funded by library subscriptions; authors pay nothing."},
    "scoap3": {"label": "SCOAP3 OA", "free": True,
               "desc": "Open access; the SCOAP3 consortium pays the APC for eligible high-energy-physics papers."},
    "hybrid": {"label": "Hybrid", "free": True,
               "desc": "Publish free via the subscription route; open access is optional and paid."},
    "subscription": {"label": "Subscription", "free": True,
                     "desc": "Traditional subscription journal; no APC to publish."},
    "likely-free": {"label": "Likely no APC", "free": True,
                    "desc": "Not in DOAJ, so most likely subscription or hybrid (no APC). Imported data, not hand-verified."},
    "check": {"label": "Check APC", "free": False,
              "desc": "SCImago reports open-access content but the journal is not in DOAJ: it may be hybrid "
                      "(free subscription route) or fully open access with an APC. Check the journal site."},
    "gold": {"label": "APC required", "free": False,
             "desc": "Fully open access with an article processing charge (waivers or institutional deals may apply)."},
}

# Scopus ASJC subject areas (as they appear in SCImago exports) -> app fields
AREA_MAP = {
    "computer science": ["cs-ai"], "decision sciences": ["business"],
    "engineering": ["engineering"], "chemical engineering": ["engineering", "chemistry"],
    "energy": ["energy"], "physics and astronomy": ["physics"], "chemistry": ["chemistry"],
    "materials science": ["materials"], "mathematics": ["mathematics"],
    "biochemistry, genetics and molecular biology": ["biology"],
    "immunology and microbiology": ["biology"], "neuroscience": ["biology", "medicine"],
    "agricultural and biological sciences": ["agri", "biology"], "veterinary": ["agri", "medicine"],
    "medicine": ["medicine"], "nursing": ["medicine"], "dentistry": ["medicine"],
    "health professions": ["medicine"], "pharmacology, toxicology and pharmaceutics": ["medicine"],
    "earth and planetary sciences": ["earth-env"], "environmental science": ["earth-env"],
    "social sciences": ["social"], "psychology": ["social"], "arts and humanities": ["social"],
    "business, management and accounting": ["business"],
    "economics, econometrics and finance": ["business"],
}
BIOMED_CATS = ("radiology", "biomedical engineering", "biophysics", "radiation", "medical physics")

STOP = set("""a an and are as at be by for from has have in into is it its of on or that the this
to was were will with we our using use used based study paper propose proposed new novel approach method
methods results show also can than these those their which via between over under about more most""".split())

# SCImago metrics carried on every journal (names as produced by scripts/import_sjr.py)
METRIC_KEYS = ("sourceid", "rank", "sjr", "h_index", "docs_year", "docs_3y", "refs", "cites_3y", "citable_3y",
               "cites_per_doc", "refs_per_doc", "female_pct", "overton", "country", "region", "coverage",
               "open_access", "oa_diamond")
SORTABLE = {"sjr", "h_index", "docs_year", "docs_3y", "refs", "cites_3y", "citable_3y", "cites_per_doc",
            "refs_per_doc", "female_pct", "overton", "citescore", "jif", "snip",
            "review_days", "pub_days", "total_days"}
FAST_FIRST = {"review_days", "pub_days", "total_days"}  # smaller is better: default ascending
OA_MODELS = {"diamond", "s2o", "scoap3", "gold"}
WOS = {"SCIE", "SSCI", "AHCI", "ESCI"}

QUART_PTS = {"Q1": 35, "Q2": 25, "Q3": 10, "Q4": 5}
MODEL_PTS = {"diamond": 25, "s2o": 25, "scoap3": 25, "hybrid": 20, "subscription": 20, "likely-free": 15,
             "check": 8, "gold": 0}


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z0-9\-]{2,}", (text or "").lower()) if w not in STOP]


def norm_title(t: str) -> str:
    t = (t or "").lower().replace("&", "and")
    t = re.sub(r"^the\s+", "", t)
    return re.sub(r"[^a-z0-9 ]", "", t).strip()


class Catalog:
    def __init__(self):
        self.journals: list[dict] = []
        self.by_issn: dict[str, dict] = {}
        self.sources: dict = {}
        self.load()

    # ------------------------------------------------------------------ load
    def load(self):
        enriched, seed = DATA / "journals_enriched.json", DATA / "journals_seed.json"
        base = json.loads((enriched if enriched.exists() else seed).read_text(encoding="utf-8"))
        self.sources = {"seed": "enriched" if enriched.exists() else "seed",
                        "seed_generated": base.get("generated")}
        journals = []
        for j in base["journals"]:
            oa = j.get("openalex") or {}
            journals.append({
                "id": j["issn"], "title": j["t"], "publisher": j.get("p") or oa.get("publisher"),
                "issn": j.get("issn"), "eissn": j.get("eissn"), "fields": j["f"], "keywords": j.get("kw", ""),
                "indexes": j.get("idx", []), "quartile": j.get("q"), "quartile_source": "curated",
                "model": j["m"], "note": j.get("note"), "curated": True,
                "homepage": oa.get("homepage_url"), "cc": oa.get("country"), "type": "journal",
                "h_index": oa.get("h_index"), "citedness": oa.get("two_yr_mean_citedness"),
                "works_count": oa.get("works_count"), "apc_usd": oa.get("apc_usd"),
                "topics": oa.get("topics", []), "doaj": j.get("doaj"), "sjr": None,
                "categories": [],
            })
        self._index(journals)
        self._apply_sjr()
        self._apply_wos()
        self._apply_jcr_scopus()
        self._apply_speed()
        self._finalise()

    def _index(self, journals):
        self.journals = journals
        self.by_issn = {}
        for j in journals:
            for k in (j.get("issn"), j.get("eissn")):
                if k:
                    self.by_issn[k] = j

    def _apply_sjr(self):
        """Merge data/sjr.json (from scripts/import_sjr.py) and data/doaj_index.json if present."""
        sjr_p, doaj_p = DATA / "sjr.json", DATA / "doaj_index.json"
        doaj = json.loads(doaj_p.read_text(encoding="utf-8")) if doaj_p.exists() else {}
        self.sources["doaj_import"] = len(doaj) or None
        if not sjr_p.exists():
            return
        sjr = json.loads(sjr_p.read_text(encoding="utf-8"))
        year = sjr.get("year")
        self.sources["sjr_import"] = {"year": year, "count": len(sjr["journals"])}
        added = 0
        for row in sjr["journals"]:
            issns = row["issns"]
            metrics = {k: row.get(k) for k in METRIC_KEYS}
            metrics.update({"cc": ISO2.get(row.get("country") or ""), "type": row.get("type") or "journal",
                            "sjr_link": f"https://www.scimagojr.com/journalsearch.php?q={row.get('sourceid')}&tip=sid"
                            if row.get("sourceid") else None})
            hit = next((self.by_issn[i] for i in issns if i in self.by_issn), None)
            if hit:
                hit.update(metrics)
                hit.update({"quartile": row["quartile"] or hit["quartile"], "quartile_source": f"SJR {year}",
                            "categories": row["categories"]})
                if "Scopus" not in hit["indexes"]:
                    hit["indexes"].append("Scopus")
                continue
            d = next((doaj[i] for i in issns if i in doaj), None)
            if d is not None:                       # DOAJ is the most specific APC source
                model = "gold" if d.get("has_apc") else "diamond"
            elif row.get("oa_diamond"):             # SCImago flags diamond OA
                model = "diamond"
            elif row.get("open_access"):            # SCImago's OA flag also fires for hybrid journals
                model = "check"
            else:
                model = "likely-free"
            fields = sorted({f for a in row["areas"] for f in AREA_MAP.get(a.lower(), [])})
            if any(c in " ".join(row["categories"]).lower() for c in BIOMED_CATS):
                fields.append("biomedical")
            j = {"id": issns[0], "title": row["title"], "publisher": row.get("publisher"),
                 "issn": issns[0], "eissn": issns[1] if len(issns) > 1 else None, "fields": fields,
                 "issn_unordered": True,  # SCImago lists ISSNs without saying which is print / electronic
                 "keywords": "; ".join(row["categories"]), "indexes": ["Scopus"], "quartile": row["quartile"],
                 "quartile_source": f"SJR {year}", "model": model, "curated": False,
                 "note": None if d else (
                     "Diamond OA per SCImago; confirm there is no fee on the journal site." if model == "diamond" else
                     "SCImago reports open-access content but the journal is not in DOAJ: check whether "
                     "publishing requires an APC." if model == "check" else
                     "Subscription/hybrid inferred (not open access per SCImago). Confirm there is no mandatory page charge."),
                 "homepage": None, "citedness": row.get("cites_per_doc"), "works_count": None, "apc_usd": None,
                 "topics": [], "doaj": d, "categories": row["categories"], **metrics}
            self.journals.append(j)
            for i in issns:
                self.by_issn.setdefault(i, j)
            added += 1
        self.sources["sjr_added"] = added

    def _apply_wos(self):
        """Web of Science collections. Priority: Clarivate MJL lists (data/wos.json) > curated list >
        Wikidata (data/wos_wikidata.json, community data, used only when nothing better is known)."""
        for j in self.journals:
            if set(j["indexes"]) & WOS:
                j["wos_source"] = "curated"
        p, wd_p = DATA / "wos.json", DATA / "wos_wikidata.json"
        wos = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        wd = json.loads(wd_p.read_text(encoding="utf-8")) if wd_p.exists() else {}
        wd_issns = wd.get("issns", {})
        marked = from_wd = 0
        for j in self.journals:
            keys = [k for k in (j.get("issn"), j.get("eissn")) if k]
            colls = {c for k in keys for c in wos.get(k, [])}
            if colls:
                j["indexes"] = sorted(set(j["indexes"]) - WOS | colls, key=lambda x: (x == "Scopus", x))
                j["wos_source"] = "Clarivate MJL list"
                marked += 1
                continue
            if j.get("wos_source"):
                continue
            colls = {c for k in keys for c in wd_issns.get(k, [])}
            if colls:
                j["indexes"] = sorted(set(j["indexes"]) | colls, key=lambda x: (x == "Scopus", x))
                j["wos_source"] = "Wikidata"
                from_wd += 1
        if wos:
            self.sources["wos_import"] = marked
        if wd:
            self.sources["wos_wikidata"] = {"journals": from_wd, "fetched": wd.get("fetched")}

    def _apply_speed(self):
        """Median review / acceptance-to-publication days from data/speed.json (scripts/compute_speed.py)."""
        p = DATA / "speed.json"
        if not p.exists():
            return
        sp = json.loads(p.read_text(encoding="utf-8")).get("journals", {})
        n = 0
        for j in self.journals:
            s = next((sp[k] for k in (j.get("issn"), j.get("eissn")) if k and k in sp), None)
            if s:
                j.update({k: s.get(k) for k in ("review_days", "pub_days", "total_days")})
                j.update({"speed_n": s.get("n"), "speed_source": s.get("source"), "speed_as_of": s.get("as_of")})
                n += 1
        self.sources["speed"] = n

    def _apply_jcr_scopus(self):
        """Impact Factor + WoS edition from data/jcr.json; CiteScore/SNIP/discontinued from data/scopus.json."""
        jcr_p, sc_p = DATA / "jcr.json", DATA / "scopus.json"
        jcr = json.loads(jcr_p.read_text(encoding="utf-8")) if jcr_p.exists() else {}
        sc = json.loads(sc_p.read_text(encoding="utf-8")) if sc_p.exists() else {"by_issn": {}, "by_id": {}}
        n_jif = n_cs = 0
        for j in self.journals:
            keys = [k for k in (j.get("issn"), j.get("eissn")) if k]
            rec = next((jcr[k] for k in keys if k in jcr), None)
            if rec:
                if rec.get("jif") is not None:
                    j.update({"jif": rec["jif"], "jif_year": rec.get("jif_year"), "jif_q": rec.get("jif_q")})
                    n_jif += 1
                if rec.get("editions"):
                    j["indexes"] = sorted(set(j["indexes"]) - WOS | set(rec["editions"]), key=lambda x: (x == "Scopus", x))
                    j["wos_source"] = "Clarivate JCR"
            s = sc["by_id"].get(str(j.get("sourceid") or "")) or next((sc["by_issn"][k] for k in keys
                                                                      if k in sc["by_issn"]), None)
            if s:
                for k in ("citescore", "citescore_year", "snip", "discontinued"):
                    if s.get(k) is not None:
                        j[k] = s[k]
                n_cs += "citescore" in s
        if jcr:
            self.sources["jcr_import"] = n_jif
        if sc["by_issn"] or sc["by_id"]:
            self.sources["scopus_import"] = n_cs

    def _finalise(self):
        # Impact percentile within each field (SJR if present, else OpenAlex 2-yr citedness)
        for f in FIELDS:
            members = [j for j in self.journals if f in j["fields"]]
            vals = sorted(self._impact(j) for j in members)
            for j in members:
                pct = bisect_left(vals, self._impact(j)) / max(len(vals) - 1, 1)
                j.setdefault("_pct", {})[f] = round(min(pct, 1.0), 3)
        self._by_title = {}
        for j in self.journals:
            j["free_route"] = MODELS[j["model"]]["free"]
            # Fully open access = DOAJ-listed or verified model; SCImago's own OA flag also fires for hybrids
            j["oa"] = j["model"] in OA_MODELS or bool(j.get("doaj"))
            j["diamond"] = j["model"] == "diamond" or (bool(j.get("oa_diamond")) and j["model"] in {"s2o", "scoap3"})
            j["wos"] = bool(set(j["indexes"]) & WOS)
            j.setdefault("type", "journal")
            j["score"] = self.score(j)
            self._by_title.setdefault(norm_title(j["title"]), j)
            j["_doc"] = Counter(tokens(" ".join([j["title"], j["keywords"], " ".join(j["topics"]),
                                                 " ".join(j["categories"])])))
        self._df = Counter(t for j in self.journals for t in j["_doc"])

    @staticmethod
    def _impact(j) -> float:
        return float(j.get("sjr") or j.get("citedness") or 0)

    # --------------------------------------------------------------- scoring
    def score(self, j, field: str | None = None) -> int:
        idx = set(j["indexes"])
        s = QUART_PTS.get(j.get("quartile") or "", 0)
        s += (20 if idx & {"SCIE", "SSCI"} else 0) + (5 if "Scopus" in idx else 0)
        s += MODEL_PTS.get(j["model"], 0)
        pcts = j.get("_pct", {})
        pct = pcts.get(field) if field else (max(pcts.values()) if pcts else 0)
        s += round(15 * (pct or 0))
        return min(s, 100)

    # ---------------------------------------------------------------- public
    def public(self, j, field: str | None = None) -> dict:
        out = {k: v for k, v in j.items() if not k.startswith("_")}
        out["field_labels"] = [FIELDS[f] for f in j["fields"] if f in FIELDS]
        out["model_label"] = MODELS[j["model"]]["label"]
        out["model_desc"] = MODELS[j["model"]]["desc"]
        if field:
            out["score"] = self.score(j, field)
        out["links"] = verify_links(j)
        return out

    def get(self, key: str) -> dict | None:
        key = (key or "").strip()
        if key.upper() in self.by_issn:
            return self.by_issn[key.upper()]
        nt = norm_title(key)
        if nt in self._by_title:
            return self._by_title[nt]
        close = get_close_matches(nt, self._by_title.keys(), n=1, cutoff=0.86)
        return self._by_title[close[0]] if close else None

    def search(self, q: str = "", fields=None, quartiles=None, indexes=None, models=None,
               free_only: bool = False, sort: str = "score", limit: int = 50, offset: int = 0,
               oa_only: bool = False, diamond_only: bool = False, wos_only: bool = False, types=None,
               min_metric: str | None = None, min_value: float = 0, order: str | None = None,
               max_pub_days: int | None = None, max_review_days: int | None = None):
        if order not in ("asc", "desc"):
            order = "asc" if sort in FAST_FIRST or sort == "title" else "desc"
        fields, quartiles = set(fields or []), set(quartiles or [])
        indexes, models, types = set(indexes or []), set(models or []), set(types or [])
        if min_metric not in SORTABLE:
            min_metric = None
        qt = tokens(q)
        res = []
        for j in self.journals:
            if fields and not fields & set(j["fields"]):
                continue
            if quartiles and j.get("quartile") not in quartiles:
                continue
            if indexes and not indexes & set(j["indexes"]):
                continue
            if models and j["model"] not in models:
                continue
            if free_only and not j["free_route"]:
                continue
            if (oa_only and not j["oa"]) or (diamond_only and not j["diamond"]) or (wos_only and not j["wos"]):
                continue
            if types and j["type"] not in types:
                continue
            if min_metric and min_value and (j.get(min_metric) or 0) < min_value:
                continue
            if max_pub_days is not None and (j.get("pub_days") is None or j["pub_days"] > max_pub_days):
                continue
            if max_review_days is not None and (j.get("review_days") is None or j["review_days"] > max_review_days):
                continue
            rel = 0.0
            if q:
                hay = (j["title"] + " " + (j["publisher"] or "") + " " + (j["issn"] or "") + " " + (j["eissn"] or "")).lower()
                if q.lower() in hay:
                    rel = 5.0
                rel += self._bm25(qt, j)
                if rel <= 0:
                    continue
            res.append((rel, j))
        field = next(iter(fields)) if len(fields) == 1 else None
        if sort == "impact":
            sort = "sjr"
        if sort in SORTABLE:
            # missing values always go last, whichever direction
            present = [x for x in res if x[1].get(sort) is not None]
            missing = [x for x in res if x[1].get(sort) is None]
            present.sort(key=lambda x: x[1][sort], reverse=(order != "asc"))
            res = present + missing
        elif sort == "title":
            res.sort(key=lambda x: x[1]["title"].lower(), reverse=(order == "desc"))
        else:
            sc = lambda x: x[0] * 4 + self.score(x[1], field)  # noqa: E731
            res.sort(key=sc, reverse=(order != "asc"))
        total = len(res)
        return total, [self.public(j, field) for _, j in res[offset:offset + limit]]

    def _bm25(self, qt: list[str], j, k1=1.4, b=0.6) -> float:
        doc, n = j["_doc"], len(self.journals)
        dl = sum(doc.values()) or 1
        s = 0.0
        for t in set(qt):
            tf = doc.get(t, 0)
            if not tf:
                continue
            idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
            s += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / 40))
        return s

    def recommend(self, text: str, fields=None, free_only=True, quartiles=("Q1", "Q2"), limit=10):
        qt = tokens(text)
        fields = set(fields or [])
        cands = []
        for j in self.journals:
            if j["type"] != "journal" or (free_only and not j["free_route"]):
                continue
            if quartiles and j.get("quartile") not in quartiles:
                continue
            if fields and not fields & set(j["fields"]):
                continue
            rel = self._bm25(qt, j)
            if rel <= 0:
                continue
            cands.append((rel, j))
        if not cands:
            return []
        top = max(r for r, _ in cands)
        out = []
        for rel, j in cands:
            fit = rel / top
            combined = round(100 * (0.6 * fit + 0.4 * j["score"] / 100))
            matched = [t for t in set(qt) if t in j["_doc"]][:8]
            p = self.public(j)
            p.update({"fit": round(fit * 100), "match_score": combined, "matched_terms": matched})
            out.append(p)
        out.sort(key=lambda x: -x["match_score"])
        return out[:limit]

    def stats(self) -> dict:
        c_model = Counter(j["model"] for j in self.journals)
        c_field = Counter(f for j in self.journals for f in j["fields"])
        q12 = [j for j in self.journals if j.get("quartile") in ("Q1", "Q2")]
        return {"total": len(self.journals), "free_route": sum(j["free_route"] for j in self.journals),
                "q12": len(q12), "q12_free": sum(j["free_route"] for j in q12),
                "diamond": sum(j["diamond"] for j in self.journals), "wos": sum(j["wos"] for j in self.journals),
                "timed": sum(j.get("pub_days") is not None or j.get("review_days") is not None for j in self.journals),
                "by_model": c_model, "by_field": c_field, "by_type": Counter(j["type"] for j in self.journals)}


def verify_links(j) -> dict:
    issn = j.get("issn") or j.get("eissn") or ""
    sid = j.get("sourceid")
    return {
        "mjl": f"https://mjl.clarivate.com/search-results?issn={issn}",
        "wos": f"https://mjl.clarivate.com/search-results?issn={issn}",
        "scopus": f"https://www.scopus.com/sourceid/{sid}" if sid else "https://www.scopus.com/sources",
        "sjr": f"https://www.scimagojr.com/journalsearch.php?q={issn}",
        "doaj": f"https://doaj.org/search/journals?source=%7B%22query%22%3A%7B%22query_string%22%3A%7B%22query%22%3A%22{issn}%22%7D%7D%7D",
        "openalex": f"https://api.openalex.org/sources/issn:{issn}" if issn else None,
        "homepage": j.get("homepage"),
    }
