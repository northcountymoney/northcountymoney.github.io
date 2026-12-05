"""Summarize every city's contributions into one small file for the website.

The full CSVs are too big for a phone to download, so this script adds up,
for each committee, its total raised, its top donors, its top employers and
where its money came from (this city, elsewhere in California, out of state).

Run it with:  python3 fetch/build_site_data.py
Reads:        data/contributions/<city>.csv  (any number of cities)
Writes:       site-data.json   (next to index.html, served by GitHub Pages)
"""

import csv
import datetime
import json
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_FOLDER = REPO_ROOT / "data" / "contributions"
OUTPUT_FILE = REPO_ROOT / "site-data.json"

TOP_LIST_LENGTH = 10  # donors and employers shown per committee
HOME_STATE = "CA"


# ===== Reading =====

def read_city_rows(data_folder):
    """Read every data/contributions/<city>.csv into one list of dictionaries."""
    rows = []
    for csv_path in sorted(Path(data_folder).glob("*.csv")):
        with csv_path.open(encoding="utf-8") as csv_file:
            rows += list(csv.DictReader(csv_file))
    return rows


# ===== Adding up =====

def money_origin(row):
    """Sort a contribution into "this city", "elsewhere in CA" or "out of state"."""
    contributor_city = row["contributor_city"].strip().lower()
    contributor_state = row["contributor_state"].strip().upper()
    if contributor_city and contributor_city == row["city"].strip().lower():
        return "this_city"
    if contributor_state == HOME_STATE:
        return "elsewhere_in_ca"
    if contributor_state:
        return "out_of_state"
    return "unknown"


def top_entries(totals_by_name, how_many):
    """The largest entries of a {name: dollars} dictionary, as a sorted list."""
    largest = sorted(totals_by_name.items(), key=lambda pair: (-pair[1], pair[0]))
    return [{"name": name, "amount": round(amount, 2)} for name, amount in largest[:how_many]]


def summarize_committees(rows):
    """One summary per committee: totals, top donors, top employers, origins."""
    committees = {}
    donor_totals = defaultdict(lambda: defaultdict(float))
    employer_totals = defaultdict(lambda: defaultdict(float))

    for row in rows:
        key = (row["city"], row["committee_id"])
        amount = float(row["amount"] or 0)

        # Start a committee's summary the first time it appears
        if key not in committees:
            committees[key] = {
                "city": row["city"],
                "committee_id": row["committee_id"],
                "committee_name": row["committee_name"],
                "committee_type": row["committee_type"],
                "filing_url": row["filing_url"],
                "total": 0.0,
                "contribution_count": 0,
                "first_date": "",
                "last_date": "",
                "origins": {"this_city": 0.0, "elsewhere_in_ca": 0.0, "out_of_state": 0.0, "unknown": 0.0},
            }
        summary = committees[key]

        # Add this contribution to the running totals
        summary["total"] += amount
        summary["contribution_count"] += 1
        summary["origins"][money_origin(row)] += amount
        if row["date"] and (not summary["first_date"] or row["date"] < summary["first_date"]):
            summary["first_date"] = row["date"]
        if row["date"] > summary["last_date"]:
            summary["last_date"] = row["date"]
        donor_totals[key][row["contributor_name"] or "(name not given)"] += amount
        if row["contributor_employer"]:
            employer_totals[key][row["contributor_employer"]] += amount

    # Round the money and attach the top lists
    for key, summary in committees.items():
        summary["total"] = round(summary["total"], 2)
        summary["origins"] = {origin: round(dollars, 2) for origin, dollars in summary["origins"].items()}
        summary["top_donors"] = top_entries(donor_totals[key], TOP_LIST_LENGTH)
        summary["top_employers"] = top_entries(employer_totals[key], TOP_LIST_LENGTH)

    return sorted(committees.values(), key=lambda c: (c["city"], -c["total"]))


def read_sources(data_folder):
    """Collect each city's about.json note, so the site can say where data came from."""
    return [
        json.loads(about_path.read_text(encoding="utf-8"))
        for about_path in sorted(Path(data_folder).glob("*.about.json"))
    ]


# ===== Running it =====

def main():
    rows = read_city_rows(DATA_FOLDER)
    site_data = {
        "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes"),
        "sources": read_sources(DATA_FOLDER),
        "committees": summarize_committees(rows),
    }
    OUTPUT_FILE.write_text(json.dumps(site_data, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Summarized {len(rows)} contributions into {len(site_data['committees'])} committees")


if __name__ == "__main__":
    main()
