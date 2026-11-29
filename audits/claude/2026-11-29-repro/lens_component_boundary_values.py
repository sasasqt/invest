"""Exploration lens "types at component boundaries" (repo audit 2026-11-29): payloads one
component publishes and another reads, fed values outside their closed sets or types, through
the CLIs. #59 (the only commit since the last audit) added Literal aliases for twelve closed
sets; a Literal constrains type-checked callers only, so each reader must still validate.

Cases (each edits a copy of a signals bundle's manifest.json, or a config or delistings file,
then runs `invest-eval run`):
  S1 factor_evidence.status = "maybe"              S2 factor_evidence.confirmation_use = "maybe"
  S3 factor_evidence.source = "guess"              S4 n_trials = "20" (string)
  S5 n_trials = 2.0 (float)                        S6 factor_evidence.family_size = "7"
  S7 factor_evidence without family_size           S8 horizon_days = true (boolean)
  S9 status "confirmation_passed" with test_outcome "rejected" (contradiction)
  S10 metadata.available_at = "decision_date_open"
  C1 config.json with an unknown key               C2 config.json execution.delay = "1"
  D1 delistings JSON with settlement_price "12"    D2 delistings event with an extra key
  M1 market manifest storage.format = "json"       M2 market column type "integer"
Expected (DATA_CONTRACT.md:47, README): every case is refused before any output is written,
with a message (SystemExit text), never a traceback, and never accepted.

usage: python -I lens_component_boundary_values.py <market bundle> <signals bundle with factor_evidence> <config.json> <bin dir> <tmp dir>
exit 0 = every case refused with a message; 1 = a case was accepted or ended in a traceback."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

market, signals, config, bindir, tmp = (Path(a) for a in sys.argv[1:6])
tmp.mkdir(parents=True, exist_ok=True)
base_cfg = json.loads(config.read_text(encoding="utf-8"))


def edit_manifest(src: Path, dst: Path, fn) -> Path:
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    m = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
    fn(m)
    (dst / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    return dst


def run(case: str, data: Path, sig: Path, cfg_path: Path, extra: list[str]) -> str:
    out = tmp / f"out-{case}"
    shutil.rmtree(out, ignore_errors=True)
    p = subprocess.run([str(bindir / "invest-eval"), "run", "--data", str(data), "--signals", str(sig),
                        "--config", str(cfg_path), "--out", str(out), *extra], capture_output=True, text=True, timeout=600)
    err = p.stderr.strip().splitlines()
    last = err[-1][:160] if err else ""
    if p.returncode == 0:
        kind = "ACCEPTED"
    elif "Traceback" in p.stderr:
        kind = "TRACEBACK"
    else:
        kind = "refused"
    written = out.exists()
    print(f"{case:>4} {kind:>9} rc={p.returncode} out-written={written} :: {last}")
    return kind


def set_ev(key, value):
    def f(m):
        m["metadata"]["factor_evidence"][key] = value
    return f


def set_meta(key, value):
    def f(m):
        m["metadata"][key] = value
    return f


def drop_ev(key):
    def f(m):
        del m["metadata"]["factor_evidence"][key]
    return f


def contradiction(m):
    m["metadata"]["factor_evidence"]["status"] = "confirmation_passed"
    m["metadata"]["factor_evidence"]["test_outcome"] = "rejected"
    m["metadata"]["factor_evidence"]["confirmation_use"] = "confirmatory"


results = {}
sig_cases = {"S1": set_ev("status", "maybe"), "S2": set_ev("confirmation_use", "maybe"), "S3": set_ev("source", "guess"),
             "S4": set_meta("n_trials", "20"), "S5": set_meta("n_trials", 2.0), "S6": set_ev("family_size", "7"),
             "S7": drop_ev("family_size"), "S8": set_meta("horizon_days", True), "S9": contradiction,
             "S10": set_meta("available_at", "decision_date_open")}
ev = json.loads((signals / "manifest.json").read_text(encoding="utf-8"))["metadata"].get("factor_evidence")
print("signals bundle factor_evidence present:", ev is not None, "; status:", ev and ev.get("status"))
for case, fn in sig_cases.items():
    results[case] = run(case, market, edit_manifest(signals, tmp / f"sig-{case}", fn), config, [])
cfg1 = tmp / "cfg-C1.json"; cfg1.write_text(json.dumps({**base_cfg, "unknown_key": 1}), encoding="utf-8")
results["C1"] = run("C1", market, signals, cfg1, [])
cfg2 = tmp / "cfg-C2.json"; c2 = json.loads(json.dumps(base_cfg)); c2.setdefault("execution", {})["delay"] = "1"; cfg2.write_text(json.dumps(c2), encoding="utf-8")
results["C2"] = run("C2", market, signals, cfg2, [])
# a real instrument and a mid-sample session of this market, so the type and key checks (not the calendar check) decide
from invest_data.schemas import read_market_bars  # noqa: E402

_, bars = read_market_bars(market)
d_inst = sorted(bars["instrument"].unique())[0]
sessions = sorted(bars["date"].unique())
d_date = str(sessions[len(sessions) // 2])[:10]
print("delisting cases use", d_inst, d_date)
d1 = tmp / "del-D1.json"; d1.write_text(json.dumps([{"date": d_date, "instrument": d_inst, "settlement_price": "12"}]), encoding="utf-8")
results["D1"] = run("D1", market, signals, config, ["--delistings", str(d1)])
d2 = tmp / "del-D2.json"; d2.write_text(json.dumps([{"date": d_date, "instrument": d_inst, "settlement_price": 12.0, "note": "x"}]), encoding="utf-8")
results["D2"] = run("D2", market, signals, config, ["--delistings", str(d2)])


def fmt_json(m):
    m["storage"]["format"] = "json"


def col_integer(m):
    for c in m["columns"]:
        if c["name"] == "volume":
            c["type"] = "integer"


results["M1"] = run("M1", edit_manifest(market, tmp / "mkt-M1", fmt_json), signals, config, [])
results["M2"] = run("M2", edit_manifest(market, tmp / "mkt-M2", col_integer), signals, config, [])
bad = {k: v for k, v in results.items() if v != "refused"}
print("summary:", {k: results[k] for k in results})
print("PASS: every boundary case refused with a message" if not bad else f"FAIL: {bad}")
sys.exit(1 if bad else 0)
