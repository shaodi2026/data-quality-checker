# Changelog

## 2.0.0 - 2026-12-10

- Declarative rule DSL (`data_quality_checker.dsl`): a hand-written,
  standard-library-only YAML-style parser (indentation mappings, block
  and flow sequences, scalars, comments) with line-numbered errors,
  compiling to the same rule objects as the code API. Supports
  not-null, unique (single/composite), range, enum, regex, format
  normalizers, cross-field numeric relations (`le`/`lt`/`ge`/`gt`/
  `eq`/`ne`), `implies_not_null`, per-rule ids, and dimension weights.
  Entry points: `load_rules`, `load_checker`, `QualityChecker.from_dsl`
  and `from_dsl_file`; example in `examples/rules.yaml`.
- Incremental validation (`data_quality_checker.incremental`): per-row
  SHA-256 fingerprints plus a JSON snapshot format
  (`PreviousRun.save`/`load`). `check_incremental` re-evaluates only
  new/changed rows (uniqueness is rescanned globally), classifies
  issues as new/fixed/unchanged, and produces a report identical to a
  full check — proven against brute-force full checks on random
  mutated datasets.
- Quality trend comparison (`data_quality_checker.trend`):
  `compare_reports` / `compare_dicts` produce score movement,
  dimension and rule deltas, and top worsened/improved fields,
  rendered as Markdown or dict.
- `Report.to_dict` now includes `dimension_stats` (checks, issues,
  score per dimension) so stored JSON reports can be trend-compared.
- Robustness: numeric cross-field rules (`numeric_le` and DSL numeric
  relations) now report non-numeric values as consistency issues
  instead of raising `ValueError`.
- Performance: faster uniqueness evaluation, bulk per-row check
  accounting, and a C-accelerated fingerprint encoder; see
  `benchmarks/bench.py` (50,000 dirty rows).
- Test suite grows from 36 to 163 tests, including randomized oracles
  for DSL-vs-code equivalence, incremental-vs-full equivalence, and
  trend-vs-naive-statistics equivalence. The 0.1.0 API is unchanged.
- Packaging: PyPI-ready `pyproject.toml` (name `data-quality-checker`
  verified available on PyPI; zero runtime dependencies, Python
  >= 3.11, classifiers and project URLs), `MANIFEST.in`, and a local
  sdist + wheel build verified end to end in a clean venv (install
  from wheel, real dirty-CSV check, JSON report round-trip).
- Documentation site in `docs/` (quick start, rule DSL reference,
  generated API reference, five runnable scenario examples with real
  outputs, FAQ), with a GitHub Pages workflow in `ci/pages.yml` and
  internal-link verification.
- Measured tool comparison in `benchmarks/compare/`: Great
  Expectations 1.25.0, cleanlab 2.9.0, and Miller 6.13.0 run on the
  same 50,000 dirty rows and subset tasks; counts, timings, memory,
  and install footprints recorded in `benchmarks/compare/RESULTS.md`.
- Release process: `RELEASE-NOTES.md`, GitHub issue templates
  (`.github/ISSUE_TEMPLATE/`), and `CONTRIBUTING.md`. README gains
  install instructions, the comparison table, and documentation
  links.

## 0.1.0 - 2026-12-09

- Initial release.
- Rule engine with four dimensions: completeness (`NotNullRule`),
  uniqueness (`UniqueRule`, single and composite keys), consistency
  (`FormatRule`, `CrossFieldRule`, `numeric_le`, `implies_not_null`),
  and validity (`RangeRule`, `EnumRule`, `RegexRule`).
- Weighted 0-100 quality scoring with A-F grades; dimensions without
  checks are excluded and weights renormalized.
- Located issue reports (row number, field, rule, actual value) with
  text and JSON rendering.
- Fix suggestions grouped by rule plus executable fix helpers:
  `dedupe`, `fill_missing`, `normalize_field`, `clamp_range`.
- CSV batch checking over multiple files or a directory, with a
  row-weighted batch summary.
- Randomized oracle tests comparing engine output against an
  independent brute-force reference.
