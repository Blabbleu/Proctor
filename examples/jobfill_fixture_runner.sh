#!/bin/bash
# Opt-in adapter for the fixed detached JobFill fixture, not a general worker.
# ROLE JOB_ID OUT SKILL CONTROL TIMEOUT; PROCTOR_ATTEMPT is supervisor-supplied.
set -eu
if [ "$#" -ne 6 ]; then
  echo 'expected ROLE JOB_ID OUT SKILL CONTROL TIMEOUT' >&2; exit 2
fi
role=$1 job=$2 out=$3 skill=$4 control=$5 timeout=$6
attempt=${PROCTOR_ATTEMPT:-}
case "$role" in title|company) ;; *) echo 'invalid role' >&2; exit 2;; esac
for identity in "$job" "$attempt"; do
  if [[ ! "$identity" =~ ^[A-Za-z0-9_.-]{1,128}$ ]]; then
    echo 'invalid job or supervisor attempt' >&2; exit 2
  fi
done
out=$(realpath -e -- "$out")
control=$(realpath -e -- "$control")
case "$control/" in "$out/"*) echo 'control overlaps output' >&2; exit 2;; esac
case "$out/" in "$control/"*) echo 'control overlaps output' >&2; exit 2;; esac
if [ -e "$out/report.json" ] || [ -L "$out/report.json" ]; then
  echo 'preexisting report' >&2; exit 2
fi
# mkdir is deliberately exclusive: a retry with the same attempt must fail.
attempt_out="$out/fixture-$attempt"
mkdir -m 750 -- "$attempt_out" || exit 2
worker="$(dirname -- "$(realpath -e -- "$0")")/jobfill_fixture_worker.py"
"$worker" "$role" "$attempt_out" "$skill" --detached "$control" "$job" "$attempt" "$timeout" >&2
# Publish without replacement, then leave exactly one link for the collector.
# If linking fails, preserve the inner report and do not emit a result.
ln -T -- "$attempt_out/report.json" "$out/report.json"
rm -- "$attempt_out/report.json"
cat -- "$attempt_out/worker.jsonl"
printf '\n'
