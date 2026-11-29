#!/bin/bash
# One CI job reproduced locally. Usage: bash s3_job.sh <job>
# Jobs: checks313 checks311 wheels indep-data-preparation indep-data-mining-framework indep-strategy-evaluation repeat
# Writes $T/<job>/steps.tsv (step<TAB>rc<TAB>secs<TAB>command), per-step logs, status file.
set -uo pipefail
S=/tmp/claude-0/-home-user/cf906ffb-2d48-5b03-ad1a-0fe97bf52294/scratchpad
W=/mnt/project-files/review/repo-audit/work/2026-11-29
M=$S/main
T=$W/tests
job=$1
J=$T/$job
mkdir -p "$J"
: > "$J/steps.tsv"
echo "running" > "$J/status"
export RUFF_CACHE_DIR="$J/.ruff_cache"
export MYPY_CACHE_DIR="$J/.mypy_cache"
export COVERAGE_FILE="$J/.coverage"
n=0
step() {  # step <name> <cwd> <cmd...>
  local name=$1 cwd=$2; shift 2
  n=$((n+1))
  local t0=$(date +%s)
  ( cd "$cwd" && "$@" ) > "$J/step${n}_${name}.log" 2>&1
  local rc=$?
  local t1=$(date +%s)
  printf '%s\t%s\t%s\t%s\n' "$name" "$rc" "$((t1-t0))" "$*" >> "$J/steps.tsv"
  echo "$(date -u +%FT%TZ) $job step$n $name rc=$rc secs=$((t1-t0))" >> "$T/driver.log"
  return $rc
}
pyfile_check() {  # pyfile_check <python> <must-start-with>
  "$1" -c "
import sys, invest_data, invest_mining, invest_evaluation
bad=0
for m in (invest_data, invest_mining, invest_evaluation):
    ok = m.__file__.startswith(sys.argv[1]); print(m.__name__, m.__file__, 'OK' if ok else 'NOT IN ENV'); bad |= (not ok)
sys.exit(bad)" "$2"
}
pyfile_check_one() {  # pyfile_check_one <python> <module(s) comma> <must-start-with>
  "$1" -c "
import sys, importlib
bad=0
for name in sys.argv[1].split(','):
    m=importlib.import_module(name); ok=m.__file__.startswith(sys.argv[2]); print(name, m.__file__, 'OK' if ok else 'NOT IN ENV'); bad |= (not ok)
sys.exit(bad)" "$2" "$3"
}
case "$job" in
  checks313|checks311)
    if [ "$job" = checks311 ]; then
      export UV_PROJECT_ENVIRONMENT=$S/venv311
      step sync "$M" uv sync --frozen --python /usr/bin/python3.11
    else
      step sync "$M" uv sync --frozen
    fi
    step ruff-format "$M" uv run ruff format --check .
    step ruff-check "$M" uv run ruff check .
    step mypy "$M" uv run mypy data-pipeline/data-preparation/src data-mining-framework/src strategy-evaluation/src scripts tests/type_checks
    step pytest "$M" uv run pytest --cov=invest_data --cov=invest_mining --cov=invest_evaluation --cov-branch --cov-report=term-missing "--cov-report=json:$J/cov.json" --durations=25 "--junitxml=$J/junit.xml" -o "cache_dir=$J/.pytest_cache"
    step coverage-json "$M" uv run coverage json -q -o "$J/coverage.json"
    step coverage-floors "$M" uv run python scripts/check_coverage_floors.py "$J/coverage.json"
    step markdown-links "$M" uv run python scripts/check_markdown_links.py
    step python-version "$M" uv run python -c 'import sys; print(sys.version)'
    ;;
  wheels)
    rm -rf "$S/wheels"; mkdir -p "$S/wheels"
    step build "$M" uv build --all-packages --out-dir "$S/wheels/dist"
    step venv "$M" uv venv --python /usr/bin/python3.11 "$S/wheels/venv"
    step install "$M" bash -c "uv pip install --python '$S/wheels/venv' '$S'/wheels/dist/*.whl pytest"
    step cli-smoke "$M" bash -c "for cli in invest-data invest-mine invest-eval; do '$S/wheels/venv/bin/'\$cli --help > /dev/null || exit 1; done"
    step pytest "$S/wheels" "$S/wheels/venv/bin/python" -m pytest -p no:cacheprovider --rootdir "$M" "$M/data-pipeline/data-preparation/tests" "$M/data-mining-framework/tests" "$M/strategy-evaluation/tests" "$M/tests/test_pipeline.py" "--junitxml=$J/junit.xml"
    step pyfile "$S/wheels" pyfile_check "$S/wheels/venv/bin/python" "$S/wheels/venv"
    step pip-freeze "$S/wheels" uv pip freeze --python "$S/wheels/venv"
    ;;
  indep-*)
    name=${job#indep-}
    case "$name" in
      data-preparation) comp=data-pipeline/data-preparation; mods=invest_data ;;
      data-mining-framework) comp=data-mining-framework; mods=invest_data,invest_mining ;;
      strategy-evaluation) comp=strategy-evaluation; mods=invest_data,invest_evaluation ;;
    esac
    V=$S/indep/$name
    rm -rf "$V"; mkdir -p "$S/indep"
    step venv "$M" uv venv --python /usr/bin/python3.11 "$V"
    step install "$M" uv pip install --python "$V" ./data-pipeline/data-preparation "./$comp" pytest
    if [ "$name" = strategy-evaluation ]; then
      step mining-not-importable "$M" "$V/bin/python" -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('invest_mining') is not None)"
    fi
    step pytest "$M" "$V/bin/python" -m pytest -p no:cacheprovider "$comp/tests" "--junitxml=$J/junit.xml"
    step pyfile "$M" pyfile_check_one "$V/bin/python" "$mods" "$V"
    step pip-freeze "$M" uv pip freeze --python "$V"
    ;;
  repeat)
    export PYTHONHASHSEED=12345
    step pytest "$M" uv run pytest -p no:cacheprovider "--junitxml=$J/junit.xml"
    ;;
  *) echo "unknown job $job" >&2; echo "error" > "$J/status"; exit 2 ;;
esac
fails=$(awk -F'\t' '$2!=0' "$J/steps.tsv" | wc -l)
if [ "$fails" -eq 0 ]; then echo "pass" > "$J/status"; else echo "FAIL" > "$J/status"; fi
echo "$(date -u +%FT%TZ) $job DONE status=$(cat "$J/status")" >> "$T/driver.log"
