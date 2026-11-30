"""Editorial speed from article history dates (open sources only).

* Crossref "assertion" history (received / accepted / first online): Springer Nature, Wiley, IOP,
  Taylor & Francis and other publishers that deposit it.
* PubMed history (received / accepted) + electronic publication date: biomedical journals from any
  publisher, including Elsevier, MDPI, PLOS and Frontiers.

Per journal we keep medians over articles published in the last 12 months:
  review_days  = received  -> accepted   (peer review incl. revisions)
  pub_days     = accepted  -> first published online
  total_days   = received  -> first published online
"""
from __future__ import annotations

import asyncio
import re
from datetime import date, timedelta
from statistics import median

import httpx

UA = {"User-Agent": "JournalCompass/1.0 (open-source journal finder)"}
CROSSREF = "https://api.crossref.org/journals/{issn}/works"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
MIN_SAMPLES = 5
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date(v) -> date | None:
    """'2025-07-21', '24 July 2025', 'July 24, 2025', Crossref date-parts [[2025, 7, 24]]."""
    if isinstance(v, dict):
        v = v.get("date-parts")
    if isinstance(v, list):
        parts = v[0] if v and isinstance(v[0], list) else v
        if len(parts) == 3 and all(isinstance(p, int) for p in parts):
            try:
                return date(*parts)
            except ValueError:
                return None
        return None
    s = str(v or "").strip()
    if m := re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        y, mo, d = map(int, m.groups())
    elif m := re.match(r"(\d{1,2})\s+([A-Za-z]{3,})\.?\s+(\d{4})", s):
        d, mo, y = int(m[1]), MONTHS.get(m[2][:3].lower()), int(m[3])
    elif m := re.match(r"([A-Za-z]{3,})\.?\s+(\d{1,2}),?\s+(\d{4})", s):
        mo, d, y = MONTHS.get(m[1][:3].lower()), int(m[2]), int(m[3])
    else:
        return None
    try:
        return date(y, mo, d) if mo else None
    except (ValueError, TypeError):
        return None


def _days(a: date | None, b: date | None, lo: int, hi: int) -> int | None:
    if not a or not b:
        return None
    d = (b - a).days
    return d if lo <= d <= hi else None


def summarise(rows: list[tuple[date | None, date | None, date | None]], source: str) -> dict | None:
    """rows = (received, accepted, published_online) per article."""
    rev = [x for r in rows if (x := _days(r[0], r[1], 1, 1500)) is not None]
    pub = [x for r in rows if (x := _days(r[1], r[2], 0, 730)) is not None]
    tot = [x for r in rows if (x := _days(r[0], r[2], 1, 2000)) is not None]
    if len(rev) < MIN_SAMPLES and len(pub) < MIN_SAMPLES:
        return None
    out = {"source": source, "n": len(rows), "as_of": date.today().isoformat()}
    if len(rev) >= MIN_SAMPLES:
        out.update(review_days=round(median(rev)), n_review=len(rev))
    if len(pub) >= MIN_SAMPLES:
        out.update(pub_days=round(median(pub)), n_pub=len(pub))
    if len(tot) >= MIN_SAMPLES:
        out["total_days"] = round(median(tot))
    return out


# ----------------------------------------------------------------- Crossref
async def from_crossref(client: httpx.AsyncClient, issn: str, rows: int = 100) -> dict | None:
    since = (date.today() - timedelta(days=365)).isoformat()
    params = {"filter": f"from-pub-date:{since},type:journal-article", "rows": rows,
              "select": "DOI,assertion,published-online,published"}
    for attempt in range(3):
        try:
            r = await client.get(CROSSREF.format(issn=issn), params=params, headers=UA, timeout=60)
            if r.status_code == 429:
                await asyncio.sleep(5 * (attempt + 1))
                continue
            if r.status_code != 200:
                return None
            items = r.json()["message"]["items"]
            break
        except (httpx.HTTPError, ValueError, KeyError):
            await asyncio.sleep(2)
    else:
        return None
    out = []
    for it in items:
        a = {(x.get("name") or "").lower(): x.get("value") for x in it.get("assertion") or []}
        rec = parse_date(a.get("received") or a.get("date_received"))
        acc = parse_date(a.get("accepted") or a.get("date_accepted"))
        pub = parse_date(a.get("first_online")) or parse_date(it.get("published-online")) \
            or parse_date(a.get("published") or a.get("date_published"))
        if acc:
            out.append((rec, acc, pub))
    return summarise(out, "Crossref")


# ----------------------------------------------------------------- PubMed
_ART = re.compile(r"<PubmedArticle>.*?</PubmedArticle>", re.S)


def _pm_date(block: str, status: str) -> date | None:
    m = re.search(rf'<PubMedPubDate PubStatus="{status}">\s*<Year>(\d+)</Year>\s*<Month>(\d+)</Month>\s*<Day>(\d+)</Day>', block)
    return date(int(m[1]), int(m[2]), int(m[3])) if m else None


def _pm_online(block: str) -> date | None:
    m = re.search(r'<ArticleDate DateType="Electronic">\s*<Year>(\d+)</Year>\s*<Month>(\d+)</Month>\s*<Day>(\d+)</Day>', block)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    return _pm_date(block, "aheadofprint") or _pm_date(block, "epublish")


async def from_pubmed(client: httpx.AsyncClient, issn: str, retmax: int = 80, pause: float = 0.35) -> dict | None:
    end = date.today()
    start = end - timedelta(days=365)
    term = f'"{issn}"[IS] AND ("{start:%Y/%m/%d}"[dp] : "{end:%Y/%m/%d}"[dp]) AND journal article[pt]'
    p = {"tool": "journal-compass", "db": "pubmed"}
    try:
        s = await client.get(f"{EUTILS}/esearch.fcgi", params={**p, "term": term, "retmax": retmax, "retmode": "json"},
                             timeout=60)
        await asyncio.sleep(pause)
        ids = s.json()["esearchresult"]["idlist"]
        if not ids:
            return None
        x = await client.get(f"{EUTILS}/efetch.fcgi", params={**p, "id": ",".join(ids), "retmode": "xml"}, timeout=90)
        await asyncio.sleep(pause)
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    rows = []
    for block in _ART.findall(x.text):
        rec, acc = _pm_date(block, "received"), _pm_date(block, "accepted")
        if acc:
            rows.append((rec, acc, _pm_online(block)))
    return summarise(rows, "PubMed")


def speed_label(s: dict | None) -> str:
    if not s:
        return ""
    bits = []
    if s.get("review_days") is not None:
        bits.append(f"review ~{s['review_days']} d")
    if s.get("pub_days") is not None:
        bits.append(f"acceptance→online ~{s['pub_days']} d")
    return ", ".join(bits)


if __name__ == "__main__":  # quick manual check
    async def _t():
        async with httpx.AsyncClient() as c:
            print("PMB", await from_crossref(c, "0031-9155"))
            print("MedIA", await from_pubmed(c, "1361-8415"))
    asyncio.run(_t())
