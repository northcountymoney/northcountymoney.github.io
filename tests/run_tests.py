"""Tests for the fetchers. Run with:  python3 tests/run_tests.py

No installs needed: the tests feed small hand-made rows straight into the
conversion code, without downloading or opening any Excel file.
"""

import datetime
import sys
from pathlib import Path

# Let the tests import the fetchers from the fetch/ folder
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "fetch"))

import contribution_format  # noqa: E402
import san_diego  # noqa: E402
import build_site_data  # noqa: E402
import check_new_filings  # noqa: E402
import check_filing_totals  # noqa: E402
import solana_beach  # noqa: E402
import outside_spending  # noqa: E402
import netfile  # noqa: E402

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

# ===== Individual donors are summed, never named =====

def person_row(**changes):
    """A shared-format row for one person's gift."""
    row = {"city": "Encinitas", "committee_id": "1", "committee_name": "Pat Lee for Council",
           "committee_type": "candidate", "source_form": "460-A", "filing_id": "f1",
           "contributor_name": "Jo Park", "contributor_type": "person",
           "contributor_city": "Encinitas", "contributor_state": "CA", "contributor_zip": "92024",
           "contributor_employer": "Self", "contributor_occupation": "Dentist",
           "date": "2026-10-01", "amount": 100.0, "filing_url": "https://example.gov/f1"}
    row.update(changes)
    return row


lumped = contribution_format.lump_individual_contributions([
    person_row(amount=100.0, date="2026-10-01"),
    person_row(contributor_name="Ann Lee", amount=50.5, date="2026-10-09"),
    person_row(contributor_zip="92075", contributor_city="Solana Beach", amount=25.0),
    person_row(filing_id="f2", amount=10.0),
    person_row(contributor_name="Builders PAC", contributor_type="committee", amount=500.0),
])
people = [row for row in lumped if row["contributor_type"] == "person"]
check("people are summed per filing and place", sorted(row["amount"] for row in people), [10.0, 25.0, 150.5])
check("no person is named", {row["contributor_name"] for row in people}, {"Individual contributions"})
check("employer and occupation are dropped",
      {(row["contributor_employer"], row["contributor_occupation"]) for row in people}, {("", "")})
check("a sum is dated with its latest gift",
      [row["date"] for row in people if row["amount"] == 150.5], ["2026-10-09"])
check("groups stay named", [row["contributor_name"] for row in lumped if row["contributor_type"] != "person"],
      ["Builders PAC"])
check("the total is unchanged", round(sum(row["amount"] for row in lumped), 2), 685.5)

# ===== San Diego: a regular contribution is converted fully =====

result = san_diego.build_contributions([one_year(regular=[regular_row()])])
check("one regular row gives one contribution", len(result), 1)
check("regular row in shared format, with the person summed and unnamed", result[0], {
    "city": "San Diego", "committee_id": "1460125",
    "committee_name": "Pat Lee for Council 2026", "committee_type": "candidate",
    "source_form": "460-A", "filing_id": "300072408",
    "contributor_name": "Individual contributions", "contributor_type": "person",
    "contributor_city": "San Diego", "contributor_state": "CA", "contributor_zip": "92129",
    "contributor_employer": "", "contributor_occupation": "",
    "date": "2026-10-12", "amount": 500.0,
    "filing_url": "https://efile.sandiego.gov/public/search/campaign?state_id=1460125",
})

# ===== San Diego: amendments replace the original =====

original = regular_row(e_filing_id="100", orig_e_filing_id="100", Amount="500.00")
amended = regular_row(e_filing_id="105", orig_e_filing_id="100", Amount="450.00")
result = san_diego.build_contributions([one_year(regular=[original]), one_year(regular=[amended])])
check("only the amended version is kept", [c["amount"] for c in result], [450.0])

# ===== San Diego: a transaction on two overlapping filings counts once =====

first_filing = regular_row(e_filing_id="200", orig_e_filing_id="200", Tran_ID="abc", Amount="200.00", Entity_Cd="OTH")
second_filing = regular_row(e_filing_id="210", orig_e_filing_id="210", Tran_ID="abc", Amount="200.00", Entity_Cd="OTH")
other_gift = regular_row(e_filing_id="210", orig_e_filing_id="210", Tran_ID="xyz", Amount="75.00", Entity_Cd="OTH")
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
           "contributor_name": "Builders Inc", "contributor_type": "other", "contributor_city": "Encinitas",
           "contributor_state": "CA", "contributor_employer": "", "contributor_occupation": "",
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
    shared_row(amount="50", date="", contributor_name="Individual contributions", contributor_type="person"),
])
committee = summaries[0]
check("one committee summary", len(summaries), 1)
check("total adds every contribution", committee["total"], 400.0)
check("first and last dates ignore blanks", (committee["first_date"], committee["last_date"]),
      ("2026-03-01", "2026-10-12"))
check("origins add up by place", committee["origins"],
      {"this_city": 150.0, "elsewhere_in_ca": 0.0, "out_of_state": 250.0, "unknown": 0.0})
check("top donors are combined and sorted", committee["top_donors"],
      [{"name": "Builders Inc", "amount": 350.0}, {"name": "Individual contributions", "amount": 50.0}])
check("a person row is never shown by name, even if a name slipped in",
      build_site_data.donor_name(shared_row(contributor_name="Jo Park", contributor_type="person")),
      "Individual contributions")

# ===== Website summary: measures linked to committees =====

measure_rows = [{"measure_key": "sd-2022-D", "city": "San Diego", "election_date": "2022-11-08", "letter": "D",
                 "official_title": "Project labor agreements", "summary": "Allows project labor agreements.",
                 "result": "Passed, 57.8% yes", "source_url": "https://www.sandiego.gov/x.pdf"}]
link_rows = [{"city": "San Diego", "committee_id": "9", "measure_key": "sd-2022-D", "position": "opposes"},
             {"city": "San Diego", "committee_id": "9", "measure_key": "no-such-measure", "position": "supports"}]
linked = build_site_data.measures_by_committee(measure_rows, link_rows)
check("a committee gets its measure's letter, position and source",
      [(m["letter"], m["position"], m["source_url"]) for m in linked[("San Diego", "9")]],
      [("D", "opposes", "https://www.sandiego.gov/x.pdf")])
committees = build_site_data.attach_measures(
    [{"city": "San Diego", "committee_id": "9"}, {"city": "San Diego", "committee_id": "10"}], linked)
check("committees without a measure get an empty list", committees[1]["measures"], [])

# The real measure files must fit together
real_measures = build_site_data.read_csv(build_site_data.MEASURES_FILE)
real_links = build_site_data.read_csv(build_site_data.COMMITTEE_MEASURES_FILE)
known_keys = {row["measure_key"] for row in real_measures}
check("every committee link names a known measure",
      [link["measure_key"] for link in real_links if link["measure_key"] not in known_keys], [])
check("every position is supports or opposes",
      [link["position"] for link in real_links if link["position"] not in ("supports", "opposes")], [])
check("every measure links an official https source",
      [row["measure_key"] for row in real_measures if not row["source_url"].startswith("https://")], [])

# ===== New-filing checker: Del Mar page =====

DEL_MAR_SAMPLE = (
    '<h2 class="subhead1">Terry Gaasterland&nbsp;</h2><ul>'
    '<li><a href="https://www.delmar.ca.us/DocumentCenter/View/8213/T-Gaasterland-Form-501-redacted">Form 501&nbsp;</a></li>'
    '<li><a href="/DocumentCenter/View/8283/T-Gaasterland-Form-460-Redacted">Form 460 September Filing</a></li></ul>'
    '<h2 class="subhead1">Steve Quirk</h2><ul>'
    '<li><a href="/DocumentCenter/View/9001/S-Quirk-Form-497">Form 497 <b>Late</b> Report</a></li></ul>'
    '<a href="/858/Other-Page">Form 460 guide</a>'
)
found = check_new_filings.del_mar_filings_from_html(DEL_MAR_SAMPLE)
check("Del Mar: only 460/496/497 document links are kept", found, [
    {"city": "Del Mar", "committee": "Terry Gaasterland", "filing_name": "Form 460 September Filing",
     "url": "https://www.delmar.ca.us/DocumentCenter/View/8283/T-Gaasterland-Form-460-Redacted"},
    {"city": "Del Mar", "committee": "Steve Quirk", "filing_name": "Form 497 Late Report",
     "url": "https://www.delmar.ca.us/DocumentCenter/View/9001/S-Quirk-Form-497"},
])

# ===== New-filing checker: Encinitas folder listing =====

entries = [
    {"name": "Form 410 - Initial - Ehlers", "entryId": 1, "type": -2},
    {"name": "Form 460 09-20-2026 to 10-17-2026 Ehlers", "entryId": 2, "type": -2},
    {"name": "Old 460s", "entryId": 3, "type": 0},
]
check("Encinitas: only contribution-form documents are kept",
      check_new_filings.encinitas_filings_from_listing("Ehlers, Bruce - Mayor", entries),
      [{"city": "Encinitas", "committee": "Ehlers, Bruce - Mayor",
        "filing_name": "Form 460 09-20-2026 to 10-17-2026 Ehlers",
        "url": "https://portal.laserfiche.com/Portal/DocView.aspx?id=2&repo=r-d8c5c08d"}])

# ===== New-filing checker: remembering and listing =====

seen = [{"city": "Del Mar", "committee": "A", "filing_name": "Form 460", "url": "u1", "entered": "yes"}]
found = [{"city": "Del Mar", "committee": "A", "filing_name": "Form 460", "url": "u1"},
         {"city": "Del Mar", "committee": "B", "filing_name": "Form 497", "url": "u2"}]
merged = check_new_filings.merge_new_filings(seen, found)
check("known filings keep their entered mark", merged[0]["entered"], "yes")
check("new filings start as not entered", [f["url"] for f in merged if f["entered"] == "no"], ["u2"])
checklist = check_new_filings.checklist_of_filings_to_enter(merged)
check("checklist lists only filings not entered", ("u2" in checklist, "u1" in checklist), (True, False))
check("nothing to enter gives an empty checklist",
      check_new_filings.checklist_of_filings_to_enter(seen), "")

# ===== Contribution file checker =====

import check_contribution_files  # noqa: E402

good_row = shared_row(committee_name="A", contributor_zip="92014", filing_url="https://example.gov/1")
check("a good row has no problems", check_contribution_files.problems_in_row(good_row), [])
bad_row = dict(good_row, date="10/12/2026", amount="$250", contributor_zip="92014-1234",
               contributor_city="12 Camino Del Mar", filing_url="")
check("a bad row lists each problem", len(check_contribution_files.problems_in_row(bad_row)), 5)
named_person = dict(good_row, contributor_type="person", contributor_name="Jo Park")
check("a named person is rejected", len(check_contribution_files.problems_in_row(named_person)), 1)
person_with_job = dict(good_row, contributor_type="person", contributor_name="Individual contributions",
                       contributor_occupation="Dentist")
check("a summed person row with an occupation is rejected",
      len(check_contribution_files.problems_in_row(person_with_job)), 1)
summed_people = dict(good_row, contributor_type="person", contributor_name="Individual contributions")
check("a summed person row passes", check_contribution_files.problems_in_row(summed_people), [])

# Every real data file must pass too
for real_file in sorted(check_contribution_files.CONTRIBUTIONS_FOLDER.glob("*.csv")):
    check(f"{real_file.name} passes the checks", check_contribution_files.problems_in_file(real_file), [])

# ===== Filing totals: typed rows must add up to the printed total =====

typed_rows = [
    {"filing_url": "u1", "amount": "100.10"},
    {"filing_url": "u1", "amount": "200.20"},
    {"filing_url": "u2", "amount": "50"},
]
check("rows that add up give no problems",
      check_filing_totals.total_mismatches(typed_rows, [{"filing_url": "u1", "printed_total": "300.30"}]), [])
check("a wrong total is flagged",
      len(check_filing_totals.total_mismatches(typed_rows, [{"filing_url": "u2", "printed_total": "60"}])), 1)
check("a filing with no typed rows is flagged",
      len(check_filing_totals.total_mismatches(typed_rows, [{"filing_url": "u3", "printed_total": "10"}])), 1)

# Every real filing with a printed total must add up
real_rows = []
for real_file in sorted(check_contribution_files.CONTRIBUTIONS_FOLDER.glob("*.csv")):
    real_rows += check_filing_totals.read_csv(real_file)
check("every real filing adds up to its printed total",
      check_filing_totals.total_mismatches(real_rows, check_filing_totals.read_csv(check_filing_totals.TOTALS_FILE)), [])

# ===== Solana Beach: hand-saved Excel exports =====

def sb_row(**changes):
    """A row shaped like the eRetrieval Advanced Search export."""
    row = {"Filer Name": "Pat Lee for Solana Beach City Council 2026",
           "Form Type": "460  Recipient Committee Campaign Statement, Form 460", "Amendment #": "0",
           "Filing Date": 46288.5, "Filing Period Covered": "7/1/2026 - 9/19/2026",
           "Entity Name": "Seaside Bakery Inc", "Transaction Type": "Monetary Contributions Received",
           "Transaction Date": "07/01/2026", "Amount": 250.0}
    row.update(changes)
    return row


check("US dates become ISO", solana_beach.us_date_to_iso("08/16/2022"), "2022-08-16")
check("a date range is not a date", solana_beach.us_date_to_iso("06/18/2024 - 12/31/2024"), "")
check("a period's end date", solana_beach.period_end("7/1/2024 - 9/21/2024"), "2024-09-21")
check("Excel day numbers become dates", solana_beach.excel_date_to_iso(46288.5), "2026-09-23")
check("a blank filing date stays blank", solana_beach.excel_date_to_iso(""), "")
check("a plain name is a person", solana_beach.contributor_type_from_name("G. Darrel Macey"), "person")
check("a family trust is treated as people", solana_beach.contributor_type_from_name("Barrett Family Trust"), "person")
for group_name in ["Belly Up Tavern, Inc.", "Fenway Asset Management LLC", "City of Solana Beach",
                   "Tasha Boerner Horvath for Assembly 2022", "Mission Capital Properties"]:
    check(f"{group_name!r} is a group", solana_beach.contributor_type_from_name(group_name), "other")
check("committee IDs come from the name",
      solana_beach.committee_id_from_name("Yes on Measure S"), "sb-yes-on-measure-s")
check("measure committees are recognized", solana_beach.committee_type_from_name("Yes on Measure S"), "measure")
check("other committees are candidates",
      solana_beach.committee_type_from_name("Lesa Heebner for Mayor 2024"), "candidate")

result = solana_beach.build_contributions([sb_row(**{"Entity Name": "Amanda Wallace"})])
check("a Solana Beach contribution in shared format", result[0], {
    "city": "Solana Beach", "committee_id": "sb-pat-lee-for-solana-beach-city-council-2026",
    "committee_name": "Pat Lee for Solana Beach City Council 2026", "committee_type": "candidate",
    "source_form": "460-A", "filing_id": "2026-09-23", "contributor_name": "Individual contributions",
    "contributor_type": "person",
    "contributor_city": "", "contributor_state": "", "contributor_zip": "",
    "contributor_employer": "", "contributor_occupation": "", "date": "2026-07-01", "amount": 250.0,
    "filing_url": solana_beach.SOURCE_PAGE,
})

result = solana_beach.build_contributions([
    sb_row(),
    sb_row(**{"Transaction Type": "Payments Made", "Entity Name": "Print Shop"}),
    sb_row(**{"Transaction Type": "Loans Received", "Entity Name": "Pat Lee"}),
])
check("payments and loans are not contributions", len(result), 1)

result = solana_beach.build_contributions([
    sb_row(Amount=250.0),
    sb_row(**{"Form Type": "460-A  Recipient Committee Campaign Statement - Amendment", "Amendment #": "1",
              "Filing Date": 46300.0, "Amount": 200.0}),
])
check("the newest amendment of a report replaces the original", [c["amount"] for c in result], [200.0])

late = {"Form Type": "497  24-hour Contribution Report", "Filing Period Covered": "",
        "Transaction Type": "Contribution Received", "Filing Date": 46280.0}
result = solana_beach.build_contributions([sb_row(), sb_row(**late, **{"Transaction Date": "09/08/2026"})])
check("a 497 already covered by a 460 is dropped", [c["source_form"] for c in result], ["460-A"])
result = solana_beach.build_contributions([sb_row(), sb_row(**late, **{"Transaction Date": "10/01/2026"})])
check("a 497 after the last 460 is kept", sorted(c["source_form"] for c in result), ["460-A", "497"])

older_file = [sb_row(Amount=100.0)]
newer_file = [sb_row(Amount=100.0), sb_row(**{"Filing Date": 46400.0, "Amount": 75.0})]
combined = solana_beach.combine_exports([newer_file, older_file])
check("a filing in two exports is taken once", sorted(r["Amount"] for r in combined), [75.0, 100.0])

# ===== Outside spending (Forms 496 and 497) =====

def spend_row(**changes):
    row = {"city": "Encinitas", "spender_name": "Some PAC", "source_form": "496", "filing_id": "1",
           "date": "2026-10-17", "amount": "100.00", "action": "supports", "target": "Jo Candidate",
           "office": "Mayor", "description": "Mailer", "printed_cumulative": "",
           "filing_url": "https://example.org/filing-1"}
    row.update(changes)
    return row

check("a good spending row has no problems", outside_spending.problems_in_row(spend_row()), [])
check("an unknown action is flagged", len(outside_spending.problems_in_row(spend_row(action="loves"))), 1)
check("a bad date is flagged", len(outside_spending.problems_in_row(spend_row(date="10/17/2026"))), 1)
check("an amount with a dollar sign is flagged", len(outside_spending.problems_in_row(spend_row(amount="$100"))), 1)

matching = [spend_row(amount="60.10", printed_cumulative="100.00"), spend_row(amount="39.90", printed_cumulative="100.00")]
check("rows that match the printed cumulative total pass", outside_spending.cumulative_mismatches(matching), [])
check("rows that miss the printed cumulative total are flagged",
      len(outside_spending.cumulative_mismatches([spend_row(amount="60.10", printed_cumulative="100.00")])), 1)
check("a filing with no printed cumulative total is skipped",
      outside_spending.cumulative_mismatches([spend_row(amount="5.00")]), [])

summary = outside_spending.summarize_for_site([
    spend_row(amount="100.00", date="2026-10-17"),
    spend_row(amount="50.00", date="2026-10-21"),
    spend_row(spender_name="Other PAC", action="opposes", amount="500.00"),
])
check("payments by one spender on one target are added together",
      [(e["spender"], e["amount"]) for e in summary[0]["entries"]], [("Other PAC", 500.0), ("Some PAC", 150.0)])
check("a target's total adds every spender", summary[0]["total"], 650.0)
check("the real spending file passes its own checks", outside_spending.all_problems(outside_spending.read_rows()), [])

# ===== NetFile cities (Oceanside, Carlsbad, Escondido, Poway) =====

def nf_row(**changes):
    """A Form 460 Schedule A row shaped like NetFile's export; Excel gives real dates."""
    row = {
        "Filer_ID": "1470001", "Filer_NamL": "Sam Ortiz for Council 2026", "Committee_Type": "C",
        "Report_Num": "000", "Rpt_Date": datetime.datetime(2026, 10, 23),
        "From_Date": datetime.datetime(2026, 9, 21), "Thru_Date": datetime.datetime(2026, 10, 17),
        "Form_Type": "A", "Tran_ID": "INC1", "Entity_Cd": "IND",
        "Tran_NamL": "Agarwal", "Tran_NamF": "Amit", "Tran_City": "Carlsbad", "Tran_State": "CA",
        "Tran_Zip4": "92008-1234", "Tran_Emp": "SmallBoard.com", "Tran_Occ": "CEO",
        "Tran_Date": datetime.datetime(2026, 10, 1), "Tran_Amt1": 250.0,
    }
    row.update(changes)
    return row


def nf_late_row(**changes):
    """A Form 497 part 1 row (money received) shaped like NetFile's export."""
    row = {
        "Filer_ID": "1470001", "Filer_NamL": "Sam Ortiz for Council 2026", "Report_Num": "000",
        "Rpt_Date": datetime.datetime(2026, 10, 26), "Form_Type": "F497P1", "Tran_ID": "L1",
        "Entity_Cd": "COM", "Enty_NamL": "Builders PAC", "Enty_City": "Vista", "Enty_ST": "CA",
        "Enty_Zip4": "92083", "Ctrib_Date": datetime.datetime(2026, 10, 25), "Amount": 2000.0,
    }
    row.update(changes)
    return row


def nf_year(regular=(), late=(), summary=()):
    return {"regular": list(regular), "late": list(late), "summary": list(summary)}


def nf_build(*years):
    return netfile.build_contributions(list(years), "Carlsbad", "CAR")


check("NetFile: Excel dates become YYYY-MM-DD", netfile.iso_date(datetime.datetime(2026, 10, 1, 0, 0)), "2026-10-01")
check("NetFile: US-style dates are read", netfile.iso_date("10/01/2026"), "2026-10-01")
check("NetFile: state-style dates are read", netfile.iso_date("20261001"), "2026-10-01")
check("NetFile: nonsense dates become blank", netfile.iso_date("soon"), "")

result = nf_build(nf_year(regular=[nf_row()]))
check("NetFile: a person is summed, never named",
      [(c["contributor_name"], c["contributor_employer"], c["amount"]) for c in result],
      [("Individual contributions", "", 250.0)])
check("NetFile: shared fields are filled",
      {k: result[0][k] for k in ("city", "committee_type", "contributor_zip", "date", "filing_id", "filing_url")},
      {"city": "Carlsbad", "committee_type": "candidate", "contributor_zip": "92008", "date": "2026-10-01",
       "filing_id": "1470001-2026-10-17-000", "filing_url": "https://public.netfile.com/pub2/?AID=CAR"})

result = nf_build(nf_year(regular=[nf_row(Entity_Cd="OTH", Tran_NamL="Coast Builders Inc", Tran_NamF="",
                                          Tran_City="12 Main Street")]))
check("NetFile: groups stay named and a street in the city box is dropped",
      [(c["contributor_name"], c["contributor_city"]) for c in result], [("Coast Builders Inc", "")])

original = nf_row(Entity_Cd="OTH", Tran_NamL="Old Co", Tran_NamF="", Tran_ID="X1")
amended = nf_row(Entity_Cd="OTH", Tran_NamL="New Co", Tran_NamF="", Tran_ID="X2", Report_Num="001")
check("NetFile: only the newest amendment of a report counts",
      [c["contributor_name"] for c in nf_build(nf_year(regular=[original, amended]))], ["New Co"])

first_copy = nf_row(Entity_Cd="OTH", Tran_NamL="Same Co")
second_copy = nf_row(Entity_Cd="OTH", Tran_NamL="Same Co", Thru_Date=datetime.datetime(2026, 12, 31),
                     From_Date=datetime.datetime(2026, 10, 18))
check("NetFile: a transaction on two overlapping reports counts once",
      len(nf_build(nf_year(regular=[first_copy]), nf_year(regular=[second_copy]))), 1)

covered = nf_late_row(Ctrib_Date=datetime.datetime(2026, 10, 10))
check("NetFile: a 497 already on a 460 is dropped",
      [c["source_form"] for c in nf_build(nf_year(regular=[nf_row()], late=[covered]))], ["460-A"])
check("NetFile: a 497 after the last 460 is kept, with the committee's type",
      [(c["source_form"], c["committee_type"]) for c in nf_build(nf_year(regular=[nf_row()], late=[nf_late_row()]))
       if c["source_form"] == "497"], [("497", "candidate")])
check("NetFile: money a committee gave (497 part 2) is not a contribution",
      nf_build(nf_year(late=[nf_late_row(Form_Type="F497P2")])), [])

late_original = nf_late_row()
late_other = nf_late_row(Tran_ID="L2", Enty_NamL="Other PAC", Amount=500.0)
late_amended = nf_late_row(Report_Num="001", Rpt_Date=datetime.datetime(2026, 10, 28), Amount=2100.0)
check("NetFile: an amended 497 replaces its original without dropping other 497s",
      sorted((c["contributor_name"], c["amount"]) for c in nf_build(nf_year(late=[late_original, late_other, late_amended]))),
      [("Builders PAC", 2100.0), ("Other PAC", 500.0)])

check("NetFile: an ID Excel read as a decimal stays whole",
      nf_build(nf_year(regular=[nf_row(Filer_ID=1470001.0)]))[0]["committee_id"], "1470001")
check("NetFile: a sheet without amounts is caught", netfile.missing_values(["Filer_ID", "Filer_NamL", "Tran_NamL", "Tran_Date"]),
      ["amount"])
check("NetFile: the expected sheet names are found",
      [netfile.find_sheet(["Summary", "A-Contributions", "F497P2-Contributions", "F497P1-Contributions"], hints)
       for hints in (netfile.REGULAR_SHEET_HINTS, netfile.LATE_SHEET_HINTS, netfile.SUMMARY_SHEET_HINTS)],
      ["A-Contributions", "F497P1-Contributions", "Summary"])

# ===== Report =====

if failures:
    print(f"{len(failures)} test(s) failed:\n")
    print("\n\n".join(failures))
    sys.exit(1)
print("All tests passed.")
