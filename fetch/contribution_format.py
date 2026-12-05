"""The one shared format every city's contributions are converted into.

Each fetcher (San Diego, Solana Beach, hand-entered PDFs) turns its own
source rows into plain dictionaries with exactly these keys, so the
website only ever has to understand one shape. See data/schema.md.
"""

import csv
import json
import re
from pathlib import Path

# A value starting with a house number, like "5300 Marlborough Drive"
STREET_NUMBER_PATTERN = re.compile(r"^\s*\d+\s+\w")

# Individual donors are never named: their gifts are added up under this name
INDIVIDUAL_CONTRIBUTIONS = "Individual contributions"

# ----- The columns, in the order they appear in the CSV -----
FIELDS = [
    "city",               # "San Diego", "Solana Beach", "Encinitas" or "Del Mar"
    "committee_id",       # State (FPPC) committee ID, the most reliable key
    "committee_name",     # Committee name as filed
    "committee_type",     # candidate, measure, general, primarily-formed, or blank
    "source_form",        # "460-A" (regular report) or "497" (late, 24-hour report)
    "filing_id",          # The filing's ID in the city's system
    "contributor_name",   # The group's name; people are summed as "Individual contributions"
    "contributor_type",   # person, committee, party, small-contributor-committee, other
    "contributor_city",
    "contributor_state",
    "contributor_zip",    # First 5 digits only
    "contributor_employer",
    "contributor_occupation",
    "date",               # YYYY-MM-DD
    "amount",             # Dollars, as a number
    "filing_url",         # Link a reader can follow to check the original
]

# ----- Translating the state's codes into plain words -----
CONTRIBUTOR_TYPES = {
    "IND": "person",
    "COM": "committee",
    "PTY": "party",
    "SCC": "small-contributor-committee",
    "OTH": "other",
}

COMMITTEE_TYPES = {
    "C": "candidate",
    "B": "measure",
    "G": "general",
    "P": "primarily-formed",  # formed to support or oppose one candidate or measure
}


def contributor_type_from_code(entity_code):
    """Turn a state entity code like "IND" into a plain word like "person"."""
    return CONTRIBUTOR_TYPES.get((entity_code or "").strip().upper(), "other")


def committee_type_from_code(committee_code):
    """Turn a state committee code like "C" into a plain word like "candidate"."""
    return COMMITTEE_TYPES.get((committee_code or "").strip().upper(), "")


def date_from_state_format(raw_date):
    """Turn "20261012" (the state's format) into "2026-10-12". Blank stays blank."""
    text = str(raw_date or "").strip()
    if len(text) != 8 or not text.isdigit():
        return ""
    return f"{text[0:4]}-{text[4:6]}-{text[6:8]}"


def five_digit_zip(raw_zip):
    """Keep only the first 5 digits of a ZIP code ("92129-1234" becomes "92129").

    A ZIP that is too short or not digits (a filer's typo) becomes blank.
    """
    first_five = str(raw_zip or "").strip()[:5]
    if len(first_five) != 5 or not first_five.isdigit():
        return ""
    return first_five


def city_without_street_address(raw_city):
    """Blank a city field that holds a street address ("5300 Main Drive").

    Some filers type their street into the city box. Street addresses must
    never be published, so such a value is dropped rather than shown.
    """
    city = clean_text(raw_city)
    if STREET_NUMBER_PATTERN.match(city):
        return ""
    return city


def clean_text(raw_value):
    """Trim spaces and turn empty or placeholder values into a blank string."""
    text = str(raw_value or "").strip()
    if text.upper() in {"N/A", "NA", "NONE", "FALSE"}:
        return ""
    return text


def person_or_group_name(first_name, last_name):
    """People are filed as last + first; groups use the last-name field alone."""
    first = clean_text(first_name)
    last = clean_text(last_name)
    return f"{first} {last}".strip()


def lump_individual_contributions(contributions):
    """Replace each individual donor's row with sums that name no one.

    People's gifts on the same filing, from the same city, state and ZIP, are
    added into one "Individual contributions" row dated with the latest gift.
    Employer and occupation are dropped, since they can point to one person.
    Groups (businesses, committees, parties, unions) stay named, row by row.
    """
    group_rows = []
    sums = {}
    for row in contributions:
        # Groups are kept exactly as filed
        if row["contributor_type"] != "person":
            group_rows.append(row)
            continue

        # Start a sum the first time this filing and place appear
        key = (row["city"], row["committee_id"], row["source_form"], row["filing_id"], row["filing_url"],
               row["contributor_city"], row["contributor_state"], row["contributor_zip"])
        if key not in sums:
            sums[key] = dict(row, contributor_name=INDIVIDUAL_CONTRIBUTIONS,
                             contributor_employer="", contributor_occupation="", date="", amount=0.0)

        # Add this gift to its sum
        lumped = sums[key]
        lumped["amount"] = round(lumped["amount"] + float(row["amount"] or 0), 2)
        lumped["date"] = max(lumped["date"], row["date"])

    return group_rows + list(sums.values())


def write_csv(rows, csv_path):
    """Write rows to a CSV with the shared column order."""
    csv_path = Path(csv_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_about(about, json_path):
    """Write a small JSON note saying where the data came from and when."""
    json_path = Path(json_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(about, indent=2) + "\n", encoding="utf-8")
