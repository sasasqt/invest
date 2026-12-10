"""Audit-only model of metadata read/copy ordering. No invest imports."""
import gzip
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode(value))


def replace(path, value):
    tmp = path.with_suffix(".replacement")
    save(tmp, value)
    tmp.replace(path)


def load(path):
    return json.loads(path.read_bytes())


def trial(case):
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        src, stage = base / "out", base / "stage"
        before = {"code_revision": "a" * 40, "code_dirty": False,
                  "market_dataset": {"id": "synthetic", "sha256": "1" * 64}}
        save(src / "manifest.json", before)
        save(src / "verdict.json", {"portfolio": {"status": "inconclusive"}})
        save(src / "snapshot.json", {"request": {"start": "2024-01-02", "end": "2024-01-03"}})
        checked = load(src / "manifest.json")
        snapshot_for_summary = load(src / "snapshot.json")
        assert checked["code_dirty"] is False
        stage.mkdir()
        if case == "manifest_changed_after_check":
            replace(src / "manifest.json", {**before, "code_dirty": True})
        if case == "snapshot_changed_after_read":
            replace(src / "snapshot.json", {"request": {"start": "2024-01-04", "end": "2024-01-05"}})
        for file in ("manifest.json", "verdict.json", "snapshot.json"):
            shutil.copyfile(src / file, stage / file)
        if case == "verdict_changed_after_copy":
            replace(src / "verdict.json", {"portfolio": {"status": "rejected"}})
        snapshot_matches = snapshot_for_summary == load(stage / "snapshot.json")
        verdict_matches = load(src / "verdict.json") == load(stage / "verdict.json")
        staged_manifest_is_clean = load(stage / "manifest.json")["code_dirty"] is False
        return dict(snapshot_matches=snapshot_matches, verdict_matches=verdict_matches,
                    staged_manifest_is_clean=staged_manifest_is_clean)


expected = {
    "stable_source": (True, True, True),
    "manifest_changed_after_check": (True, True, False),
    "snapshot_changed_after_read": (False, True, True),
    "verdict_changed_after_copy": (True, False, True),
}
outputs = {}
for name, want in expected.items():
    first = trial(name)
    second = trial(name)
    assert first == second and tuple(first.values()) == want
    outputs[name] = first
# The known-good compressed route writes already-captured bytes and hashes those same bytes.
table_before, table_after = b"date,value\n2024-01-02,1\n", b"date,value\n2024-01-02,2\n"
stored = gzip.compress(table_before, mtime=0)
assert gzip.decompress(stored) == table_before != table_after
print(json.dumps({"source_order_model": outputs, "repeats_per_case": 2,
                  "compressed_control_uncompressed_sha256": hashlib.sha256(table_before).hexdigest(),
                  "product_executed": False}, indent=2, sort_keys=True))
