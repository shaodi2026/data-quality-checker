# Changelog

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
