# Contribution format

Every city's data is converted into this one shape, one row per contribution.
Each city gets its own file, `data/contributions/<city>.csv`, next to a small
`<city>.about.json` that says where the rows came from and when.

| Column | Meaning | Example |
| --- | --- | --- |
| `city` | City whose filing officer received the report | `San Diego` |
| `committee_id` | State (FPPC) committee ID | `1460125` |
| `committee_name` | Committee name as filed | `Pat Lee for Council 2026` |
| `committee_type` | `candidate`, `measure`, `general`, `primarily-formed`, or blank | `candidate` |
| `source_form` | `460-A` (regular report, Schedule A), `460-C` (gifts of goods or services, Schedule C) or `497` (late, 24-hour report) | `460-A` |
| `filing_id` | The filing's ID in the city's system (Solana Beach: its filing date) | `300072408` |
| `contributor_name` | The group's name as filed; people are always `Individual contributions` | `Builders PAC` |
| `contributor_type` | `person`, `committee`, `party`, `small-contributor-committee`, `other` | `person` |
| `contributor_city` | City as filed | `San Diego` |
| `contributor_state` | Two-letter state | `CA` |
| `contributor_zip` | First 5 digits only | `92129` |
| `contributor_employer` | As filed for groups; always blank for people | |
| `contributor_occupation` | As filed for groups; always blank for people | |
| `date` | Date received, `YYYY-MM-DD` | `2026-10-12` |
| `amount` | Dollars | `500.0` |
| `filing_url` | A page where a reader can check the original filing | `https://efile.sandiego.gov/...` |

Solana Beach's export has no committee IDs, donor types, or donor city,
state, ZIP, employer or occupation. Its `committee_id` is made from the
committee name (`sb-...`), a donor without a group word in its name (Inc,
LLC, PAC, Committee, "for", Union...) is treated as a person, and the other
donor columns stay blank.

## Rules

- **Individual donors are never named.** Every gift from a person is added
  into one `Individual contributions` row per filing and place (city, state,
  ZIP), dated with its latest gift, with employer and occupation left blank.
  Groups stay named, one row per gift. The filings themselves remain public at
  each city; this project just doesn't republish people's names. Hand-entered
  filings follow the same shape: type groups row by row, and one summed
  `Individual contributions` row (type `person`) for each filing's people.

- **No street addresses, ever.** California requires cities to redact street
  names and building numbers before posting filings online (Gov. Code 84616),
  and this project follows the same rule.
- **No double counting.** A 497 late contribution is repeated on the next
  Form 460, so a 497 row is kept only when it is dated after the committee's
  latest Form 460 report.
- **Amendments replace originals.** Only the newest version of an amended
  filing is kept.
- **Group names are shown as filed.** Different spellings of one group are
  not merged automatically.

## Printed totals (`data/filing-totals.csv`)

For each hand-entered filing, add one line with the total of itemized
(Schedule A) contributions that the filing itself prints:
`filing_url,printed_total,note`. `python3 fetch/check_filing_totals.py`
(and the tests) add up the typed rows for that `filing_url` and flag any
difference. Use `note` to explain a known gap, such as an unreadable row.
