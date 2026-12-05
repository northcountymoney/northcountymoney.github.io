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
| `filing_id` | The filing's ID in the city's system | `300072408` |
| `contributor_name` | "First Last" for people, the full name for groups | `Amit Agarwal` |
| `contributor_type` | `person`, `committee`, `party`, `small-contributor-committee`, `other` | `person` |
| `contributor_city` | City as filed | `San Diego` |
| `contributor_state` | Two-letter state | `CA` |
| `contributor_zip` | First 5 digits only | `92129` |
| `contributor_employer` | As filed; `N/A` becomes blank | `SmallBoard.com` |
| `contributor_occupation` | As filed | `CEO` |
| `date` | Date received, `YYYY-MM-DD` | `2026-10-12` |
| `amount` | Dollars | `500.0` |
| `filing_url` | A page where a reader can check the original filing | `https://efile.sandiego.gov/...` |

Solana Beach's export has no committee IDs and no donor city, state, ZIP,
employer or occupation. Its `committee_id` is made from the committee name
(`sb-...`), and those donor columns stay blank.

## Rules

- **No street addresses, ever.** California requires cities to redact street
  names and building numbers before posting filings online (Gov. Code 84616),
  and this project follows the same rule.
- **No double counting.** A 497 late contribution is repeated on the next
  Form 460, so a 497 row is kept only when it is dated after the committee's
  latest Form 460 report.
- **Amendments replace originals.** Only the newest version of an amended
  filing is kept.
- **Names are shown as filed.** Different spellings of one donor are not
  merged automatically.

## Printed totals (`data/filing-totals.csv`)

For each hand-entered filing, add one line with the total of itemized
(Schedule A) contributions that the filing itself prints:
`filing_url,printed_total,note`. `python3 fetch/check_filing_totals.py`
(and the tests) add up the typed rows for that `filing_url` and flag any
difference. Use `note` to explain a known gap, such as an unreadable row.
