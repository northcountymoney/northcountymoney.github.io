# North County Money

Who funds candidates and ballot measures in Del Mar, Solana Beach and
Encinitas, California, with the City of San Diego as a reference. One
clean, auto-updating dataset and a simple website.

Federal and state money is already covered by sites like OpenSecrets and
Cal-Access. Small-city filings are not: they sit in PDFs and city portals.

## What is here

| Folder | What it holds |
| --- | --- |
| `fetch/` | One script per source, each converting to the shared format |
| `data/contributions/` | The dataset: `<city>.csv` plus `<city>.about.json` (see `data/schema.md`) |
| `tests/` | `python3 tests/run_tests.py`, no installs needed |
| `index.html` + `site-data.json` | The website, and the small summary it reads |

## Sources

| City | Where filings live | How they get here |
| --- | --- | --- |
| San Diego | [eFile-SD bulk export](https://efile.sandiego.gov/public/search/campaign/bulk-export) | `fetch/san_diego.py`, automatic |
| Solana Beach | [CampaignDocs eRetrieval](https://www.southtechhosting.com/SolanaBeachCity/CampaignDocsWebRetrieval/) | Excel export downloaded by hand (the host's robots.txt forbids robots) |
| Encinitas | [Laserfiche portal](https://portal.laserfiche.com/Portal/Browse.aspx?id=695891&repo=r-d8c5c08d) | PDFs, entered by hand |
| Del Mar | [Campaign Filings page](https://www.delmar.ca.us/858/Campaign-Filings) | PDFs, entered by hand |

## Running it

```
pip install -r requirements.txt
python3 fetch/san_diego.py
python3 fetch/build_site_data.py    # rebuild site-data.json
python3 -m http.server              # then open localhost:8000
```

These are public records. Figures are as filed with each city and may be
amended later; always check the linked original filing.
