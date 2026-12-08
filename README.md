# data-quality-checker

[![Tests](https://github.com/xx6708603-sys/data-quality-checker/actions/workflows/tests.yml/badge.svg)](https://github.com/xx6708603-sys/data-quality-checker/actions/workflows/tests.yml) ![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

A zero-dependency Python 3.11+ library that checks tabular data quality
across four dimensions — completeness, uniqueness, consistency, and
validity — and returns a weighted 0–100 quality score, a located issue
list (row, field, rule, actual value), and executable fix suggestions.

## Use cases

- Pre-load validation for CSV feeds before they enter a warehouse or CRM.
- Auditing a client's exported spreadsheet before a data-cleaning job:
  the report shows exactly which rows are broken and why.
- Regression checks in a data pipeline: fail the load when the score
  drops below a threshold.
- Batch intake: scan a folder of vendor CSVs and rank them by score.

## Installation

No third-party dependencies. From a checkout:

```bash
pip install .
```

Or run without installing by adding `src` to `PYTHONPATH`:

```bash
PYTHONPATH=src python3 examples/demo.py
```

## Quick start

```python
from data_quality_checker import (
    EnumRule, FormatRule, NotNullRule, QualityChecker,
    RangeRule, RegexRule, UniqueRule, numeric_le, strip_lower,
    suggest_fixes,
)

checker = QualityChecker([
    NotNullRule("email"),                                   # completeness
    UniqueRule("id"),                                       # uniqueness
    RangeRule("age", 0, 120),                               # validity
    EnumRule("status", ["active", "pending", "closed"]),    # validity
    RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),       # validity
    FormatRule("city", strip_lower),                        # consistency
    numeric_le("start", "end"),                             # consistency
])

report = checker.check(rows, source="customers")
print(report.to_text())
print(report.score, report.grade)

for suggestion in suggest_fixes(report):
    print(suggestion.strategy, suggestion.action)

batch = checker.check_directory("incoming/")   # all *.csv files
print(batch.to_text())
```

Scoring: each dimension scores `100 * (1 - issues / checks)`. The
overall score is the weighted average with default weights
completeness 0.30, uniqueness 0.25, consistency 0.20, validity 0.25
(configurable via `QualityChecker(rules, weights=...)`). Dimensions
with no checks are excluded and weights renormalized. Grades:
A ≥ 95, B ≥ 85, C ≥ 70, D ≥ 50, F below 50.

Fix helpers apply the common strategies deterministically:
`dedupe` (keep first), `fill_missing` (mode or explicit value),
`normalize_field` (trim/lowercase or ISO dates), and `clamp_range`.

## Real example output

The output below is the verbatim result of running
`PYTHONPATH=src python3 examples/demo.py`:

```text
=== Single dataset check ===
Source: customers
Rows: 5
Quality score: 79.64 (grade C)
Dimension scores:
  completeness: 80.00 (1 issues / 5 checks)
  consistency: 80.00 (2 issues / 10 checks)
  uniqueness: 80.00 (1 issues / 5 checks)
  validity: 78.57 (3 issues / 14 checks)
Issues: 7
  row 2 | city | format:city | consistency | actual=' HangZhou ' | city=' HangZhou ' should be 'hangzhou' (trimmed lowercase city)
  row 2 | email | not_null:email | completeness | actual='' | email is missing
  row 3 | age | range:age | validity | actual='150' | age=150.0 is above maximum 120
  row 3 | id | unique:id | uniqueness | actual='2' | duplicate key ('2',), first seen at row 2
  row 3 | start+end | le:start<=end | consistency | actual=('9', '5') | start must be <= end
  row 4 | email | regex:email | validity | actual='not-an-email' | email='not-an-email' does not match [^@\s]+@[^@\s]+\.[^@\s]+
  row 4 | status | enum:status | validity | actual='unknown' | status='unknown' not in ['active', 'closed', 'pending']

=== Fix suggestions ===
[map_to_allowed] enum:status on status (1 issues): Map near-miss status values to the allowed set via a lookup table; send unmapped values back to the source system.
[normalize_format] format:city on city (1 issues): Rewrite city to its canonical form (trim, case-fold, ISO dates) before loading downstream.
[fix_at_source] le:start<=end on start+end (1 issues): Correct the conflicting fields in start+end at the source; cross-field conflicts usually indicate an upstream join or entry error.
[fill_missing] not_null:email on email (1 issues): Fill missing email with the column mode (categorical) or median (numeric), or a documented default; flag imputed rows.
[clamp_or_quarantine] range:age on age (1 issues): Quarantine out-of-range age rows for source review; clamp only when the business rule allows it, never silently.
[repair_pattern] regex:email on email (1 issues): Repair email formatting (strip separators/spaces) and re-validate; reject values that still fail the pattern.
[dedupe_keep_first] unique:id on id (1 issues): Drop later duplicates of id, keep the first occurrence; log dropped row numbers for audit.

=== Apply fixes and re-check ===
Rows after dedupe: 4
Score before fixes: 79.64 (grade C)
Score after fixes: 93.33 (grade B)
Remaining issues: 3

=== Batch CSV check ===
Batch: 2 files, 5 rows, 7 issues
Average quality score: 79.80 (grade C)
  customers_a.csv: score 71.88 (grade C), 5 issues / 3 rows
  customers_b.csv: score 91.67 (grade B), 2 issues / 2 rows
```

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The suite includes randomized oracle tests: for 30 seeded random
datasets, the engine's issue hit-sets and scores must match an
independent brute-force reference implementation.

## Limitations

- In-memory processing: rows are loaded fully, so very large files
  (multi-GB) need chunking by the caller.
- CSV input only for file checks; other formats can be converted to
  `list[dict]` rows and checked with `QualityChecker.check`.
- Rules are row-local plus uniqueness; cross-table referential checks
  and statistical outlier detection are out of scope for 0.1.0.
- Range checks parse values with `float()`; locale-specific number
  formats (thousands separators) must be normalized first.
- Fix helpers never guess business meaning: clamping and filling are
  offered as strategies, and the caller decides whether to apply them.

## Monetization: data-cleaning services

This library is built to back a paid data-cleaning service workflow:

1. **Audit (free or low-cost lead-in):** run the checker on a client's
   CSV export and deliver the scored report with located issues. The
   0–100 score and per-row issue list make the problem concrete.
2. **Cleaning (paid):** apply the suggested strategies — dedupe with a
   keep-first policy, documented null filling, format normalization —
   then re-run the checker and deliver before/after scores as proof.
3. **Recurring checks (retainer):** batch-check every new vendor or
   weekly export with `check_directory`, and alert when a file's grade
   drops.

The same flow fits freelance listings (data cleaning, Excel/CSV
cleanup, ETL validation) where a reproducible quality report is the
deliverable that justifies the fee.

## Roadmap

- Streaming CSV reader for large files with bounded memory.
- Referential-integrity rules across two datasets.
- Statistical rules: distribution drift and outlier flags.
- Declarative rule configuration from JSON/YAML files.
- HTML report export for client-facing audits.

## License

MIT. See [LICENSE](LICENSE).


## FAQ
### How do I check CSV data quality before loading it into a database or CRM?

Define rules for your columns (not-null, unique, range, enum, regex, cross-field), run QualityChecker.check(rows), and gate the load on the returned 0-100 score. The report lists every failing row with the rule and actual value, so bad feeds are rejected with evidence instead of polluting the warehouse.
### What does the quality score mean?

It is a weighted score across four dimensions — completeness, uniqueness, consistency, and validity — mapped to a letter grade. In the demo dataset the score starts at 79.64 (grade C); after applying the generated fix suggestions it rises to 93.33 (grade B).
### Can it fix the problems it finds?

suggest_fixes(report) returns executable repair suggestions (strategy + action) for the located issues, such as trimming/normalizing values or dropping exact duplicates. You review and apply them; nothing is changed silently.
### Can I audit a whole folder of vendor CSVs at once?

Yes — check_directory("incoming/") checks every CSV in the folder and produces a batch report ranking files by score, which is handy for vendor intake or pre-cleaning audits.
---

*Need this adapted to your files and rules, or done for you? Custom service: [Data Cleaning — Excel/CSV to analysis-ready files](https://www.fiverr.com/dishaodev/clean-your-messy-excel-or-csv-data-and-return-a-tidy-analysis-ready-file) (from $30). Related open-source tools: [mcp-csv-cleaner](https://github.com/xx6708603-sys/mcp-csv-cleaner), [spreadsheet-automation-pro](https://github.com/xx6708603-sys/spreadsheet-automation-pro), [invoice-automation-kit](https://github.com/xx6708603-sys/invoice-automation-kit).*
