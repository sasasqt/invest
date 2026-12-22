"""Synthetic reference for optional mining input provenance, without product imports."""

import json


OMITTED = "omitted"
HASHLESS = "hashless bundle"
MATCH = "verified content A"
OTHER = "verified content B"
WIRE = {OMITTED: None, HASHLESS: None, MATCH: "A", OTHER: "B"}
ORIGINS = {value: {case for case in WIRE if WIRE[case] == value} for value in WIRE.values()}
INPUTS = ("universe", "fundamentals")
ORIGIN_BY_ROUTE = {
    "from-search": "search",
    "search-factor plus confirmation": "search",
    "fixed-factor plus confirmation": "fixed confirm",
}


def input_record(name, scenario):
    states = dict.fromkeys(INPUTS, OMITTED)
    states[name] = scenario
    return {f"{name}_sha256": WIRE[case] for name, case in states.items()}


def fingerprint_input(producer, record):
    # Identical complete serialized identities necessarily receive identical experiment IDs.
    return json.dumps({"fixed_context_for_this_producer": producer, **record}, sort_keys=True)


def observed_gate(record, name, candidate):
    if candidate == HASHLESS:
        return "unverifiable supplied bundle"
    if name not in record:
        return "unrecorded input"
    return "attach" if record[name] == WIRE[candidate] else "input mismatch"


def required_gate(record, name, candidate):
    # Independently derived contract: every case consistent with the saved evidence
    # must identify the same scoring input. An unversioned null alone cannot do this.
    return (
        name in record
        and candidate != HASHLESS
        and ORIGINS[record[name]] == {candidate}
    )


def modeled_output(record, name, candidate):
    result = observed_gate(record, name, candidate)
    return ["report with evidence"] if result == "attach" else []


def use_after_prior(same_serialization, earlier_family):
    # All modeled test windows share dates and have disjoint development and confirmation.
    if same_serialization:
        return "exploratory (repeat)"
    if earlier_family:
        return "exploratory (overlap)"
    return "confirmatory (no earlier confirmation observed)"


def check():
    for route, producer in ORIGIN_BY_ROUTE.items():
        for option in INPUTS:
            name = f"{option}_sha256"
            omitted = input_record(option, OMITTED)
            hashless = input_record(option, HASHLESS)
            hashed = input_record(option, MATCH)
            unrecorded = {key: value for key, value in hashless.items() if key != name}
            tied = fingerprint_input(producer, omitted) == fingerprint_input(producer, hashless)
            assert tied
            assert fingerprint_input(producer, omitted) != fingerprint_input(producer, hashed)
            assert observed_gate(hashless, name, OMITTED) == "attach"
            assert observed_gate(omitted, name, OMITTED) == "attach"
            assert not required_gate(hashless, name, OMITTED)
            assert not required_gate(omitted, name, OMITTED)
            assert observed_gate(hashless, name, HASHLESS) == "unverifiable supplied bundle"
            assert observed_gate(unrecorded, name, OMITTED) == "unrecorded input"
            assert observed_gate(hashed, name, OMITTED) == "input mismatch"
            assert observed_gate(hashed, name, OTHER) == "input mismatch"
            assert observed_gate(hashless, name, MATCH) == "input mismatch"
            assert observed_gate(hashed, name, MATCH) == "attach"
            assert required_gate(hashed, name, MATCH)
            assert modeled_output(unrecorded, name, OMITTED) == []
            assert modeled_output(hashed, name, HASHLESS) == []
            assert modeled_output(hashless, name, OMITTED) == ["report with evidence"]
            print(f"{route} / {option}: same fingerprint input, omission attaches, controls pass")

    prices = {f"name{n}": (10, 10 + n) for n in range(1, 7)}
    members = tuple(prices)[:-1]
    tested = {name: prices[name][1] / prices[name][0] for name in members}
    exported = {name: close / open_ for name, (open_, close) in prices.items()}
    assert set(exported) - set(tested) == {"name6"}
    assert {name: exported[name] for name in members} == tested
    assert use_after_prior(True, True) == "exploratory (repeat)"
    assert use_after_prior(False, True) == "exploratory (overlap)"
    assert use_after_prior(True, False) == "exploratory (repeat)"
    assert use_after_prior(False, False) == "confirmatory (no earlier confirmation observed)"
    print("Universe sample: name6 was excluded from testing and receives a score on omission")
    print("Ledger: equal IDs explain repeat; distinct IDs preserve consumed-window overlap")


if __name__ == "__main__":
    check()
