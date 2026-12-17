"""Standalone gzip and relative-path model. Imports and executes no product code."""

import gzip
import hashlib
import random
from pathlib import PurePosixPath

CAP = 1_000_000
REPORTS = (
    PurePosixPath("eval/report.md"),
    PurePosixPath("quantiles/report.md"),
)
SMALL_REPORT = b"# Fabricated report\n"
AT_CAP = b"# " + b"x" * (CAP - 2)
OVER_CAP = AT_CAP + b"\n"


def model(overrides):
    input_files = dict.fromkeys(REPORTS, SMALL_REPORT)
    input_files.update(overrides)
    paths = {}
    recovery = {}
    for path, data in input_files.items():
        if len(data) <= CAP:
            paths[path] = data
            continue
        zipped = gzip.compress(data, compresslevel=9, mtime=0)
        if len(zipped) > CAP:
            return None
        paths[path.with_suffix(".md.gz")] = zipped
        recovery[path] = (len(data), hashlib.sha256(data).hexdigest())
    return paths, recovery


plain, plain_recovery = model({REPORTS[0]: AT_CAP})
assert set(REPORTS) == set(plain) and not plain_recovery
print("exact-cap report and small sibling: both relative paths resolve")
for affected in [(0,), (1,), (0, 1)]:
    paths, recovery = model({REPORTS[index]: OVER_CAP for index in affected})
    missing = [report for report in REPORTS if report not in paths]
    assert missing == [REPORTS[index] for index in affected]
    for report in missing:
        compressed = paths[report.with_suffix(".md.gz")]
        recovered = gzip.decompress(compressed)
        assert recovered == OVER_CAP
        assert (len(recovered), hashlib.sha256(recovered).hexdigest()) == recovery[report]
    print("relative target missing:", ", ".join(map(str, missing)), "| exact recovery verified")

assert model({REPORTS[0]: random.Random(17).randbytes(CAP + 1)}) is None
print("still over cap after gzip: refusal model produces no archive")
