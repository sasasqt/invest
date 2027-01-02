"""Standard-library demonstration of JSON object ambiguity.

This audit-only script uses string fixtures. It does not import the product,
call the benchmark gate, generate market data or read a persisted ledger.
"""
import json
from hashlib import sha256


class AmbiguousObject(ValueError):
    """The same decoded member name occurred twice in one object."""


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AmbiguousObject(key)
        result[key] = value
    return result


def normalized_rows(payload, line_records, parser):
    rows = (
        [parser(line) for line in payload.split("\n") if line.strip()]
        if line_records
        else parser(payload)
    )
    return rows


def semantic_digest(value):
    # Model the format's object-order normalization. Timestamp examples use
    # only recorded_at, the declared volatile key relevant to these fixtures.
    def discard_timestamp(item):
        if isinstance(item, dict):
            return {
                name: discard_timestamp(value)
                for name, value in item.items()
                if name != "recorded_at"
            }
        if isinstance(item, list):
            return [discard_timestamp(value) for value in item]
        return item

    normalized = json.dumps(discard_timestamp(value), sort_keys=True).encode("utf-8")
    return sha256(normalized).hexdigest()


def strict_loads(text):
    return json.loads(text, object_pairs_hook=unique_object)


def classify(payload, lines, parser):
    try:
        return semantic_digest(normalized_rows(payload, lines, parser))
    except AmbiguousObject as exc:
        return f"duplicate-object-member:{exc}"


def main():
    clean = '{"stats":{"n_trials":27},"verdict":"inconclusive"}'
    ledger = '{"experiment_id":"synthetic-A","n_proposals":27,"recorded_at":"first"}\n'
    fixture_cases = [
        ("json_duplicate_nested_member", False, clean,
         '{"stats":{"n_trials":1,"n_trials":27},"verdict":"inconclusive"}'),
        ("json_duplicate_escaped_alias", False, clean,
         r'{"stats":{"n_trials":1,"\u006e_trials":27},"verdict":"inconclusive"}'),
        ("json_valid_member_change", False, clean,
         '{"stats":{"n_trials":1},"verdict":"inconclusive"}'),
        ("json_valid_member_reorder", False, clean,
         '{"verdict":"inconclusive","stats":{"n_trials":27}}'),
        ("jsonl_duplicate_substantive_member", True, ledger,
         '{"experiment_id":"synthetic-A","n_proposals":1,"n_proposals":27,"recorded_at":"first"}\n'),
        ("jsonl_valid_substantive_change", True, ledger,
         '{"experiment_id":"synthetic-A","n_proposals":1,"recorded_at":"first"}\n'),
        ("jsonl_valid_volatile_change", True, ledger, ledger.replace("first", "later")),
        ("jsonl_valid_record_reorder", True, ledger + ledger.replace("synthetic-A", "synthetic-B"),
         ledger.replace("synthetic-A", "synthetic-B") + ledger),
        ("json_per_object_same_name_valid", False,
         '{"a":{"n_trials":1},"b":{"n_trials":27}}',
         '{"b":{"n_trials":27},"a":{"n_trials":1}}'),
    ]
    outputs = {}
    for name, lines, expected, actual in fixture_cases:
        model_before = classify(expected, lines, json.loads)
        model_after = classify(actual, lines, json.loads)
        strict_before = classify(expected, lines, strict_loads)
        strict_after = classify(actual, lines, strict_loads)
        outputs[name] = dict(
            format="jsonl" if lines else "json",
            reference=expected, observed=actual,
            default_equal=model_before == model_after,
            strict_equal=strict_before == strict_after,
            strict_error=strict_after if strict_after.startswith("duplicate-object-member:") else None,
        )
    for name, result in outputs.items():
        if "duplicate" in name:
            assert result["default_equal"] and result["strict_error"]
        elif "substantive_change" in name or "member_change" in name or "record_reorder" in name:
            assert not result["default_equal"] and not result["strict_equal"]
        else:
            assert result["default_equal"] and result["strict_equal"]
    print(json.dumps({
        "scope": "standalone Linux Python stdlib approximation of the observed parser and canonical ordering; no runner invocation",
        "cases": outputs,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
