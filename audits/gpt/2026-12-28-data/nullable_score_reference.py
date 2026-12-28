"""Audit-authored specification sketch for invented scores. No product modules."""
import json

SESSIONS = tuple(range(6))
MARKET = ("A", "B")
REFERENCE = ((0, "A", 2.0), (3, "B", 3.0))


def normalized_events(rows):
    """Project known market keys onto finite-score eligibility for hand controls."""
    if len({(day, name) for day, name, _ in rows}) != len(rows):
        return "duplicate key"
    if any(day not in SESSIONS or name not in MARKET for day, name, _ in rows):
        return "unknown key"
    return tuple((day, name, score) for day, name, score in rows if score is not None)


def materialize_case(label, rows, expected_projection, expected_due_fill):
    projection = normalized_events(rows)
    assert projection == expected_projection, label
    return dict(case=label, input=rows, finite_projection=projection,
                expected_due_and_next_open=expected_due_fill)


def main():
    absent = materialize_case("no row on due session", REFERENCE, REFERENCE, [[0, 1], [3, 4]])
    null = materialize_case("valid keyed null on due session", REFERENCE + ((2, "A", None),),
                            REFERENCE, [[0, 1], [3, 4]])
    assert absent["finite_projection"] == null["finite_projection"]

    scored = (*REFERENCE, (2, "B", 0.0))
    zero = materialize_case("finite zero on due session", scored, scored, [[0, 1], [2, 3]])
    mixed = materialize_case("same finite zero plus nullable name", scored + ((2, "A", None),),
                             scored, [[0, 1], [2, 3]])
    assert zero["finite_projection"] == mixed["finite_projection"]

    unknown = materialize_case("unknown name carrying only null", REFERENCE + ((2, "Z", None),),
                               "unknown key", None)
    off_session = materialize_case("off-calendar row carrying only null", REFERENCE + ((6, "A", None),),
                                   "unknown key", None)
    duplicate = materialize_case("duplicate valid key carrying null", REFERENCE + ((0, "A", None),),
                                 "duplicate key", None)
    all_null = materialize_case("no finite score in whole window", ((2, "A", None),), (), None)
    all_absent = materialize_case("no rows in window", (), (), None)
    payload = dict(
        scope="hand-specified projection and expected decision–next-open pairs, not fills; no bundle representation or product path executed",
        assumption="six sessions, warmed eligible bars, rebalance every two, delay zero, no separate settlement",
        cases=[absent, null, zero, mixed, unknown, off_session, duplicate, all_null, all_absent],
        search_date_control=dict(null_row_date=1, confirmation_start=2, retained_finite_rows=((3, "B", 3.0),),
                                 expected="present row refused before pivot; absent row has no early date"),
        identity_control="Keep separately valid bundle provenance and content digest; equality of score panels does not imply equality of input artifacts.")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
