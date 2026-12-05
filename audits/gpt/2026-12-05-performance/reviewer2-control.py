"""Standalone value checks for static findings. No project imports or execution."""

from decimal import Decimal
from hashlib import sha256
import gzip
import io
import json
import zlib


def same(got, expected):
    assert got == expected, (got, expected)


def canonical_json_float(payload):
    return json.dumps(json.loads(payload), sort_keys=True)


def root_replacement(value, root):
    return value.replace(root, "$RUN")


left = "/work/workflow-cases/S-0"
right = "/work/workflow-cases/S-1"
local_a, local_b = left + "/ledger.jsonl", right + "/ledger.jsonl"
# Oracle: compare relative paths only when their parent is the exact current root.
same(root_replacement(local_a, left), root_replacement(local_b, right))
same(root_replacement(local_a, left) == root_replacement(right + "/other.jsonl", right), False)
foreign_a, foreign_b = left + "0/ledger.jsonl", right + "0/ledger.jsonl"
same(foreign_a == foreign_b, False)
same(root_replacement(foreign_a, left), root_replacement(foreign_b, right))
same(local_a == "$RUN/ledger.jsonl", False)
same(root_replacement(local_a, left), root_replacement("$RUN/ledger.jsonl", right))
same(root_replacement(foreign_a, left) == root_replacement(foreign_a, right), False)
print("roots: relocation and changed child behave as expected; sibling prefix, stable external path and literal marker controls expose collisions or mismatch")


def stream_decode(data):
    with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
        return stream.read()


compressed_empty = gzip.compress(b"", mtime=0)
compressed_table = gzip.compress(b"portfolio,status\nquantile_1,ok\n", mtime=0)
same(bool(compressed_empty), True)
same(stream_decode(compressed_empty), b"")
same(stream_decode(b""), b"")
same(sha256(stream_decode(compressed_empty)).hexdigest(), sha256(stream_decode(b"")).hexdigest())
same(zlib.decompress(compressed_empty, wbits=31), b"")
for payload in (b"", compressed_table[:-2]):
    try:
        zlib.decompress(payload, wbits=31)
    except zlib.error:
        pass
    else:
        raise AssertionError("missing/incomplete gzip member accepted by strict reader")
try:
    stream_decode(compressed_table[:-2])
except EOFError:
    pass
else:
    raise AssertionError("truncated nonempty control passed")
same(stream_decode(compressed_table), b"portfolio,status\nquantile_1,ok\n")
print("gzip: no member and valid empty member both decode to empty and hash equally; strict member check rejects no member, valid table passes and truncated table fails")


numeric_a = '{"return":0.100000000000000005}'
numeric_b = '{"return":0.100000000000000006}'
same(json.loads(numeric_a, parse_float=Decimal) == json.loads(numeric_b, parse_float=Decimal), False)
same(canonical_json_float(numeric_a), canonical_json_float(numeric_b))
same(canonical_json_float('{"return":0.1}') == canonical_json_float('{"return":0.10000000000000002}'), False)
same(canonical_json_float('{"return":1e309}'), canonical_json_float('{"return":2e309}'))
print("JSON numeric: exact decimal oracle disagrees with float parser on close and overflowing lexemes; distinct native floats stay distinct")


rows = [
    {"recorded_at": "later", "experiment_id": "e_1", "confirmation_use": "confirmatory", "n_proposals": 20},
    {"recorded_at": "earlier", "experiment_id": "e_2", "confirmation_use": "exploratory", "n_proposals": 21},
]
cleaned_rows = [{key: value for key, value in row.items() if key != "recorded_at"} for row in rows]
same(json.dumps(cleaned_rows, sort_keys=True) == json.dumps(cleaned_rows[::-1], sort_keys=True), False)
print("JSONL order: ordinary distinct ledger rows remain ordered after dropping a wall-clock field")
