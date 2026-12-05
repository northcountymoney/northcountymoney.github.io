"""Tests for the fetchers. Run with:  python3 tests/run_tests.py

No installs needed: the tests feed small hand-made rows straight into the
conversion code, without downloading or opening any Excel file.
"""

import sys
from pathlib import Path

# Let the tests import the fetchers from the fetch/ folder
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "fetch"))

import contribution_format  # noqa: E402
import san_diego  # noqa: E402
import build_site_data  # noqa: E402

failures = []


def check(description, actual, expected):
    """Record a failure when actual differs from expected."""
    if actual != expected:
        failures.append(f"{description}\n    expected: {expected!r}\n    actual:   {actual!r}")


# ===== Sample rows, shaped like eFile-SD's Excel sheets =====

def regular_row(**changes):
    """A Form 460 Schedule A row; pass keyword arguments to change fields."""
    row = {
        "Filer_ID": "1460125", "Filer_NamL": "Pat Lee for Council 2026",
        "e_filing_id": "300072408", "orig_e_filing_id": "300072408",
        "Cmtte_Type": "C", "Thru_Date": "20261017",
        "Entity_Cd": "IND", "Ctrib_NamF": "Amit", "Ctrib_NamL": "Agarwal",
        "Ctrib_City": "San Diego", "Ctrib_ST": "CA", "Ctrib_ZIP4": "92129-1234",
        "Ctrib_Emp": "SmallBoard.com", "Ctrib_Occ": "CEO",
        "Rcpt_Date": "20261012", "Amount": "500.00",
    }
    row.update(changes)
    return row


def late_row(**changes):
    """A Form 497 row (a contribution received, unless Form_Type says otherwise)."""
    row = {
        "Filer_ID": "1460125", "Filer_NamL": "Pat Lee for Council 2026",
        "e_filing_id": "300072500", "orig_e_filing_id": "300072500",
        "Form_Type": "F497P1", "Entity_Cd": "COM",
        "Enty_NamF": None, "Enty_NamL": "Builders PAC",
        "Enty_City": "Encinitas", "Enty_ST": "CA", "Enty_ZIP4": "92024",
        "Ctrib_Emp": "N/A", "Ctrib_Occ": None,
        "Ctrib_Date": "20261025", "Amount": "2000.00",
    }
    row.update(changes)
    return row


def one_year(regular=(), late=(), summary=()):
    return {"regular": list(regular), "late": list(late), "summary": list(summary)}


# ===== Shared format helpers =====

check("state dates become YYYY-MM-DD",
      contribution_format.date_from_state_format("20261012"), "2026-10-12")
check("a blank date stays blank", contribution_format.date_from_state_format(None), "")
check("ZIP+4 is cut to 5 digits", contribution_format.five_digit_zip("92129-1234"), "92129")
check("a 4-digit ZIP typo becomes blank", contribution_format.five_digit_zip("9210"), "")
check("a street typed as a city is dropped",
      contribution_format.city_without_street_address("5300 Marlborough Drive"), "")
check("a real city is kept", contribution_format.city_without_street_address(" Del Mar "), "Del Mar")
check("N/A is treated as blank", contribution_format.clean_text(" N/A "), "")
check("people are named first then last",
      contribution_format.person_or_group_name("Amit", "Agarwal"), "Amit Agarwal")
check("groups keep their full name",
      contribution_format.person_or_group_name(None, "Builders PAC"), "Builders PAC")
check("IND means a person", contribution_format.contributor_type_from_code("IND"), "person")
check("an unknown code is 'other'", contribution_format.contributor_type_from_code("XYZ"), "other")

# ===== San Diego: a regular contribution is converted fully =====

result = san_diego.build_contributions([one_year(regular=[regular_row()])])
check("one regular row gives one contribution", len(result), 1)
check("regular row in shared format", result[0], {
    "city": "San Diego", "committee_id": "1460125",
    "committee_name": "Pat Lee for Council 2026", "committee_type": "candidate",
    "source_form": "460-A", "filing_id": "300072408",
    "contributor_name": "Amit Agarwal", "contributor_type": "person",
    "contributor_city": "San Diego", "contributor_state": "CA", "contributor_zip": "92129",
    "contributor_employer": "SmallBoard.com", "contributor_occupation": "CEO",
    "date": "2026-10-12", "amount": 500.0,
    "filing_url": "https://efile.sandiego.gov/public/search/campaign?state_id=1460125",
})

# ===== San Diego: amendments replace the original =====

original = regular_row(e_filing_id="100", orig_e_filing_id="100", Amount="500.00")
amended = regular_row(e_filing_id="105", orig_e_filing_id="100", Amount="450.00")
result = san_diego.build_contributions([one_year(regular=[original]), one_year(regular=[amended])])
check("only the amended version is kept", [c["amount"] for c in result], [450.0])

# ===== San Diego: a transaction on two overlapping filings counts once =====

first_filing = regular_row(e_filing_id="200", orig_e_filing_id="200", Tran_ID="abc", Amount="200.00")
second_filing = regular_row(e_filing_id="210", orig_e_filing_id="210", Tran_ID="abc", Amount="200.00")
other_gift = regular_row(e_filing_id="210", orig_e_filing_id="210", Tran_ID="xyz", Amount="75.00")
result = san_diego.build_contributions([one_year(regular=[first_filing, second_filing, other_gift])])
check("a refiled transaction counts once", sorted(c["amount"] for c in result), [75.0, 200.0])
check("the newest filing's copy is kept",
      [c["filing_id"] for c in result if c["amount"] == 200.0], ["210"])

# ===== San Diego: 497 late contributions are not counted twice =====

# Dated after the latest 460 (ends Oct 17): kept, with the type taken from the 460
result = san_diego.build_contributions([one_year(regular=[regular_row()], late=[late_row()])])
check("a 497 after the last 460 is kept", len(result), 2)
late_result = [c for c in result if c["source_form"] == "497"][0]
check("the 497 committee type comes from its 460", late_result["committee_type"], "candidate")
check("a 497 group contributor is named", late_result["contributor_name"], "Builders PAC")
check("N/A employer becomes blank", late_result["contributor_employer"], "")

# Dated on or before the latest 460's end: already on that 460, so dropped
result = san_diego.build_contributions(
    [one_year(regular=[regular_row()], late=[late_row(Ctrib_Date="20261015")])])
check("a 497 already covered by a 460 is dropped", len(result), 1)

# A 460 with no Schedule A rows still covers the 497 (found on the summary sheet)
summary = {"Filer_ID": "1460125", "e_filing_id": "9", "orig_e_filing_id": "9",
           "Thru_Date": "20261031", "Cmtte_Type": "C"}
result = san_diego.build_contributions([one_year(late=[late_row()], summary=[summary])])
check("the summary sheet's end date also covers a 497", len(result), 0)

# 497 Part 2 rows are money the committee gave away, not received
result = san_diego.build_contributions([one_year(late=[late_row(Form_Type="F497P2")])])
check("497 contributions made are ignored", len(result), 0)

# ===== Website summary =====

def shared_row(**changes):
    """A row already in the shared format, as read back from a city CSV."""
    row = {"city": "Encinitas", "committee_id": "1", "committee_name": "Pat Lee for Council",
           "committee_type": "candidate", "filing_url": "https://example.gov/1",
           "contributor_name": "Amit Agarwal", "contributor_city": "Encinitas",
           "contributor_state": "CA", "contributor_employer": "SmallBoard.com",
           "date": "2026-10-12", "amount": "100"}
    row.update(changes)
    return row


check("same city counts as this city", build_site_data.money_origin(shared_row()), "this_city")
check("city names match regardless of case",
      build_site_data.money_origin(shared_row(contributor_city="ENCINITAS")), "this_city")
check("another CA city is elsewhere in CA",
      build_site_data.money_origin(shared_row(contributor_city="Carlsbad")), "elsewhere_in_ca")
check("another state is out of state",
      build_site_data.money_origin(shared_row(contributor_city="Reno", contributor_state="NV")), "out_of_state")
check("no city or state is unknown",
      build_site_data.money_origin(shared_row(contributor_city="", contributor_state="")), "unknown")

summaries = build_site_data.summarize_committees([
    shared_row(amount="100", date="2026-10-12"),
    shared_row(amount="250", date="2026-03-01", contributor_city="Reno", contributor_state="NV"),
    shared_row(amount="50", date="", contributor_name="Jo Park", contributor_employer=""),
])
committee = summaries[0]
check("one committee summary", len(summaries), 1)
check("total adds every contribution", committee["total"], 400.0)
check("count includes every contribution", committee["contribution_count"], 3)
check("first and last dates ignore blanks", (committee["first_date"], committee["last_date"]),
      ("2026-03-01", "2026-10-12"))
check("origins add up by place", committee["origins"],
      {"this_city": 150.0, "elsewhere_in_ca": 0.0, "out_of_state": 250.0, "unknown": 0.0})
check("top donors are combined and sorted", committee["top_donors"],
      [{"name": "Amit Agarwal", "amount": 350.0}, {"name": "Jo Park", "amount": 50.0}])
check("blank employers are left out of top employers", committee["top_employers"],
      [{"name": "SmallBoard.com", "amount": 350.0}])

# ===== Report =====

if failures:
    print(f"{len(failures)} test(s) failed:\n")
    print("\n\n".join(failures))
    sys.exit(1)
print("All tests passed.")
