#!/usr/bin/env bash
# Subset-task benchmark: Miller (mlr) 6.x, one invocation per task.
# T2 uses total - distinct ids, which equals duplicate occurrences
# after the first (ids are never missing in this dataset).
set -u
cd "$(dirname "$0")"
MLR="${MLR:-mlr}"
CSV=dirty_50k.csv

run() {
  local label="$1"; shift
  local start end out
  start=$(date +%s.%N)
  out=$("$@" 2>/dev/null | tr '\n' ' ')
  end=$(date +%s.%N)
  awk -v l="$label" -v o="$out" -v s="$start" -v e="$end" \
    'BEGIN { printf "%s: %s (%.3fs)\n", l, o, e - s }'
}

total_start=$(date +%s.%N)
run "rows_total" $MLR --csv count "$CSV"
run "T1_missing_email" $MLR --csv filter '$email == ""' then count "$CSV"
run "T2_distinct_ids" $MLR --csv count-distinct -f id then count "$CSV"
run "T3_bad_email_format" $MLR --csv filter '$email != "" && !($email =~ "^[^@ ]+@[^@ ]+[.][^@ ]+$")' then count "$CSV"
run "T4_age_out_of_range" $MLR --csv filter '$age < 0 || $age > 120' then count "$CSV"
total_end=$(date +%s.%N)
awk -v s="$total_start" -v e="$total_end" 'BEGIN { printf "total_wall_seconds: %.3f\n", e - s }'
$MLR --version
