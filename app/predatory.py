"""Predatory / hijacked journal risk assessment.

Produces *risk signals*, never a verdict. Combines: ISSN validity, presence in the
catalogue / DOAJ / OpenAlex, clone-site detection (URL vs. registered homepage),
and red-flag phrases commonly found in predatory calls for papers.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import httpx

from . import live
from .catalog import Catalog, norm_title

RED_FLAG_PATTERNS = [
    (r"global impact factor|universal impact factor|index copernicus|\bicv\b|\bsjif\b|citefactor|"
     r"scientific journal impact factor|\biijif\b|journal impact factor\s*\(jif\)\s*:\s*\d|cosmos impact factor",
     3, "Advertises a non-Clarivate 'impact factor' metric (a well-known misleading-metric tactic)."),
    (r"international scientific indexing|\bisi\s+indexed\b",
     2, "Claims 'ISI' indexing via a look-alike service (Clarivate no longer uses the ISI name for indexing)."),
    (r"(publish|publication|review)[^.]{0,40}\b(24|48|72)\s*hours|within\s+(a\s+)?(week|\d\s*days)|rapid publication|fast[- ]track",
     3, "Promises unusually fast review or publication."),
    (r"guarantee[sd]?\s+(acceptance|publication)|100\s*%\s*acceptance|assured publication",
     4, "Guarantees acceptance or publication."),
    (r"scopus\s+indexed\s+journal[s]?\s+list|we\s+(will\s+)?publish\s+in\s+scopus|scopus\s*&\s*wos\s+guaranteed",
     3, "Sells 'guaranteed Scopus/WoS' placement (typical of paper brokers)."),
    (r"dear\s+(esteemed\s+)?(author|researcher|professor|colleague|dr\.?)\s*,", 1,
     "Generic mass-mail salutation."),
    (r"\b(gmail|yahoo|hotmail|outlook|163|qq|rediffmail)\.(com|net|in|cn)\b",
     2, "Uses a free e-mail provider for editorial contact."),
    (r"(all|any)\s+(subject|discipline|field)s?\s+(are\s+)?(welcome|accepted)|multidisciplinary\s+(international\s+)?journal\s+of\s+(advanced|innovative|modern)",
     2, "Implausibly broad scope ('all subjects welcome')."),
    (r"\bapc\b[^.]{0,30}\b(only|just)\b|low\s+(cost|fee|publication charge)|discount(ed)?\s+(apc|fee)",
     1, "Markets the fee as a selling point."),
    (r"call\s+for\s+papers.{0,60}(volume|issue)\s+\d+.{0,40}(deadline|last date)",
     1, "Rolling 'call for papers' with artificial deadlines."),
    (r"google\s+scholar\s+indexed|indexed\s+in\s+google\s+scholar", 2,
     "Lists Google Scholar as an 'index' (it is a search engine, not a quality index)."),
    (r"certificate\s+of\s+publication|e-?certificate", 1, "Offers publication certificates."),
]

# Hosting platforms of large established publishers. A hijacker cannot put a clone on these.
PUBLISHER_PLATFORMS = {
    "sciencedirect.com", "elsevier.com", "cell.com", "thelancet.com", "springer.com", "springernature.com",
    "nature.com", "biomedcentral.com", "ieee.org", "wiley.com", "iop.org", "iopscience.org", "oup.com",
    "tandfonline.com", "acs.org", "rsc.org", "aps.org", "aip.org", "sagepub.com", "cambridge.org",
    "mdpi.com", "frontiersin.org", "plos.org", "bmj.com", "jamanetwork.com", "nejm.org", "ahajournals.org",
    "biologists.com", "aanda.org", "edpsciences.org", "scipost.org", "beilstein-journals.org", "acm.org",
    "siam.org", "ams.org", "informs.org", "mit.edu", "jmlr.org", "who.int", "cdc.gov", "europa.eu",
    "degruyter.com", "emerald.com", "karger.com", "thieme-connect.de", "worldscientific.com", "ems.press",
}

HELP_LINKS = {
    "Think. Check. Submit.": "https://thinkchecksubmit.org/journals/",
    "Retraction Watch Hijacked Journal Checker": "https://retractionwatch.com/the-retraction-watch-hijacked-journal-checker/",
    "Web of Science Master Journal List": "https://mjl.clarivate.com/home",
    "Scopus Sources": "https://www.scopus.com/sources",
    "DOAJ": "https://doaj.org/",
}


def _domain(url: str | None) -> str | None:
    if not url:
        return None
    if "://" not in url:
        url = "http://" + url
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host or None


def _root(host: str | None) -> str:
    parts = (host or "").split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "ac", "com", "org", "edu", "gov"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


async def assess(cat: Catalog, http: httpx.AsyncClient, name: str = "", issn: str = "",
                 url: str = "", text: str = "") -> dict:
    signals: list[dict] = []
    risk = 0

    def add(kind: str, msg: str, pts: int = 0):
        nonlocal risk
        risk += pts
        signals.append({"type": kind, "text": msg})

    # Pull an ISSN out of pasted text if none was given
    if not issn and text:
        m = re.search(r"\b\d{4}-\d{3}[\dXx]\b", text)
        issn = m.group(0) if m else ""
    n_issn = live.norm_issn(issn) if issn else None

    # 1. ISSN sanity
    if issn and not n_issn:
        add("red", f"'{issn}' is not a valid ISSN format.", 3)
    elif n_issn and not live.issn_checksum_ok(n_issn):
        add("red", f"ISSN {n_issn} has an invalid check digit: it cannot be a real ISSN.", 4)
    elif n_issn:
        add("green", f"ISSN {n_issn} has a valid check digit (this alone proves little).")
    elif not name:
        add("amber", "No ISSN or journal name provided; assessment is limited to text signals.", 0)

    # 2. Catalogue match
    local = cat.get(n_issn) if n_issn else None
    if not local and name:
        local = cat.get(name)
    if local:
        add("green", f"Matches '{local['title']}' in the curated indexed catalogue "
                     f"({', '.join(local['indexes'])}, {local.get('quartile') or 'n/a'}).", -4)
        if local.get("discontinued"):
            add("red", f"Scopus has discontinued coverage of this title ({local['discontinued']}), "
                       "typically for publication-quality concerns.", 5)
        if n_issn and n_issn not in {local.get("issn"), local.get("eissn")}:
            add("red", f"Name matches '{local['title']}' but the ISSN differs "
                       f"(official: {local.get('issn')} / {local.get('eissn')}). Possible clone.", 4)

    # 3. Live OpenAlex / DOAJ
    oa = doaj = None
    issns = [i for i in [n_issn, local and local.get("issn"), local and local.get("eissn")] if i]
    if issns:
        res = await live.lookup(http, issns)
        oa, doaj = res["openalex"], res["doaj"]
    if not oa and name:
        hits = await live.openalex_search(http, name, limit=5)
        nt = norm_title(name)
        oa = next((h for h in hits if norm_title(h.get("display_name")) == nt), None)
        if oa and not doaj and oa.get("issn_l"):
            doaj = await live.doaj_by_issn(http, oa["issn_l"])
    if oa:
        h = oa.get("h_index") or 0
        add("green" if h >= 20 else "amber",
            f"Found in OpenAlex as '{oa.get('display_name')}' ({oa.get('publisher') or 'publisher unknown'}), "
            f"h-index {h}, {oa.get('works_count') or 0} works.", -2 if h >= 20 else 0)
        wc, cites = oa.get("works_count") or 0, oa.get("cited_by_count") or 0
        if wc > 3000 and cites / max(wc, 1) < 1.0:
            add("red", "Very high output with very few citations per paper (mass-publishing pattern).", 3)
        if oa.get("is_oa") and not oa.get("is_in_doaj") and not doaj:
            add("amber", "Open-access journal that is not listed in DOAJ.", 2)
    elif name or n_issn:
        add("red", "Not found in OpenAlex: no trace in the open scholarly record.", 3)
    if doaj:
        add("green", "Listed in DOAJ (vetted open-access directory)."
                     + (" Holds the DOAJ Seal." if doaj.get("doaj_seal") else ""), -3)

    # 4. Clone / hijack check
    dom = _domain(url)
    official = _domain((oa or {}).get("homepage_url") or (local or {}).get("homepage"))
    if dom and official:
        if _root(dom) != _root(official) and _root(dom) in PUBLISHER_PLATFORMS:
            add("amber", f"'{dom}' is a major publisher platform but differs from the registered homepage "
                         f"'{official}'. Confirm the journal page is reached from the publisher's own site.", 0)
        elif _root(dom) != _root(official):
            add("red", f"Website domain '{dom}' does not match the registered homepage '{official}'. "
                       "This is how hijacked/cloned journals operate.", 5)
        else:
            add("green", f"Website domain matches the registered homepage ({official}).", -1)
    elif dom:
        add("amber", f"Could not confirm that '{dom}' is the journal's official site.", 1)

    # 5. Text red flags
    if text:
        low = text.lower()
        for pat, pts, msg in RED_FLAG_PATTERNS:
            if re.search(pat, low):
                add("red" if pts >= 3 else "amber", msg, pts)

    risk = max(0, min(risk * 7, 100))
    level = "high" if risk >= 45 else "medium" if risk >= 20 else "low"
    return {
        "risk_score": risk, "risk_level": level, "signals": signals,
        "matched_journal": cat.public(local) if local else None,
        "openalex": oa, "doaj": doaj, "help_links": HELP_LINKS,
        "disclaimer": "Automated risk signals, not a verdict. Always confirm indexing on the official "
                      "Web of Science MJL and Scopus Sources pages and use Think. Check. Submit.",
    }
