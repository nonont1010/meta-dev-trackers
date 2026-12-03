#!/usr/bin/env bash
# One-line gate. Details live in target/verify/.
#   scripts/verify.sh                     full suite
#   scripts/verify.sh --quick             lint, smoke, unit
#   scripts/verify.sh --tier a,b          those tiers
#   scripts/verify.sh --only s1 [s2...]   named stages
#   scripts/verify.sh --match PATTERN     pytest -k
#   scripts/verify.sh --failed            stages that failed last time
#   scripts/verify.sh --list              stage<TAB>tier
#   scripts/verify.sh --status            last one-line result
#   scripts/verify.sh --report            last report.md
# Prints: PASS n/n Ss   or   FAIL k/n: stages -> target/verify/<stage>/fail.txt
# Exit 0 pass, 1 fail, 2 usage. A pytest skip fails the stage.
set -uo pipefail
cd "$(dirname "$0")/.."
OUT=target/verify
mkdir -p "$OUT"
PYTHON_BIN="${PYTHON:-python3}"
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"

all_stages() {
  printf 'lint\tlint\n'
  local tier f b
  for tier in smoke unit integration system perf stress torture security; do
    [ -d "tests/$tier" ] || continue
    for f in "tests/$tier"/test_*.py; do
      [ -e "$f" ] || continue
      b=$(basename "$f" .py)
      printf '%s\t%s\n' "${tier}:${b}" "$tier"
    done
  done
}

stage_tier() {
  all_stages | awk -F '\t' -v s="$1" '$1==s {print $2; exit}'
}

usage() {
  echo "usage: scripts/verify.sh [--quick|--tier t1,t2|--only s...] [--match PAT] [--failed|--list|--status|--report]" >&2
  exit 2
}

if [ "${1:-}" = "--list" ]; then all_stages; exit 0; fi
if [ "${1:-}" = "--status" ]; then
  [ -f "$OUT/line" ] && cat "$OUT/line" || echo "NO_RUN"
  exit 0
fi
if [ "${1:-}" = "--report" ]; then
  [ -f "$OUT/report.md" ] && cat "$OUT/report.md" || echo "NO_RUN"
  exit 0
fi

MATCH=""
MODE="full"
ONLY=()
TIER_FILTER=""
while [ $# -gt 0 ]; do
  case "$1" in
    --quick) MODE=quick; shift ;;
    --failed) MODE=failed; shift ;;
    --tier)
      shift
      TIER_FILTER="${1:-}"
      [ -n "$TIER_FILTER" ] || usage
      MODE=tier
      shift
      ;;
    --only)
      MODE=only
      shift
      while [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; do
        ONLY+=("$1")
        shift
      done
      ;;
    --match)
      shift
      MATCH="${1:-}"
      [ -n "$MATCH" ] || usage
      shift
      ;;
    -h|--help) usage ;;
    *) usage ;;
  esac
done

select_stages() {
  case "$MODE" in
    quick) all_stages | awk -F '\t' '$2=="lint" || $2=="smoke" || $2=="unit" {print $1}' ;;
    tier)
      all_stages | awk -F '\t' -v t=",$TIER_FILTER," 'index(t, "," $2 ",") {print $1}'
      ;;
    only) printf '%s\n' "${ONLY[@]}" ;;
    failed)
      if [ ! -f "$OUT/summary.tsv" ]; then echo "no prior run" >&2; exit 1; fi
      awk -F '\t' '$3=="FAIL" {print $1}' "$OUT/summary.tsv"
      ;;
    *) all_stages | awk -F '\t' '{print $1}' ;;
  esac
}

mapfile -t STAGES < <(select_stages)
if [ "${#STAGES[@]}" -eq 0 ]; then
  echo "FAIL 0/0: no stages selected" | tee "$OUT/line"
  echo FAIL > "$OUT/STATUS"
  exit 1
fi

START=$(date +%s)
PASS_N=0
FAIL_N=0
FAIL_NAMES=()
: > "$OUT/summary.tsv"

for s in "${STAGES[@]}"; do
  tier=$(stage_tier "$s")
  if [ -z "$tier" ]; then
    echo "unknown stage: $s" >&2
    exit 2
  fi
  dir="$OUT/$s"
  mkdir -p "$dir"
  t0=$(date +%s)
  if [ "$s" = "lint" ]; then
    "$PYTHON_BIN" -m compileall -q src tests >"$dir/log" 2>&1
    rc=$?
  else
    name="${s#*:}"
    target="tests/$tier/$name.py"
    if [ -n "$MATCH" ]; then
      "$PYTHON_BIN" -m pytest -q -rs --tb=short -k "$MATCH" "$target" >"$dir/log" 2>&1
    else
      "$PYTHON_BIN" -m pytest -q -rs --tb=short "$target" >"$dir/log" 2>&1
    fi
    rc=$?
    if [ "$rc" -eq 0 ] && grep -E -q '[0-9]+ skipped' "$dir/log"; then
      echo "SKIP_IS_FAIL" >>"$dir/log"
      rc=1
    fi
  fi
  t1=$(date +%s)
  secs=$((t1 - t0))
  if [ "$rc" -eq 0 ]; then
    echo PASS >"$dir/status"
    printf '%s\t%s\tPASS\t%s\n' "$s" "$tier" "$secs" >>"$OUT/summary.tsv"
    PASS_N=$((PASS_N + 1))
    : >"$dir/fail.txt"
  else
    echo FAIL >"$dir/status"
    printf '%s\t%s\tFAIL\t%s\n' "$s" "$tier" "$secs" >>"$OUT/summary.tsv"
    tail -n 40 "$dir/log" >"$dir/fail.txt"
    FAIL_N=$((FAIL_N + 1))
    FAIL_NAMES+=("$s")
  fi
done

END=$(date +%s)
TOTAL=$((END - START))
RAN=$((PASS_N + FAIL_N))

{
  echo "# verify"
  echo
  echo "python: $PYTHON_BIN"
  echo
  echo 'stage | tier | result | secs'
  echo '--- | --- | --- | ---'
  awk -F '\t' '{printf "%s | %s | %s | %s\n", $1, $2, $3, $4}' "$OUT/summary.tsv"
} >"$OUT/report.md"

"$PYTHON_BIN" - "$OUT/junit.xml" "$OUT/summary.tsv" <<'PY'
import sys
from xml.sax.saxutils import escape
path, tsv = sys.argv[1], sys.argv[2]
rows = []
for line in open(tsv, encoding="utf-8"):
    parts = line.rstrip("\n").split("\t")
    if len(parts) >= 3:
        rows.append(parts)
fail = sum(1 for r in rows if r[2] == "FAIL")
out = ['<?xml version="1.0" encoding="UTF-8"?>',
       f'<testsuite name="verify" tests="{len(rows)}" failures="{fail}">']
for r in rows:
    name = escape(r[0])
    if r[2] == "FAIL":
        out.append(f'<testcase classname="verify" name="{name}"><failure message="FAIL"/></testcase>')
    else:
        out.append(f'<testcase classname="verify" name="{name}"/>')
out.append("</testsuite>")
open(path, "w", encoding="utf-8").write("\n".join(out) + "\n")
PY

if [ "$FAIL_N" -eq 0 ]; then
  line="PASS ${RAN}/${RAN} ${TOTAL}s"
  echo PASS >"$OUT/STATUS"
  printf '%s\n' "$line" | tee "$OUT/line"
  exit 0
fi
first="${FAIL_NAMES[0]}"
joined=$(IFS=,; echo "${FAIL_NAMES[*]}")
line="FAIL ${FAIL_N}/${RAN}: ${joined} -> ${OUT}/${first}/fail.txt"
echo FAIL >"$OUT/STATUS"
printf '%s\n' "$line" | tee "$OUT/line"
exit 1
