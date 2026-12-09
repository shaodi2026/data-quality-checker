# Release notes — data-quality-checker 2.0.0

Status: draft for the first PyPI release (name `data-quality-checker`
verified available on PyPI, 2026-12-10). Version follows semantic
versioning; 2.0.0 keeps the 0.1.0 public API unchanged and adds the
DSL, incremental validation, and trend comparison described below.

## Highlights

- **Zero-dependency data quality checks** for tabular data: four
  dimensions (completeness, uniqueness, consistency, validity), a
  weighted 0–100 score with A–F grades, and every issue located by
  row, field, rule, and actual value.
- **Declarative rule DSL**: YAML-style rule files parsed by a
  hand-written standard-library parser with line-numbered errors,
  compiling to the same rule objects as the code API.
- **Incremental validation**: SHA-256 row fingerprints plus JSON
  snapshots; only new/changed rows are re-evaluated, issues are
  classified new/fixed/unchanged, and the merged report is identical
  to a full check (proven by randomized oracle tests).
- **Trend reports**: score movement, dimension and rule deltas, top
  worsened/improved fields, rendered as Markdown for pull requests
  and client audit notes.
- **Fix suggestions and helpers**: per-rule repair strategies plus
  deterministic `dedupe`, `fill_missing`, `normalize_field`,
  `clamp_range`.
- **Batch CSV checks** over files or a directory, with text and JSON
  reports (JSON carries per-dimension stats for later trend diffs).

## Packaging and documentation (this release)

- PyPI-ready packaging: `pyproject.toml` (setuptools, src layout,
  zero runtime dependencies, Python ≥ 3.11), sdist + wheel built and
  verified in a clean venv against a real dirty-CSV check.
  `pip install data-quality-checker` takes effect once the PyPI
  upload is done; until then `pip install .` from a checkout is
  equivalent.
- Documentation site in `docs/` (quick start, DSL reference, API
  reference, five runnable scenarios with real outputs, FAQ),
  deployable to GitHub Pages via `ci/pages.yml` (see the enablement
  steps in that file) at
  https://shaodi2026.github.io/data-quality-checker/.
- Measured comparison against Great Expectations 1.25.0, cleanlab
  2.9.0, and Miller 6.13.0 on 50,000 dirty rows
  (`benchmarks/compare/RESULTS.md`): identical subset-task counts
  where definitions match; 37 KB wheel and 0.30 s startup vs
  377 MB / 571 MB site-packages for the Python frameworks.
- Issue templates and a contributing guide.

## Performance (measured, development machine, best of 3)

- Full 7-rule check, 50,000 dirty rows: 0.292 s (~171k rows/s)
- Incremental recheck, 600 of 50,100 rows changed: 0.258 s
- Heavy 16-rule set: 0.632 s full / 0.372 s incremental
- Rerun `benchmarks/bench.py` for your machine's numbers.

## Compatibility

- Python ≥ 3.11 (CI: 3.11, 3.12). No runtime dependencies.
- The 0.1.0 API is unchanged; all 2.0.0 additions are new entry
  points (`from_dsl`, `snapshot`, `check_incremental`,
  `compare_reports`, …).

## Known limits

- In-memory processing; multi-GB files need caller-side chunking.
- CSV file input; other formats convert to `list[dict]` rows.
- Row-local rules plus uniqueness; no cross-table referential
  checks, statistical outlier detection, or SQL pushdown.
- Incremental row identity is positional.

## Verification

163 tests, all passing, including randomized oracles: engine vs an
independent brute-force reference, DSL vs hand-written rules,
incremental vs full checks on mutated datasets, and trend deltas vs
naive recomputation.
