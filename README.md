# Journal Compass

*Created with ♥ by **Dr. Agughasi Victor Ikechukwu**, Department of Computer Science and Medical Engineering,
Dayananda Sagar University, Bangalore, Karnataka, India.*

A web and mobile-friendly (installable PWA) app that helps researchers find **Web of Science SCIE/SSCI and
Scopus Q1/Q2 journals they can publish in without paying an APC**, rank them by field, spot predatory
or hijacked journals, and get advice from an AI publication advisor powered by Claude.

## What counts as "free to publish"

| Model | Meaning | Example |
|---|---|---|
| Diamond OA | Open access, no APC | JMLR, SciPost Physics, Bulletin of the WHO |
| Subscribe-to-Open | OA paid for by library subscriptions | Astronomy & Astrophysics, JEMS |
| SCOAP3 | OA; the SCOAP3 consortium pays the APC for eligible HEP papers | JHEP, Physics Letters B |
| Hybrid | Free if you choose the subscription route; OA is optional and paid | Physics in Medicine and Biology, IEEE TPAMI |
| Subscription | No APC | Annals of Mathematics, NEJM |
| APC required | Shown for reference and excluded when "No-APC route only" is on | Artificial Intelligence Review (now fully OA), IEEE Access |

## Features

- **Explore and rank.** Filter by 14 fields (Engineering, Physical Sciences, Biological Sciences and others),
  quartile, SCIE/SSCI/Scopus and publishing model. Each journal gets a **Publish Score** out of 100:
  quartile (35) + indexing (25) + free route (25) + impact percentile within its field (15).
- **SCImago-style table view.** Switch Explore to *Table* for SJR with quartile badge, publishing model,
  H index, Total Docs. (year / 3 years), Total Refs., Total Citations (3 years), Citable Docs. (3 years),
  Citations / Doc. (2 years), Ref. / Doc., %Female and country flag. Click a column header to sort
  (click again to reverse). Switches: *No-APC route only*, *Only Open Access* (DOAJ-listed or verified),
  *Only Diamond Open Access*, *Only WoS*; plus "Display journals with at least N <metric>" and a source-type selector.
- **Publication speed.** Median *review time* (submission → acceptance) and *acceptance → online publication*
  per journal, from the article history dates publishers deposit in Crossref (Springer Nature, Wiley, IOP,
  Taylor & Francis…) and PubMed (biomedical journals incl. Elsevier, MDPI, PLOS). Filter with the ⚡ Speed row
  or the *Fast publishing* preset, sort "fastest first", and ask the advisor for fast journals. Publishers that
  release no dates openly (most IEEE and ACS titles) show "–". Refresh with `scripts/compute_speed.py`.
- **Match my paper.** Paste an abstract to get journals ranked by topical fit (BM25 over scope keywords
  and OpenAlex topics) combined with the Publish Score.
- **Predatory check.** Give it a journal name, ISSN, URL or a pasted invitation e-mail. It checks the
  ISSN check digit, OpenAlex and DOAJ, compares the website with the registered homepage
  (clone/hijack detection), and looks for red-flag phrases such as fake impact factors or guaranteed
  acceptance. The result is a list of risk signals, not a verdict.
- **AI Advisor.** Gemini (`GEMINI_API_KEY`) or Claude (`ANTHROPIC_API_KEY`) answers through tool calls
  over the catalogue, the predatory checker and live OpenAlex/DOAJ lookups, so its suggestions come from
  data rather than memory. To keep answers to about 2-3 seconds, the server first looks up the relevant
  journals locally and sends them with the question, so one model call usually answers (tools remain
  available for anything else). Gemini tries `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite`, then
  `gemini-3.5-flash`, with low thinking, and skips a busy model for 5 minutes. Without a key the advisor
  runs in a rule-based offline mode.
- **Verify links** on every card: Web of Science MJL, SJR, DOAJ and the journal's own site.

## Run it

```powershell
copy .env.example .env      # add GEMINI_API_KEY or ANTHROPIC_API_KEY for the AI advisor (optional)
.\run.ps1                   # http://localhost:8000
```

`run.ps1` automatically imports any newer SCImago (`scimagojr*.csv`) or DOAJ CSV saved in `data\raw`.

To install it on a phone, open the site and choose "Add to Home Screen". To reach it from other devices
on your network, use `http://<your-PC-IP>:8000`.

## Data and how to scale it

The app ships with **140 hand-curated journals** (`data/journals_seed.json`). Each one was verified
against OpenAlex and DOAJ by `scripts/enrich_seed.py`: all 140 ISSNs resolved, and 5 entries where
DOAJ shows an APC were corrected. Re-run the script at any time:

```powershell
.venv\Scripts\python scripts\enrich_seed.py
```

To cover every Scopus Q1/Q2 journal with official quartiles, download two free files yourself and import them:

1. **SCImago SJR**: https://www.scimagojr.com/journalrank.php → "Download data"
   `.venv\Scripts\python scripts\import_sjr.py "scimagojr 2024.csv"`
2. **DOAJ CSV**: https://doaj.org/csv
   `.venv\Scripts\python scripts\import_doaj.py journalcsv.csv`

After restarting, curated quartiles are replaced by SJR ones, and every Q1/Q2 Scopus journal is added
(with SJR 2025: 17,213 journals, 13,014 with a no-APC route). The APC status of imported journals comes from,
in order: DOAJ (APC or not), SCImago's "Open Access Diamond" flag, SCImago's "Open Access" flag
(assumed *APC required*), otherwise *Likely no APC* (subscription/hybrid, not hand-verified).
Imported journals are marked Scopus only: their SCIE status is unknown until checked on the MJL.

3. **Impact Factor + WoS edition (needs a JCR subscription, usually via your library)**: at
   https://jcr.clarivate.com (on campus/VPN or "Institutional sign in") browse journals, filter by edition
   (SCIE, SSCI) or category, *Export* as CSV/XLSX, and save the files in `data\raw` with `jcr` in the name.
   `run.ps1` runs `scripts/import_jcr.py`, which adds JIF, JIF quartile and the WoS edition of each journal.
4. **CiteScore**: at https://www.scopus.com/sources use "Download Scopus Source List" (a free Scopus Preview
   account may be needed) and save it in `data\raw` with `citescore` or `scopus` in the name. Elsevier's
   title list (`ext_list_*.xlsx` from https://www.elsevier.com/products/scopus/content) also works and adds the
   "discontinued by Scopus" flag, which the predatory check uses. `run.ps1` runs `scripts/import_scopus.py`.
5. **Web of Science status without a subscription**: `scripts/import_wikidata_wos.py` (run automatically by
   `run.ps1` every 30 days) fetches SCIE/SSCI/AHCI/ESCI membership from Wikidata (CC0 community data). It
   covers about 13,600 journals; checked against the 140 hand-verified journals it found 127 with 0
   disagreements. It is marked with `*` in the app because it can lag Clarivate's changes.
6. **Web of Science collection lists** (need a WoS subscription; override Wikidata when present): sign in at
   https://mjl.clarivate.com/collection-list-downloads, download SCIE / SSCI (AHCI / ESCI), and save them in
   `data\raw` with the collection in the file name (e.g. `scie_2026.csv`). JCR exports already cover SCIE/SSCI.

Every journal links to its **Web of Science** (MJL) record and its **Scopus** source page (SCImago's
source ID is the Scopus source ID), shown in cards, the table and the AI advisor's answers.

**Limitations.** Clarivate (SCIE) and Elsevier (Scopus) offer no free public API. Without the MJL lists,
WoS status covers only the curated journals, so confirm it on the MJL. SCImago's own "Open Access" flag also
marks hybrid journals (e.g. Science, JACS), so journals flagged only by SCImago and absent from DOAJ are
labelled *Check APC* rather than assumed free or paid. SciELO membership is not in the SCImago export. Indexing, quartiles and APC policies change every
year, so re-run the enrichment and imports annually.

## Deploy (Render)

1. Push this repository to GitHub.
2. On https://render.com: **New → Blueprint**, pick the repository. `render.yaml` sets everything up.
3. When asked, paste your `GEMINI_API_KEY` (and/or `ANTHROPIC_API_KEY`). Keys live only in Render, never in git.
4. Every push to `main` redeploys automatically. On the free plan the site sleeps after 15 minutes idle;
   the first visit afterwards takes about 30-50 seconds to wake up.

The committed `data/*.json` files are the processed SCImago, DOAJ and Wikidata imports, so the server
needs no downloads at start-up. To refresh them, re-import locally (see above) and push.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/journals?fields=cs-ai&quartiles=Q1&free_only=true&sort=score` | Filter and rank |
| `POST /api/recommend {text}` | Manuscript matching |
| `POST /api/check {name, issn, url, text}` | Predatory risk signals |
| `GET /api/live?q=` | Live OpenAlex/DOAJ lookup |
| `POST /api/chat {messages}` | AI advisor (server-sent events) |
