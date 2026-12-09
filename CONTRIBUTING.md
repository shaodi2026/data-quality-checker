# Contributing to data-quality-checker

Thanks for your interest. This project has one hard constraint that
shapes everything else: **zero runtime dependencies**. The library is
pure Python 3.11+ standard library, and contributions must keep it
that way — no pandas, no PyYAML, no test-only frameworks beyond
`unittest`.

## Development setup

```bash
git clone https://github.com/shaodi2026/data-quality-checker.git
cd data-quality-checker
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

That is the whole setup. Optional, for packaging work:

```bash
python3 -m venv .venv && .venv/bin/pip install build
.venv/bin/python -m build --sdist --wheel
```

## Running things

- Tests: `PYTHONPATH=src python3 -m unittest discover -s tests -v`
  (163 tests; all must pass).
- Demo: `PYTHONPATH=src python3 examples/demo.py`
- Scenario examples: `PYTHONPATH=src python3 examples/scenarios/01_csv_load_gate.py` (etc.)
- Benchmark: `PYTHONPATH=src python3 benchmarks/bench.py`
- Tool comparison: see `benchmarks/compare/RESULTS.md` for the
  reproduce commands.

## Contribution guidelines

- **Correctness first.** New rule types or engine changes need tests,
  ideally including the randomized-oracle style used in
  `tests/test_random_oracle.py` (compare against an independent
  brute-force reference). Incremental-validation changes must keep
  the incremental-vs-full equivalence tests green.
- **Keep the public API stable.** Additions are fine; changing
  existing signatures or report fields needs a major-version
  discussion in an issue first.
- **Honest numbers.** README and docs only carry measured figures
  with their methodology. If you change performance, rerun
  `benchmarks/bench.py` and update the numbers you touched.
- **Docs examples must be real.** Any output shown in `docs/` or the
  README must be the verbatim result of running the code. The
  examples page is generated from the scenario scripts and their
  captured output.
- **Style.** Match the surrounding code: type hints, small focused
  modules under `src/data_quality_checker/`, docstrings on public
  API. No new dependencies, including in tests.
- **Scope.** Row-local rules plus uniqueness is the current design
  boundary. Referential-integrity rules, streaming input, and
  statistical rules are roadmap items — open an issue to discuss
  before building them.

## Reporting bugs and requesting features

Use the issue templates (bug report / feature request). For bugs, a
minimal rule set plus a few rows that reproduce the problem is worth
more than a long description. Please include your Python version and
the package version (`data_quality_checker.__version__`).

## Versioning

Semantic versioning. The changelog (`CHANGELOG.md`) records every
release; user-visible changes should add an entry under the
unreleased/next version heading in the same pull request.

## License

By contributing you agree that your contributions are licensed under
the MIT license, the same license as the project.
