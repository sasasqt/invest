"""Cross-check of GA-2026-11-28-1 (GPT audit 2026-11-28, low/P3): "Matching nonstandard
nonfinite JSON/JSONL can pass benchmark equality" in audits/gpt/runner/runner_workload.py
semantic_manifest (json.loads without parse_constant accepts NaN/Infinity literals).

Own control, standard library only, plus the product's reader for comparison:
  1. json.loads("NaN") and json.loads("[Infinity]") are accepted by the standard library;
     json.dumps(..., allow_nan=False) refuses them (the runner's output_collection.parse_summary
     uses exactly that guard, the runner_workload comparator does not).
  2. The product's bundle reader (invest_data.bundle.read_manifest, parse_constant=_refuse_json_constant)
     refuses a manifest holding NaN with a BundleError.
  3. runner_workload.semantic_manifest on a folder with two JSON files that differ only in a
     NaN literal vs a number: do the two manifests compare equal, and is a NaN accepted at all?

usage: python -I ga_2026_11_28_1_nonfinite_json_control.py <main worktree> <tmp dir>
exit 0 = the GPT mechanism is reproduced (1 and 3 accept, 2 refuses); exit 2 = runner import failed;
exit 1 = the mechanism is not reproduced."""

import importlib.util
import json
import math
import shutil
import sys
from pathlib import Path

worktree, tmp = Path(sys.argv[1]), Path(sys.argv[2])
tmp.mkdir(parents=True, exist_ok=True)
ok = True

# 1. standard library
a = json.loads("NaN")
b = json.loads("[Infinity, -Infinity]")
print("1. stdlib json.loads accepts NaN:", isinstance(a, float) and math.isnan(a), "; Infinity:", b == [math.inf, -math.inf])
try:
    json.dumps({"x": a}, allow_nan=False)
    print("   json.dumps(allow_nan=False) ACCEPTED NaN (unexpected)"); ok = False
except ValueError as exc:
    print("   json.dumps(allow_nan=False) refuses:", exc)

# 2. the product's manifest reader
sys.path.insert(0, str(worktree / "data-pipeline" / "data-preparation" / "src"))
from invest_data.bundle import BundleError, read_manifest  # noqa: E402

bad = tmp / "bundle"
bad.mkdir(exist_ok=True)
(bad / "manifest.json").write_text('{"contract_version": 1, "dataset_id": "d", "storage": {"format": "csv", "path": "data/data.csv"}, "row_count": 0, "columns": [], "metadata": {"x": NaN}}', encoding="utf-8")
try:
    read_manifest(bad)
    print("2. product read_manifest ACCEPTED a NaN manifest (unexpected)"); ok = False
except BundleError as exc:
    print("2. product read_manifest refuses:", exc)

# 3. the GPT runner's comparator
spec = importlib.util.spec_from_file_location("runner_workload", worktree / "audits" / "gpt" / "runner" / "runner_workload.py")
try:
    sys.path.insert(0, str(worktree / "audits" / "gpt" / "runner"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
except Exception as exc:  # the runner may need Docker-side modules
    print("3. runner_workload import failed:", type(exc).__name__, exc)
    sys.exit(2)
left, right = tmp / "left", tmp / "right"
for d in (left, right):
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir()
    # semantic_manifest needs at least one record and one non-empty .png figure (runner_workload.py:135-136)
    (d / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
(left / "a.json").write_text('{"metric": NaN}', encoding="utf-8")
(right / "a.json").write_text('{"metric": NaN}', encoding="utf-8")
(left / "b.jsonl").write_text('{"v": Infinity}\n', encoding="utf-8")
(right / "b.jsonl").write_text('{"v": Infinity}\n', encoding="utf-8")
try:
    ml, mr = mod.semantic_manifest(left), mod.semantic_manifest(right)
    print("3. runner semantic_manifest accepts NaN/Infinity; left == right:", ml == mr)
    (right / "a.json").write_text('{"metric": 1.0}', encoding="utf-8")
    mr2 = mod.semantic_manifest(right)
    print("   NaN vs 1.0 compare equal (would hide a difference):", ml == mr2)
except ValueError as exc:
    print("3. runner semantic_manifest refuses nonfinite JSON:", exc, "(mechanism NOT reproduced)"); ok = False
print("verdict:", "GA-2026-11-28-1 mechanism reproduced; the product's own readers refuse the same input" if ok else "not reproduced")
sys.exit(0 if ok else 1)
