"""Independent stdlib observations with invented evaluation and ledger records."""

import json
from collections import Counter


def decode(payload, observe_duplicates=False):
    repeats = []

    def observe(members):
        repeats.extend(name for name, count in Counter(name for name, _ in members).items() if count > 1)
        return dict(members)

    kwargs = {"object_pairs_hook": observe} if observe_duplicates else {}
    return json.loads(payload, **kwargs), repeats


def test_ambiguity(candidate, ordinary, repeated_name):
    default_value, _ = decode(candidate)
    ordinary_value, ordinary_repeats = decode(ordinary, observe_duplicates=True)
    candidate_value, candidate_repeats = decode(candidate, observe_duplicates=True)
    assert default_value == candidate_value == ordinary_value
    assert candidate_repeats == [repeated_name] and not ordinary_repeats
    assert json.dumps(default_value, sort_keys=True) == json.dumps(ordinary_value, sort_keys=True)


def main():
    test_ambiguity('{"family":"x","family":"y"}', '{"family":"y"}', 'family')
    stats = '{"uncertainty":[{"bootstrap":{"replicates":75}}],"status":"ok"}'
    test_ambiguity(
        '{"uncertainty":[{"bootstrap":{"replicates":50,"replicates":75}}],"status":"ok"}',
        stats,
        'replicates',
    )
    test_ambiguity(
        r'{"uncertainty":[{"bootstrap":{"replicates":50,"repli\u0063ates":75}}],"status":"ok"}',
        stats,
        'replicates',
    )
    assert decode(stats)[0] != decode(stats.replace('75', '50'))[0]
    assert decode(stats)[0] != decode(stats.replace('"ok"', '"invalid_input"'))[0]
    reordered = '{"status":"ok","uncertainty":[{"bootstrap":{"replicates":75}}]}'
    assert json.dumps(decode(stats)[0], sort_keys=True) == json.dumps(decode(reordered)[0], sort_keys=True)
    separate = '{"first":{"family":"x"},"second":{"family":"y"}}'
    assert not decode(separate, observe_duplicates=True)[1]
    print('JSON: direct, nested and escaped duplicate names disappear after decoding')
    print('Controls: valid numeric and status differences survive, key reordering agrees, and same name in separate objects remains valid')

    first = '{"experiment_id":"toy-A","family":["g","h"],"n_proposals":10}'
    second = first.replace('toy-A', 'toy-B')
    corrupt = first.replace('"n_proposals":10', '"n_proposals":8,"n_proposals":10')
    test_ambiguity(corrupt, first, 'n_proposals')
    one = [decode(first)[0], decode(second)[0]]
    same_after_decode = [decode(corrupt)[0], decode(second)[0]]
    assert one == same_after_decode
    assert one != [decode(first.replace(':10', ':8'))[0], decode(second)[0]]
    assert one != [decode(first.replace('["g","h"]', '["h","g"]'))[0], decode(second)[0]]
    assert one != [decode(second)[0], decode(first)[0]]
    print('JSONL record model: the duplicate vanishes while changed proposals, list order and row order remain distinct')


if __name__ == '__main__':
    main()
