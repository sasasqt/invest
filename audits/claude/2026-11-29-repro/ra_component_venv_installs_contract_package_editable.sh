#!/usr/bin/env bash
# Repo audit 2026-11-29, step 3 extra check (live file: "print each package's __file__ from the
# installed environment and check that it points into that environment, not the source tree").
#
# ci.yml independent-install (lines 57-80) installs each component "alone (plus the data contract
# package it depends on)" with
#   uv pip install --python /tmp/venv ./data-pipeline/data-preparation ./<component> pytest
# For data-mining-framework and strategy-evaluation the component's pyproject declares
#   [tool.uv.sources] invest-data = { workspace = true }
# so uv resolves invest-data through the workspace and installs it EDITABLE from the source tree
# (site-packages/_editable_impl_invest_data.pth; direct_url.json "editable": true), although the
# command named a plain directory install. The job therefore tests invest_data from the source
# tree, not as an installed package; a packaging error of the invest-data wheel (missing package
# data, a module left out of the build) would pass this job. The wheels job covers the built wheel.
# For data-pipeline/data-preparation alone the install is a regular one.
#
# Usage: ra_component_venv_installs_contract_package_editable.sh <main worktree> <component dir> <new venv dir> [<python>]
#   e.g. ... /path/main data-mining-framework /tmp/x/venv /usr/bin/python3.11
# Exit 1 = invest-data is installed editable from the source tree (the finding is present); 0 = a regular install.
set -u
M=$1; COMP=$2; V=$3; PY=${4:-/usr/bin/python3.11}
rm -rf "$V"
( cd "$M" && uv venv --python "$PY" "$V" >/dev/null 2>&1 && uv pip install --python "$V" ./data-pipeline/data-preparation "./$COMP" pytest >/dev/null 2>&1 ) || { echo "install failed"; exit 2; }
SP=$(ls -d "$V"/lib/python*/site-packages | head -1)
echo "site-packages: $SP"
ls "$SP" | grep -i 'editable\|invest' | sed 's/^/  /'
DU=$(ls -d "$SP"/invest_data-*.dist-info 2>/dev/null | head -1)/direct_url.json
echo "invest_data direct_url.json: $(cat "$DU" 2>/dev/null)"
"$V/bin/python" -c "import invest_data, sys; print('invest_data.__file__:', invest_data.__file__); sys.exit(0 if invest_data.__file__.startswith(sys.argv[1]) else 1)" "$V"; in_env=$?
if grep -q '"editable": *true' "$DU" 2>/dev/null || [ -e "$SP/_editable_impl_invest_data.pth" ] || [ $in_env -ne 0 ]; then
  echo "FAIL: invest-data is installed editable from the source tree in the $COMP component venv"
  exit 1
fi
echo "PASS: invest-data is a regular install inside the venv"
exit 0
