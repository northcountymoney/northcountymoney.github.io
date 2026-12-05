# Entering a PDF filing

Del Mar and Encinitas post scanned PDFs, so their contributions are typed
in by hand. The daily update opens a GitHub issue called **Filings to
enter** that lists every new Form 460, 496 or 497.

1. Open the filing from the issue. Contributions are on **Schedule A**
   (and on the 497 itself for late reports).
2. Add one row per contribution to `data/contributions/del-mar.csv` or
   `data/contributions/encinitas.csv`, in the columns described in
   `data/schema.md`. Paste the PDF's address into `filing_url`.
3. Never type a street address. City, state and 5-digit ZIP only.
4. In `data/filings-seen.csv`, change that filing's `entered` to `yes`.
5. Add the filing's printed Schedule A total to `data/filing-totals.csv`, then run
   `python3 fetch/check_filing_totals.py` to confirm your rows add up.
6. Run `python3 fetch/check_contribution_files.py`. It points to any typo
   by file and line.

To avoid counting twice: if a 497 late contribution also appears on the
committee's next Form 460, enter it only once, from the 460.

## Solana Beach

Solana Beach's portal forbids robots, so after each filing deadline:

1. Open [CampaignDocs eRetrieval](https://www.southtechhosting.com/SolanaBeachCity/CampaignDocsWebRetrieval/),
   choose **Advanced Search**, search contributions, and download the Excel file.
2. Save it in `data/solana-beach-exports/`.

An importer for that Excel file comes next, once a sample export is saved.
