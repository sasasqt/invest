"""Standard-library text transport control, with no repository imports or data."""

import io
import json


ASCII_FIRST = b'{"note":"prior","row":1}\n'
EXPECTED_SECOND = {"note": "Café →", "row": 2}
ESCAPED_SECOND = b'{"note":"Caf\\u00e9 \\u2192","row":2}'
RAW_SECOND = '{"note":"Café →","row":2}\n'.encode("utf-8")


def display_rows(data: bytes, encoding: str = "utf-8") -> list[dict]:
    with io.TextIOWrapper(io.BytesIO(data), encoding=encoding, newline=None) as text:
        return [json.loads(row) for row in text]


def emit(prefix: bytes, line_separator: str) -> bytes:
    data = io.BytesIO(prefix)
    data.seek(0, io.SEEK_END)
    with io.TextIOWrapper(data, encoding="utf-8", newline=line_separator) as text:
        line = json.dumps(EXPECTED_SECOND, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        text.write(line + "\n")
        text.flush()
        result = data.getvalue()
    return result


def main() -> None:
    plain_lf = emit(ASCII_FIRST, "\n")
    model_crlf = emit(ASCII_FIRST, "\r\n")
    preexisting_crlf = ASCII_FIRST.replace(b"\n", b"\r\n")
    guarded_over_legacy = emit(preexisting_crlf, "\n")
    no_write_same_bytes = plain_lf == plain_lf[:]
    preflight_rewritten_only = plain_lf.replace(b"\n", b"\r\n")
    assert plain_lf == ASCII_FIRST + ESCAPED_SECOND + b"\n"
    assert model_crlf == ASCII_FIRST + ESCAPED_SECOND + b"\r\n"
    assert guarded_over_legacy == preexisting_crlf + ESCAPED_SECOND + b"\n"
    assert display_rows(plain_lf) == display_rows(model_crlf) == display_rows(guarded_over_legacy)
    assert display_rows(plain_lf, "cp1252")[-1] == EXPECTED_SECOND
    assert display_rows(RAW_SECOND, "utf-8")[-1] == EXPECTED_SECOND
    assert display_rows(RAW_SECOND, "cp1252")[-1] != EXPECTED_SECOND
    assert preflight_rewritten_only != plain_lf and display_rows(preflight_rewritten_only) == display_rows(plain_lf)
    print(json.dumps({
        "scope": "audit-only text transport on Linux, explicit CRLF models the configured Windows separator; no product execution",
        "expected_native_contract_for_new_records": "UTF-8 transport and LF suffix",
        "new_LF_suffix_hex": plain_lf[-2:].hex(),
        "native_CRLF_policy_emulated_suffix_hex": model_crlf[-2:].hex(),
        "model_append_preserves_existing_prefix": model_crlf.startswith(ASCII_FIRST),
        "explicit_LF_append_preserves_legacy_CRLF_prefix": guarded_over_legacy.startswith(preexisting_crlf),
        "existing_CRLF_prefix_stays_CRLF_after_guarded_append": guarded_over_legacy.count(b"\r\n") == 1,
        "decoded_records_match_all_three_transports": True,
        "true_no_write_control_byte_equality": no_write_same_bytes,
        "newline_only_rewrite_matches_decoded_fields_but_fails_byte_equality": True,
        "current_JSON_ascii_escaping_survives_cp1252_in_reference": True,
        "externally_unescaped_UTF8_differs_if_decoded_cp1252": True,
        "encoding_limit": "The unescaped fixture is external to the default JSON serialization, so no workflow-caused encoding failure is asserted",
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
