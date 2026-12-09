# data-quality-checker

[![Tests](https://github.com/shaodi2026/data-quality-checker/actions/workflows/tests.yml/badge.svg)](https://github.com/shaodi2026/data-quality-checker/actions/workflows/tests.yml) ![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) [![Docs](https://img.shields.io/badge/docs-GitHub%20Pages-blue)](https://shaodi2026.github.io/data-quality-checker/) ![PyPI: pending release](https://img.shields.io/badge/PyPI-pending%20release-lightgrey)

Documentation: [shaodi2026.github.io/data-quality-checker](https://shaodi2026.github.io/data-quality-checker/) — quick start, rule DSL reference, API reference, runnable examples, FAQ. (The PyPI badge is a placeholder until the first PyPI upload; the package name `data-quality-checker` is verified available.)

**Zero-dependency data quality checks for tabular data: declare rules in code or YAML, get a 0–100 score with every problem located by row, re-validate only what changed, and diff quality over time.**

Version 2.0.0. Pure Python 3.11+ standard library — no third-party
dependencies, nothing to install beyond the package itself. It checks
four dimensions — completeness, uniqueness, consistency, validity —
and returns a weighted quality score, a located issue list (row,
field, rule, actual value), executable fix suggestions, incremental
re-validation against per-row fingerprints, and Markdown trend reports
comparing two runs.

## Quick start

Install (the PyPI command takes effect once the first PyPI release is
uploaded; until then, install from a checkout — same package, same
zero dependencies):

```bash
pip install data-quality-checker
# or, from a checkout today:
git clone https://github.com/shaodi2026/data-quality-checker.git
cd data-quality-checker
pip install .
PYTHONPATH=src python3 examples/demo.py
```

Or use the library directly — rules come from the declarative DSL file
[`examples/rules.yaml`](examples/rules.yaml):

```python
from data_quality_checker import QualityChecker, compare_reports

checker = QualityChecker.from_dsl_file("examples/rules.yaml")
rows = [
    {"id": "1", "email": "alice@example.com", "age": "31", "status": "active", "city": "hangzhou", "start": "1", "end": "5"},
    {"id": "2", "email": "", "age": "150", "status": "unknown", "city": " HZ ", "start": "9", "end": "5"},
]
report = checker.check(rows, source="customers")
print(report.score, report.grade, len(report.issues))
# 65.0 D 5

snapshot = checker.snapshot(rows, source="customers-v1")
rows[1]["email"] = "bob@example.com"
rows[1]["age"] = "30"
result = checker.check_incremental(rows, snapshot, source="customers-v2")
print(result.rows_rechecked, len(result.fixed_issues), result.report.score)
# 1 2 85.83

trend = compare_reports(report, result.report)
print(trend.score_delta, [d.field for d in trend.top_improved_fields])
# 20.83 ['age', 'email']
print(trend.to_markdown())   # full Markdown trend report
```

Rules can equally be built in code (`NotNullRule`, `UniqueRule`,
`RangeRule`, `EnumRule`, `RegexRule`, `FormatRule`, `numeric_le`, …) —
the DSL compiles to the very same rule objects, and the test suite
proves both forms produce identical issue lists on random data.

## Features

| Capability | What it does |
|---|---|
| Four-dimension scoring | Completeness, uniqueness, consistency, validity; weighted 0–100 score with A–F grades |
| Located issues | Every problem carries row number, field, rule id, actual value, and message |
| Declarative rule DSL | YAML-style rule files parsed by a hand-written stdlib parser; line-numbered errors; weights included |
| Incremental validation | SHA-256 row fingerprints + JSON snapshots; only new/changed rows re-evaluated; new/fixed/unchanged issue classification |
| Trend comparison | Score movement, dimension and rule deltas, top worsened/improved fields; Markdown output |
| Fix suggestions & helpers | Per-rule repair strategies plus deterministic `dedupe`, `fill_missing`, `normalize_field`, `clamp_range` |
| Batch CSV checks | `check_csv`, `check_batch`, `check_directory` with row-weighted summaries |
| Text & JSON reports | Human-readable text and machine-readable JSON (including per-dimension stats for later trend diffs) |
| Zero dependencies | Standard library only; embeds anywhere Python 3.11+ runs |

Scoring: each dimension scores `100 * (1 - issues / checks)`. The
overall score is the weighted average with default weights
completeness 0.30, uniqueness 0.25, consistency 0.20, validity 0.25
(configurable via `QualityChecker(rules, weights=...)` or the DSL
`weights:` block). Dimensions with no checks are excluded and weights
renormalized. Grades: A ≥ 95, B ≥ 85, C ≥ 70, D ≥ 50, F below 50.

### The rule DSL

```yaml
rules:
  - type: not_null        # completeness
    field: email
  - type: unique          # uniqueness (field, or fields: [a, b] composite)
    field: id
  - type: range           # validity
    field: age
    min: 0
    max: 120
  - type: enum            # validity
    field: status
    allowed: [active, pending, closed]
  - type: regex           # validity
    field: email
    pattern: "[^@\\s]+@[^@\\s]+\\.[^@\\s]+"
  - type: format          # consistency: strip_lower | date | strip | lower | upper
    field: city
    normalizer: strip_lower
  - type: cross_field     # consistency: le | lt | ge | gt | eq | ne | implies_not_null
    relation: le
    left: start
    right: end
weights:
  validity: 0.4
```

The parser supports indentation mappings, block and flow sequences,
quoted/plain scalars, and comments. Anything outside that subset
(flow mappings, block scalars, tabs in indentation, duplicate keys)
raises `DSLError` with the exact line number instead of being silently
misread. Note that YAML scalars keep their types: quote enum values
(`allowed: ["1", "2"]`) when your data arrives as strings, as CSV
data does.

### Incremental validation

`checker.snapshot(rows)` runs a full check and records a SHA-256
fingerprint per row plus the issues and per-rule check counts;
`snapshot.save("fingerprints.json")` persists it. Later,
`checker.check_incremental(new_rows, snapshot)` compares fingerprints
position by position: unchanged rows reuse their previous results,
new/changed rows are evaluated normally, and uniqueness — the one
global rule — is rescanned over all rows. The merged report is
identical to a full check of the new data (proven by randomized
oracle tests), and the result classifies issues as new, fixed, or
unchanged. `result.next_snapshot()` chains runs. If the rule set
changed since the snapshot, the incremental check refuses and asks
for a fresh full snapshot rather than guessing.

Row identity is positional: inserting a row in the middle marks every
following row as changed. That is conservative and always correct;
append-mostly feeds get the full benefit.

### Trend reports

`compare_reports(before, after)` (or `compare_dicts` on stored JSON
reports) returns score and grade movement, per-dimension score/issue
deltas, per-rule issue deltas sorted worst-first, and the top
worsened/improved fields. `trend.to_markdown()` renders a document
ready for a pull request or a client audit note.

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

=== Declarative rules from examples/rules.yaml ===
Rules loaded from DSL: 7
Code-built score: 79.64 | DSL score: 79.64
Identical issue lists: True

=== Incremental check ===
Incremental check: customers-v2 (base: customers-v1)
Rows: 4 unchanged, 1 changed, 1 new, 0 removed
Rows rechecked: 2 (uniqueness scanned 6 rows)
Issues: 4 new, 2 fixed, 5 unchanged
Quality score: 84.17 (grade C)
New issues:
  row 6 | age | range:age | actual='999' | age=999.0 is above maximum 120
  row 6 | city | format:city | actual='BJ' | city='BJ' should be 'bj' (trimmed lowercase city)
  row 6 | email | regex:email | actual='bad-email' | email='bad-email' does not match [^@\s]+@[^@\s]+\.[^@\s]+
  row 6 | status | enum:status | actual='new' | status='new' not in ['active', 'closed', 'pending']
Fixed issues:
  row 2 | city | format:city | was actual=' HangZhou ' | city=' HangZhou ' should be 'hangzhou' (trimmed lowercase city)
  row 2 | email | not_null:email | was actual='' | email is missing

=== Quality trend (Markdown) ===
# Data quality trend: customers -> customers-fixed

Score: 79.64 (grade C) -> 93.33 (grade B) (+13.69)
Rows: 5 -> 4 | Issues: 7 -> 3 (-4)

## Dimension scores

| Dimension | Score before | Score after | Delta | Issues before | Issues after |
|---|---|---|---|---|---|
| completeness | 80.00 | 100.00 | +20.00 | 1 | 0 |
| consistency | 80.00 | 87.50 | +7.50 | 2 | 1 |
| uniqueness | 80.00 | 100.00 | +20.00 | 1 | 0 |
| validity | 78.57 | 83.33 | +4.76 | 3 | 2 |

## Rule issue changes

| Rule | Dimension | Before | After | Delta |
|---|---|---|---|---|
| le:start<=end | consistency | 1 | 0 | -1 |
| not_null:email | completeness | 1 | 0 | -1 |
| range:age | validity | 1 | 0 | -1 |
| unique:id | uniqueness | 1 | 0 | -1 |

## Top worsened fields

No field got worse.

## Top improved fields

| Field | Before | After | Delta |
|---|---|---|---|
| age | 1 | 0 | -1 |
| email | 2 | 1 | -1 |
| id | 1 | 0 | -1 |
| start+end | 1 | 0 | -1 |
```

## Benchmarks

Measured locally （本机实测） with `PYTHONPATH=src python3
benchmarks/bench.py` — 50,000 seeded dirty rows (missing/duplicate/
out-of-range/malformed values mixed in), best of 3 wall-clock runs,
Python 3.12 on the development machine:

| Scenario | Full check | Incremental check (600 of 50,100 rows changed) | Speedup |
|---|---|---|---|
| Standard rule set (7 rules) | 0.292s (170,946 rows/s) | 0.258s | 1.1× |
| Heavy rule set (16 rules) | 0.632s (79,266 rows/s) | 0.372s | 1.7× |

Snapshot creation (full check + fingerprints + check accounting)
takes 0.907s for the standard rule set. (Numbers from the
2026-12-10 run on the development machine; shared-CPU variance
applies — rerun `benchmarks/bench.py` for yours.) The incremental floor is the
fingerprint pass over all rows plus the uniqueness rescan, so the
advantage grows with rule cost and shrinks toward 1× when rules are
trivial — the benchmark verifies on every run that the incremental
result is byte-identical to the full check. Absolute numbers vary by
machine; rerun `benchmarks/bench.py` for yours.

## Comparison with similar tools （与同类工具对比）

Measured 2026-12-10 on the same 50,000-row dirty dataset
(`benchmarks/compare/dirty_50k.csv`, generated by
`benchmarks/compare/gen_data.py`) and the same subset tasks —
T1 missing-email count, T2 duplicate-id count, T3 bad-email-format
count, T4 out-of-range-age count. Versions: Great Expectations
1.25.0, cleanlab 2.9.0 (with the `datalab` extra), Miller 6.13.0.
Python tools ran in isolated venvs; timings are wall-clock on the
development machine. Full methodology, per-task numbers, and
reproduce commands: [benchmarks/compare/RESULTS.md](benchmarks/compare/RESULTS.md).

| Metric (measured) | data-quality-checker 2.0.0 | Great Expectations 1.25.0 | Miller 6.13.0 | cleanlab 2.9.0 |
|---|---|---|---|---|
| T1 / T2 / T3 / T4 counts | 1,476 / 947 / 1,017 / 993 | 1,476 / 1,876 * / 1,017 / 993 | 1,476 / 947 / 1,017 / 993 | 1,476 / 6,983 † / n/a / 2,117 † |
| Subset-task compute | 0.179s (best of 3) | 0.65s validate | 5.58s (5 invocations) | 1.78s |
| End-to-end (start → counts) | 1.19s | 14.1s warm (import + setup + validate) | 5.69s | 7.74s |
| Startup (import / `--version`) | 0.30s | 10.45s | 0.008s | 4.41s |
| Peak memory | 69 MB | 212 MB | 231 MB | 283 MB |
| Runtime dependencies | 0 | 35 packages | 0 (single binary) | 32 packages |
| Installed size | 0.26 MB (wheel 37 KB) | 377 MB | 34 MB binary | 571 MB |

\* Great Expectations counts every row whose id occurs more than once
(including first occurrences); this package and Miller count
occurrences after the first. The duplicate set is identical
(947 + 929 distinct duplicated ids = 1,876) — only the counting
convention differs.

† cleanlab answers different questions: feature-space
near-duplicates and statistical outliers, not key-duplicate or
range-rule counts; it has no native regex rule (T3). It is also the
only tool here that detects ML label errors, its core feature.

Feature coverage (native capability; competitor rows from the
measured runs plus each project's public documentation as of
2026-12-10):

| Capability | data-quality-checker | Great Expectations | Miller | cleanlab |
|---|---|---|---|---|
| Declarative rule validation | yes | yes (expectations) | via filter expressions | partial (null only) |
| 0–100 score + grades | yes | no (pass/fail) | no | no |
| Fix suggestions / repair helpers | yes | no | manual transforms | no |
| Incremental re-validation | yes | no | no | no |
| Before/after trend reports | yes (Markdown) | Data Docs / history | no | no |
| SQL pushdown / connectors | no | yes | no | no |
| ML label-error detection | no | no | no | yes |
| Statistical outliers / near-duplicates | no | partial | manual | yes |
| General data wrangling | no | no | yes | no |
| Zero third-party dependencies | yes | no | yes (static binary) | no |

How to read this honestly:

- **Great Expectations** is a full data-quality framework:
  expectation suites, SQL execution, many connectors, generated
  documentation. Its validate step itself is fast (0.65s); the
  end-to-end gap above is import and context setup, which matter
  most for short-lived scripts and embedded use. If you need
  warehouse-scale expectation management, use it.
- **Miller** is a general-purpose record processor with
  effectively instant startup and streaming I/O. Each task above is
  a separate invocation with a hand-written expression; there is no
  scoring, issue report, or fix workflow.
- **cleanlab** solves a different problem — ML dataset issues
  (label errors, outliers, near-duplicates) — and is the right tool
  for that. It has no declarative rule engine.
- **data-quality-checker** trades breadth for embeddability: zero
  dependencies, a 37 KB wheel, sub-second startup-to-answer on this
  workload, and score/fix/trend/incremental outputs the other tools
  do not produce. It has no SQL pushdown, no connectors, and loads
  rows in memory.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

163 tests, all passing. Beyond unit tests, the suite carries three
randomized oracles: engine output vs an independent brute-force
reference (30 seeded datasets), DSL-compiled rules vs hand-written
rules (30 seeded datasets), incremental checks vs full checks on
randomly mutated datasets (40 seeds, including insert/remove/change
mutations and chained snapshots), and trend deltas vs naive
recomputation (30 report pairs).

## Use cases

- Pre-load validation for CSV feeds before they enter a warehouse or CRM.
- Auditing a client's exported spreadsheet before a data-cleaning job:
  the report shows exactly which rows are broken and why.
- Regression checks in a data pipeline: fail the load when the score
  drops below a threshold, and trend-diff each delivery against the last.
- Batch intake: scan a folder of vendor CSVs and rank them by score.
- Recurring feeds: snapshot once, then incrementally validate each new
  delivery and report only new and fixed issues.

## Limitations

- In-memory processing: rows are loaded fully, so very large files
  (multi-GB) need chunking by the caller.
- CSV input only for file checks; other formats can be converted to
  `list[dict]` rows and checked with `QualityChecker.check`.
- Rules are row-local plus uniqueness; cross-table referential checks
  and statistical outlier detection are out of scope.
- Incremental row identity is positional (see above); feeds that
  reorder rows wholesale will recheck most rows, though results stay
  exact.
- Range and numeric cross-field checks parse values with `float()`;
  locale-specific number formats (thousands separators) must be
  normalized first. Non-numeric values are reported as issues, never
  crash the check.
- Fix helpers never guess business meaning: clamping and filling are
  offered as strategies, and the caller decides whether to apply them.

## Monetization: data-cleaning services

This library is built to back a paid data-cleaning service workflow:

1. **Audit (free or low-cost lead-in):** run the checker on a client's
   CSV export and deliver the scored report with located issues. The
   0–100 score and per-row issue list make the problem concrete.
2. **Cleaning (paid):** apply the suggested strategies — dedupe with a
   keep-first policy, documented null filling, format normalization —
   then re-run the checker and deliver before/after scores plus a
   trend report as proof.
3. **Recurring checks (retainer):** snapshot the client's feed once,
   then incrementally validate every new delivery and report new and
   fixed issues; alert when the grade drops.

The same flow fits freelance listings (data cleaning, Excel/CSV
cleanup, ETL validation) where a reproducible quality report is the
deliverable that justifies the fee.

## Roadmap

- Streaming CSV reader for large files with bounded memory.
- Key-based (rather than positional) incremental row identity.
- Referential-integrity rules across two datasets.
- Statistical rules: distribution drift and outlier flags.
- HTML report export for client-facing audits.

## License

MIT. See [LICENSE](LICENSE).

## FAQ

### How do I check CSV data quality before loading it into a database or CRM?

Define rules for your columns (not-null, unique, range, enum, regex, cross-field) in code or in a YAML rule file, run the checker, and gate the load on the returned 0–100 score. The report lists every failing row with the rule and actual value, so bad feeds are rejected with evidence instead of polluting the warehouse.

### What does the quality score mean?

It is a weighted score across four dimensions — completeness, uniqueness, consistency, and validity — mapped to a letter grade (A ≥ 95 down to F below 50). In the demo dataset the score starts at 79.64 (grade C); after applying the generated fix suggestions it rises to 93.33 (grade B).

### Can it fix the problems it finds?

`suggest_fixes(report)` returns executable repair suggestions (strategy + action) for the located issues, such as trimming/normalizing values or dropping exact duplicates, and helpers like `dedupe`, `fill_missing`, `normalize_field`, and `clamp_range` apply them deterministically. You review and apply them; nothing is changed silently.

### How do I avoid re-checking a whole feed when only a few rows changed?

Take a snapshot once with `checker.snapshot(rows)` and save it (`snapshot.save("fingerprints.json")`). For each new delivery, `checker.check_incremental(new_rows, snapshot)` fingerprints the rows, re-evaluates only new or changed ones, and reports which issues are new, fixed, or unchanged. The merged report is identical to a full check — the test suite proves that on randomly mutated datasets.

### How do I show a client that data quality improved after cleaning?

Run `compare_reports(before, after)` and share `trend.to_markdown()`: it shows the score movement (for example 79.64 C → 93.33 B), per-dimension and per-rule deltas, and the fields that improved or worsened most. Stored JSON reports work too, via `compare_dicts`.

### Can I audit a whole folder of vendor CSVs at once?

Yes — `check_directory("incoming/")` checks every CSV in the folder and produces a batch report ranking files by score, which is handy for vendor intake or pre-cleaning audits.

### Do I need to install anything heavy, like pandas or a YAML parser?

No. The library is pure standard-library Python 3.11+, including its own YAML-style rule parser. `pip install data-quality-checker` (once the PyPI release lands), `pip install .` from a checkout, or just put `src` on `PYTHONPATH`.

---

*Need this adapted to your files and rules, or done for you? Custom service: [Data Cleaning — Excel/CSV to analysis-ready files](https://www.fiverr.com/dishaodev/clean-your-messy-excel-or-csv-data-and-return-a-tidy-analysis-ready-file) (from $30). Related open-source tools: [mcp-csv-cleaner](https://github.com/shaodi2026/mcp-csv-cleaner), [spreadsheet-automation-pro](https://github.com/shaodi2026/spreadsheet-automation-pro), [invoice-automation-kit](https://github.com/shaodi2026/invoice-automation-kit).*
