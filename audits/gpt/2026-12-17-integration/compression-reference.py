"""Audit-only reference for archive path membership and gzip recovery."""
import gzip
import hashlib
import json
from pathlib import PurePosixPath


limit = 1_000_000
sample = b"# Synthetic report\n\n" + b"| synthetic | 0.000 |\n" * 50_000
assert len(sample) > limit
compressed = gzip.compress(sample, mtime=0)
assert len(compressed) <= limit
assert gzip.decompress(compressed) == sample
digest = hashlib.sha256(sample).hexdigest()
assert hashlib.sha256(gzip.decompress(compressed)).hexdigest() == digest
results = []
for logical in ("eval/report.md", "quantiles/report.md"):
    plain_control = {logical}
    storage = {logical + ".gz"}
    assert PurePosixPath(logical).suffix == ".md"
    assert logical in plain_control and logical not in storage
    assert logical + ".gz" in storage
    results.append({
        "readme_target": logical,
        "plain_control_target_exists": True,
        "compressed_case_target_exists": False,
        "removed": sorted(plain_control - storage),
        "added": sorted(storage - plain_control),
    })
print(json.dumps({
    "scope": "synthetic path membership and stdlib gzip only; no product execution",
    "bytes": len(sample),
    "stored_bytes": len(compressed),
    "decompressed_sha256": digest,
    "cases": results,
}, indent=2))
