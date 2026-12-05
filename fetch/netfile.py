"""Fetch Oceanside, Carlsbad, Escondido and Poway contributions from NetFile.

These four cities take campaign filings through NetFile, whose public portal
offers one zipped Excel file of every electronically filed transaction per
city and year. This script:

  1. checks NetFile's robots.txt allows this project's user agent,
  2. downloads each city's yearly file (pausing between requests),
  3. keeps contributions received (Form 460 Schedule A, Form 497 part 1),
  4. keeps only the newest amendment of each report,
  5. drops 497 rows that were later repeated on a 460 (to avoid counting twice),
  6. sums individual donors' gifts, so no person is named,
  7. writes data/contributions/<city>.csv and <city>.about.json per city.

If a city's file can't be read, that city's old CSV is left untouched.

NetFile sits behind Cloudflare, which answers GitHub's servers with a bot
challenge (HTTP 403, "Just a moment..."). This script never tries to get
around that. Instead, a yearly file saved by hand from NetFile's portal into
data/netfile-exports/ (named like efile_CAR_2026.zip) is used in place of a
download. That folder is ignored by git, since the files name donors.

Run it with:     python3 fetch/netfile.py
Check only:      python3 fetch/netfile.py --check-only
                 (downloads and prints each file's sheet and column names and
                 row counts, writes nothing; used to spot format changes)
Needs:           pip install openpyxl xlrd   (only for reading the Excel files)
"""

import datetime
import io
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zipfile
from pathlib import Path

from contribution_format import (
    city_without_street_address,
    clean_text,
    committee_type_from_code,
    contributor_type_from_code,
    five_digit_zip,
    lump_individual_contributions,
    person_or_group_name,
    write_about,
    write_csv,
)

# ----- Settings -----
# Each city's NetFile agency code and the file name its CSV is written to
CITIES = {
    "Oceanside": {"agency_code": "OCN", "file_name": "oceanside"},
    "Carlsbad": {"agency_code": "CAR", "file_name": "carlsbad"},
    "Escondido": {"agency_code": "ESC", "file_name": "escondido"},
    "Poway": {"agency_code": "POWAY", "file_name": "poway"},
}
FIRST_YEAR = 2022  # the same start year as the other cities

YEARLY_EXPORT = "https://public.netfile.com/pub2/excel/{agency_code}Browsable/efile_{agency_code}_{year}.zip"
ROBOTS_FILE = "https://public.netfile.com/robots.txt"
AGENCY_PORTAL = "https://public.netfile.com/pub2/?AID={agency_code}"  # each city's list of filings

USER_AGENT = "NorthCountyMoney-data/0.1 (non-commercial public-interest project; https://northcountymoney.github.io)"
POLITE_PAUSE_SECONDS = 5  # between downloads

REPO_ROOT = Path(__file__).resolve().parent.parent
SAVED_EXPORTS_FOLDER = REPO_ROOT / "data" / "netfile-exports"  # hand-saved files; never committed
OUTPUT_FOLDER = REPO_ROOT / "data" / "contributions"

# Sheets are found by a piece of their name, so small renames don't break things
REGULAR_SHEET_HINTS = ("A-Contrib", "F460-A")    # Form 460 Schedule A
LATE_SHEET_HINTS = ("F497P1", "S497", "497")     # Form 497 late contributions
SUMMARY_SHEET_HINTS = ("Summary",)               # Form 460 cover and totals
LATE_CONTRIBUTION_RECEIVED = "F497P1"            # P2 rows are money *given*, not received

# Each value we need, and the column names it has gone by in NetFile and CAL files
COLUMN_NAMES = {
    "committee_id": ["Filer_ID"],
    "committee_name": ["Filer_NamL"],
    "committee_type": ["Committee_Type", "Cmtte_Type"],
    "report_number": ["Report_Num"],          # 000 = original, 001 = first amendment...
    "period_start": ["From_Date"],
    "period_end": ["Thru_Date"],
    "filed_date": ["Rpt_Date"],              # the day the report was filed
    "form_type": ["Form_Type"],
    "transaction_id": ["Tran_ID"],
    "entity_code": ["Entity_Cd"],
    "last_name": ["Tran_NamL", "Ctrib_NamL", "Enty_NamL"],
    "first_name": ["Tran_NamF", "Ctrib_NamF", "Enty_NamF"],
    "city": ["Tran_City", "Ctrib_City", "Enty_City"],
    "state": ["Tran_State", "Tran_ST", "Ctrib_ST", "Enty_ST"],
    "zip": ["Tran_Zip4", "Tran_ZIP4", "Ctrib_ZIP4", "Enty_ZIP4", "Enty_Zip4"],
    "employer": ["Tran_Emp", "Ctrib_Emp"],
    "occupation": ["Tran_Occ", "Ctrib_Occ"],
    "date": ["Tran_Date", "Rcpt_Date", "Ctrib_Date"],
    "amount": ["Tran_Amt1", "Amount"],
}
REQUIRED_VALUES = ["committee_id", "committee_name", "last_name", "date", "amount"]


# ===== Reading values out of a row =====

def value(row, name):
    """The first non-blank column among the names a value has gone by."""
    for column in COLUMN_NAMES[name]:
        raw = row.get(column)
        if raw in (None, ""):
            continue
        # Excel can turn an ID like 1470001 into 1470001.0; keep IDs whole
        if name != "amount" and isinstance(raw, float) and raw.is_integer():
            return str(int(raw))
        return raw
    return ""


def missing_values(column_headings):
    """Which required values have none of their column names in this sheet."""
    headings = set(column_headings)
    return [name for name in REQUIRED_VALUES if not headings & set(COLUMN_NAMES[name])]


def iso_date(raw_date):
    """Turn an Excel date, "2026-10-12", "10/12/2026" or "20261012" into "2026-10-12"."""
    if isinstance(raw_date, (datetime.date, datetime.datetime)):
        return raw_date.strftime("%Y-%m-%d")
    text = str(raw_date or "").strip()[:10]
    for date_format in ("%Y-%m-%d", "%m/%d/%Y", "%Y%m%d"):
        try:
            return datetime.datetime.strptime(text, date_format).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def report_key(row):
    """Every version of one report shares its committee, form and period."""
    form = "497" if "497" in str(value(row, "form_type")) else "460"
    return (str(value(row, "committee_id")), form, iso_date(value(row, "period_start")),
            iso_date(value(row, "period_end")))


def filing_id(row):
    """NetFile's export has no filing number, so one is made: committee, period end (or
    filing date for a 497, which covers no period) and version."""
    committee_id, _form, _start, period_end = report_key(row)
    report_date = period_end or iso_date(value(row, "filed_date"))
    return f"{committee_id}-{report_date}-{amendment_number(row):03d}"


def amendment_number(row):
    """The report's version as a number (0 for the original)."""
    try:
        return int(float(value(row, "report_number") or 0))
    except ValueError:
        return 0


# ===== Cleaning up the raw rows =====

def keep_latest_amendments(rows):
    """When a report was amended, keep only the rows from its newest version.

    A 497 covers no period, so its versions can't be matched up this way;
    those rows are kept here and their repeats dropped by transaction ID.
    """
    newest_version = {}
    for row in rows:
        key = report_key(row)
        newest_version[key] = max(newest_version.get(key, 0), amendment_number(row))
    return [
        row for row in rows
        if not report_key(row)[3] or amendment_number(row) == newest_version[report_key(row)]
    ]


def newness(row):
    """Sorts a row's report from oldest to newest: period end, filing date, then version."""
    return (iso_date(value(row, "period_end")), iso_date(value(row, "filed_date")), amendment_number(row))


def drop_refiled_duplicates(rows):
    """Keep one copy of a transaction a committee reported on two overlapping reports."""
    newest_copy = {}
    rows_without_id = []
    for row in rows:
        transaction_id = str(value(row, "transaction_id")).strip()
        if not transaction_id:
            rows_without_id.append(row)
            continue
        key = (str(value(row, "committee_id")), transaction_id)
        current = newest_copy.get(key)
        if current is None or newness(row) > newness(current):
            newest_copy[key] = row
    return list(newest_copy.values()) + rows_without_id


def latest_report_end_dates(rows):
    """For each committee, the last day covered by any of its Form 460 reports."""
    latest_end = {}
    for row in rows:
        committee_id = str(value(row, "committee_id"))
        period_end = iso_date(value(row, "period_end"))
        if committee_id and period_end > latest_end.get(committee_id, ""):
            latest_end[committee_id] = period_end
    return latest_end


# ===== Converting to the shared format =====

def convert_row(row, city_name, agency_code, source_form, committee_type=""):
    """One NetFile contribution row becomes one shared-format contribution."""
    return {
        "city": city_name,
        "committee_id": str(value(row, "committee_id")).strip(),
        "committee_name": clean_text(value(row, "committee_name")),
        "committee_type": committee_type_from_code(value(row, "committee_type")) or committee_type,
        "source_form": source_form,
        "filing_id": filing_id(row),
        "contributor_name": person_or_group_name(value(row, "first_name"), value(row, "last_name")),
        "contributor_type": contributor_type_from_code(value(row, "entity_code")),
        "contributor_city": city_without_street_address(value(row, "city")),
        "contributor_state": clean_text(value(row, "state")),
        "contributor_zip": five_digit_zip(value(row, "zip")),
        "contributor_employer": clean_text(value(row, "employer")),
        "contributor_occupation": clean_text(value(row, "occupation")),
        "date": iso_date(value(row, "date")),
        "amount": float(value(row, "amount") or 0),
        "filing_url": AGENCY_PORTAL.format(agency_code=agency_code),
    }


def build_contributions(years_of_sheets, city_name, agency_code):
    """Turn one city's downloaded years into one clean list of contributions.

    A 497 late contribution is repeated on the committee's next Form 460, so
    a 497 row is kept only if it is dated after the committee's latest 460.
    """
    # Pool every year's rows together
    regular_rows, late_rows, summary_rows = [], [], []
    for sheets in years_of_sheets:
        regular_rows += sheets["regular"]
        late_rows += sheets["late"]
        summary_rows += sheets["summary"]

    # Drop superseded amendments, then transactions reported twice
    regular_rows = drop_refiled_duplicates(keep_latest_amendments(regular_rows))
    late_rows = drop_refiled_duplicates(keep_latest_amendments(late_rows))

    # Regular reports: every Schedule A row counts
    contributions = [convert_row(row, city_name, agency_code, "460-A") for row in regular_rows]

    # Each committee's type, for 497 rows that don't state it
    committee_types = {}
    for row in summary_rows + regular_rows:
        committee_type = committee_type_from_code(value(row, "committee_type"))
        if committee_type:
            committee_types[str(value(row, "committee_id"))] = committee_type

    # Late reports: only money received, and only if no 460 covers it yet
    latest_end = latest_report_end_dates(summary_rows + regular_rows)
    for row in late_rows:
        form_type = str(value(row, "form_type")).strip()
        if form_type and form_type != LATE_CONTRIBUTION_RECEIVED:
            continue
        committee_id = str(value(row, "committee_id"))
        if iso_date(value(row, "date")) <= latest_end.get(committee_id, ""):
            continue  # already counted on a Form 460
        contributions.append(convert_row(row, city_name, agency_code, "497", committee_types.get(committee_id, "")))

    # Individual donors are summed, never named
    contributions = lump_individual_contributions(contributions)

    # A stable order so the files diff cleanly day to day
    contributions.sort(key=lambda c: (c["committee_name"], c["date"], c["contributor_name"], c["amount"]))
    return contributions


# ===== Downloading =====

def robots_allow_us():
    """True if NetFile's robots.txt lets this project's user agent fetch the exports."""
    robots = urllib.robotparser.RobotFileParser()
    request = urllib.request.Request(ROBOTS_FILE, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        robots.parse(response.read().decode("utf-8", "replace").splitlines())
    sample_export = YEARLY_EXPORT.format(agency_code="CAR", year=FIRST_YEAR)
    return robots.can_fetch(USER_AGENT, sample_export)


def fetch_url(url):
    """Download a URL and return its bytes, or None if it isn't there (404)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        # Say who refused and why (a Cloudflare challenge looks different from a missing file)
        reason = f"HTTP {error.code} from {error.headers.get('Server', '?')}"
        if error.headers.get("cf-mitigated"):
            reason += f", Cloudflare: {error.headers['cf-mitigated']}"
        page_title = error.read(2000).decode("utf-8", "replace").split("<title>")[-1].split("</title>")[0]
        raise RuntimeError(f"{reason}; page title: {page_title.strip()[:80]!r}") from None


def find_sheet(sheet_names, hints):
    """The first sheet whose name contains one of the hints (skipping 497 part 2)."""
    for hint in hints:
        for sheet_name in sheet_names:
            if hint.lower() in sheet_name.lower() and "P2" not in sheet_name:
                return sheet_name
    return None


def read_workbook(file_name, file_bytes):
    """Read every sheet of an .xlsx or .xls file into {sheet name: list of row dictionaries}."""
    if file_name.lower().endswith(".xlsx"):
        import openpyxl  # imported here so the tests can run without it installed
        workbook = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True)
        sheets = {name: list(workbook[name].iter_rows(values_only=True)) for name in workbook.sheetnames}
    else:
        import xlrd
        workbook = xlrd.open_workbook(file_contents=file_bytes)
        sheets = {sheet.name: [sheet.row_values(i) for i in range(sheet.nrows)] for sheet in workbook.sheets()}

    tables = {}
    for name, rows in sheets.items():
        headings = [str(heading or "").strip() for heading in (rows[0] if rows else [])]
        tables[name] = [dict(zip(headings, row)) for row in rows[1:]]
    return tables


def download_year(agency_code, year):
    """One city's year as {"regular", "late", "summary"} rows, or None if NetFile has no file."""
    # A file saved by hand wins; otherwise download it (pausing first, to be polite)
    saved_file = SAVED_EXPORTS_FOLDER / f"efile_{agency_code}_{year}.zip"
    if saved_file.exists():
        zip_bytes = saved_file.read_bytes()
    else:
        time.sleep(POLITE_PAUSE_SECONDS)
        zip_bytes = fetch_url(YEARLY_EXPORT.format(agency_code=agency_code, year=year))
    if zip_bytes is None:
        return None

    # The zip holds one Excel file
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        excel_names = [name for name in archive.namelist() if name.lower().endswith((".xlsx", ".xls"))]
        if not excel_names:
            raise ValueError(f"no Excel file inside the zip (found {archive.namelist()})")
        tables = read_workbook(excel_names[0], archive.read(excel_names[0]))

    # Pick out the three sheets we use
    regular_sheet = find_sheet(tables, REGULAR_SHEET_HINTS)
    if regular_sheet is None:
        raise ValueError(f"no Schedule A sheet (sheets: {list(tables)})")
    late_sheet = find_sheet(tables, LATE_SHEET_HINTS)
    summary_sheet = find_sheet(tables, SUMMARY_SHEET_HINTS)
    return {
        "regular": tables[regular_sheet],
        "late": tables.get(late_sheet, []),
        "summary": tables.get(summary_sheet, []),
        "sheet_names": list(tables),
    }


def describe_year(city_name, year, sheets):
    """Print a year's sheets, column names and row counts (no donor data)."""
    if sheets is None:
        print(f"{city_name} {year}: no file")
        return
    print(f"{city_name} {year}: sheets {sheets['sheet_names']}")
    for part in ("regular", "late", "summary"):
        rows = sheets[part]
        headings = list(rows[0].keys()) if rows else []
        problems = missing_values(headings) if part != "summary" and rows else []
        print(f"  {part}: {len(rows)} rows; columns {headings}")
        if problems:
            print(f"  {part}: MISSING {problems}")


# ===== Running it =====

def main():
    check_only = "--check-only" in sys.argv
    years = range(FIRST_YEAR, datetime.date.today().year + 1)

    # Respect the host's wishes before downloading anything
    if not robots_allow_us():
        print("NetFile's robots.txt does not allow this user agent; nothing fetched.")
        return 1

    failed_cities = []
    for city_name, city in CITIES.items():
        agency_code = city["agency_code"]

        # Download every year; one failure skips the whole city, keeping its old CSV
        try:
            years_of_sheets = []
            for year in years:
                sheets = download_year(agency_code, year)
                if check_only:
                    describe_year(city_name, year, sheets)
                if sheets is not None:
                    years_of_sheets.append(sheets)
        except Exception as error:  # network trouble or a changed format
            print(f"{city_name}: could not read NetFile's files ({error}); keeping the old data")
            failed_cities.append(city_name)
            continue

        if check_only:
            continue

        # Refuse to write a file from sheets that lack the columns we need
        problems = [name for sheets in years_of_sheets for part in ("regular", "late")
                    if sheets[part] for name in missing_values(sheets[part][0].keys())]
        if problems or not years_of_sheets:
            print(f"{city_name}: files are missing {sorted(set(problems)) or 'every year'}; keeping the old data")
            failed_cities.append(city_name)
            continue

        # Convert and write this city's files
        contributions = build_contributions(years_of_sheets, city_name, agency_code)
        write_csv(contributions, OUTPUT_FOLDER / f"{city['file_name']}.csv")
        write_about({
            "city": city_name,
            "source": AGENCY_PORTAL.format(agency_code=agency_code),
            "years": f"{FIRST_YEAR}-{years[-1]}",
            "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes"),
            "note": "Electronically filed statements only; paper filings are not included.",
            "row_count": len(contributions),  # individual gifts are summed, so rows are not gifts
        }, OUTPUT_FOLDER / f"{city['file_name']}.about.json")
        print(f"{city_name}: wrote {len(contributions)} contributions")

    # Fail the step (so it shows in the Action) only if every city failed
    return 1 if len(failed_cities) == len(CITIES) else 0


if __name__ == "__main__":
    sys.exit(main())
