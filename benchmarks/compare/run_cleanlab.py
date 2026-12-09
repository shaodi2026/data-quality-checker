"""Subset-task benchmark: cleanlab 2.x (Datalab).

cleanlab targets ML dataset issues (label errors, outliers, duplicates,
near-duplicates) rather than declarative rule validation, so only the
overlapping subset runs natively:
  T2' duplicates: Datalab exact/near-duplicate detection over numeric
      features (age, start, end) — feature-space duplicates, not key
      duplicates; reported under its own definition.
  T4' outliers:   Datalab outlier detection over the same features —
      statistical outliers, not range-rule violations.
T1 (missing-value counting) and T3 (regex format counting) have no
native cleanlab equivalent and are reported as not applicable.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

CSV_PATH = Path(__file__).with_name("dirty_50k.csv")


def main() -> None:
    total_start = time.perf_counter()

    import cleanlab
    from cleanlab import Datalab

    frame = pd.read_csv(CSV_PATH, dtype=str, keep_default_na=False)
    numeric = frame[["age", "start", "end"]].astype(float).to_numpy()
    labels = frame["status"].to_numpy()

    # Phase 1: null issues. Missing email is encoded as NaN in a
    # DataFrame column so cleanlab's null check maps to T1.
    df = frame[["age", "start", "end"]].astype(float)
    df["email_present"] = np.where(frame["email"].to_numpy() == "", np.nan, 1.0)
    df["status"] = labels
    # cleanlab's null issue flags rows whose feature columns are ALL
    # null, so T1 maps to a single-column feature (email presence).
    email_feature = df[["email_present"]].to_numpy()
    null_start = time.perf_counter()
    null_lab = Datalab(data=df, label_name="status")
    null_lab.find_issues(features=email_feature, issue_types={"null": {}})
    null_seconds = time.perf_counter() - null_start
    null_issues = null_lab.get_issues()
    t1 = int(null_issues["is_null_issue"].sum()) if "is_null_issue" in null_issues else "column absent"

    # Phase 2: near-duplicate + outlier over clean numeric features
    # (the kNN-based managers reject NaN inputs, hence the split).
    lab = Datalab(data={"features": numeric, "labels": labels}, label_name="labels")
    find_start = time.perf_counter()
    lab.find_issues(
        features=numeric,
        issue_types={"near_duplicate": {}, "outlier": {}},
    )
    find_seconds = time.perf_counter() - find_start
    issues = lab.get_issues()

    def count(col: str):
        return int(issues[col].sum()) if col in issues else f"column absent; have {list(issues.columns)}"

    print(json.dumps({
        "tool": f"cleanlab {cleanlab.__version__}",
        "rows": len(frame),
        "null_phase_seconds": round(null_seconds, 3),
        "near_dup_outlier_phase_seconds": round(find_seconds, 3),
        "total_seconds_incl_import": round(time.perf_counter() - total_start, 3),
        "counts": {
            "T1_null_issue_rows": t1,
            "T2_near_duplicate_rows_cleanlab_semantics": count("is_near_duplicate_issue"),
            "T3_bad_email_format": "n/a (no native regex rule)",
            "T4_statistical_outliers_cleanlab_semantics": count("is_outlier_issue"),
        },
    }, indent=2))


if __name__ == "__main__":
    main()
