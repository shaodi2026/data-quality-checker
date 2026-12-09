"""Subset-task benchmark: Great Expectations 1.x (ephemeral context, pandas).

Same subset tasks as run_ours.py. Note two semantic differences in GE's
unexpected counts, reported as-is:
  - expect_column_values_to_not_be_null counts nulls; our CSV keeps ""
    as empty string, so empty emails are converted to None first to
    match the "missing" definition.
  - expect_column_values_to_be_unique counts every row whose value
    occurs more than once (including first occurrences), whereas
    data-quality-checker counts occurrences after the first.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd

CSV_PATH = Path(__file__).with_name("dirty_50k.csv")


def main() -> None:
    total_start = time.perf_counter()

    import great_expectations as gx

    load_start = time.perf_counter()
    frame = pd.read_csv(CSV_PATH, dtype=str, keep_default_na=False)
    frame["email"] = frame["email"].replace("", None)
    load_seconds = time.perf_counter() - load_start

    context = gx.get_context(mode="ephemeral")
    data_source = context.data_sources.add_pandas("bench")
    asset = data_source.add_dataframe_asset("dirty")
    batch_definition = asset.add_batch_definition_whole_dataframe("whole")
    batch = batch_definition.get_batch(batch_parameters={"dataframe": frame})

    suite = gx.ExpectationSuite(name="subset")
    suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="email"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeUnique(column="id"))
    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToMatchRegex(
            column="email", regex=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
        )
    )
    frame["age"] = frame["age"].astype(int)
    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToBeBetween(column="age", min_value=0, max_value=120)
    )

    validate_start = time.perf_counter()
    result = batch.validate(suite)
    validate_seconds = time.perf_counter() - validate_start

    counts = {}
    for entry in result.results:
        name = entry.expectation_config.type
        counts[name] = entry.result.get("unexpected_count")

    print(json.dumps({
        "tool": f"Great Expectations {gx.__version__}",
        "rows": len(frame),
        "load_seconds": round(load_seconds, 3),
        "validate_seconds": round(validate_seconds, 3),
        "total_seconds_incl_import_and_setup": round(time.perf_counter() - total_start, 3),
        "counts": {
            "T1_missing_email": counts.get("expect_column_values_to_not_be_null"),
            "T2_duplicate_id_GE_semantics": counts.get("expect_column_values_to_be_unique"),
            "T3_bad_email_format_incl_missing": counts.get("expect_column_values_to_match_regex"),
            "T4_age_out_of_range": counts.get("expect_column_values_to_be_between"),
        },
    }, indent=2))


if __name__ == "__main__":
    main()
