"""Yahoo test-only adapter: offline, with fabricated Yahoo-format responses."""

import io
import json
import os
import urllib.error
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from invest_data import yahoo
from invest_data.cleaning import clean_bars
from invest_data.cli import main
from invest_data.schemas import publish_market_bars, read_market_bars
from invest_data.sources import SyntheticConfig, synthetic_market
from invest_data.testing import fake_chart, write_fake_snapshot
from invest_data.yahoo import (
    RetryPolicy,
    SourceError,
    chart_url,
    download_snapshot,
    fetch_symbol,
    load_snapshot,
    parse_chart,
    snapshot_range,
    yahoo_metadata,
)


def bars(n_instruments: int = 3, n_days: int = 40, seed: int = 3) -> pd.DataFrame:
    return synthetic_market(SyntheticConfig(n_instruments=n_instruments, n_days=n_days, seed=seed))


def http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))  # type: ignore[arg-type]


def test_chart_url_covers_inclusive_range():
    url = chart_url("BRK-B", "2024-01-02", "2024-01-05")
    assert "/chart/BRK-B?" in url
    assert "period1=1704153600" in url and "period2=1704499200" in url
    with pytest.raises(ValueError, match="precedes"):
        chart_url("X", "2024-01-05", "2024-01-01")


def test_parse_chart_uses_exchange_dates_and_keeps_nulls():
    src = bars(1, 5)
    src.loc[2, "close"] = np.nan
    raw = parse_chart(json.dumps(fake_chart(src, "SYN000", adj_factor=0.5)).encode(), "SYN000")
    assert raw["date"].tolist() == src["date"].tolist()
    assert raw["close"].isna().sum() == 1 and raw["adjclose"].isna().sum() == 1
    np.testing.assert_allclose(raw["adjclose"].dropna(), src["close"].dropna() * 0.5)


@pytest.mark.parametrize(
    "payload, match",
    [
        ({"chart": {"result": None, "error": {"code": "Not Found"}}}, "source error"),
        ({"nope": 1}, "no 'chart'"),
        ({"chart": {"result": [], "error": None}}, "exactly one"),
    ],
)
def test_parse_chart_rejects_bad_responses(payload, match):
    with pytest.raises(SourceError, match=match):
        parse_chart(payload, "X")


def test_parse_chart_rejects_misaligned_arrays():
    payload = fake_chart(bars(1, 5), "X")
    payload["chart"]["result"][0]["indicators"]["quote"][0]["open"].pop()
    with pytest.raises(SourceError, match="open has 4 values"):
        parse_chart(payload, "X")


def test_fetch_retries_transient_errors_with_bounded_backoff():
    body = json.dumps(fake_chart(bars(1, 5), "X")).encode()
    calls, sleeps = [], []
    outcomes = [http_error(429), urllib.error.URLError("reset"), TimeoutError("slow"), body]

    def fetcher(url, timeout):
        calls.append(timeout)
        out = outcomes[len(calls) - 1]
        if isinstance(out, Exception):
            raise out
        return out

    got = fetch_symbol(
        "X",
        "2020-01-01",
        "2020-02-01",
        fetcher=fetcher,
        timeout=3.0,
        retry=RetryPolicy(attempts=4, backoff_seconds=1, max_backoff_seconds=3),
        sleep=sleeps.append,
    )
    assert got == body and calls == [3.0] * 4 and sleeps == [1, 2, 3]


def test_fetch_gives_up_after_attempts_and_does_not_retry_permanent_errors():
    sleeps: list[float] = []

    def always(code):
        def fetcher(url, timeout):
            always.calls += 1  # type: ignore[attr-defined]
            raise http_error(code)

        return fetcher

    always.calls = 0  # type: ignore[attr-defined]
    with pytest.raises(SourceError, match="after 3 attempts"):
        fetch_symbol(
            "X",
            "2020-01-01",
            "2020-02-01",
            fetcher=always(503),
            retry=RetryPolicy(attempts=3),
            sleep=sleeps.append,
        )
    assert always.calls == 3 and len(sleeps) == 2  # type: ignore[attr-defined]
    always.calls = 0  # type: ignore[attr-defined]
    with pytest.raises(SourceError, match="HTTP 404"):
        fetch_symbol("X", "2020-01-01", "2020-02-01", fetcher=always(404), sleep=sleeps.append)
    assert always.calls == 1  # type: ignore[attr-defined]
    with pytest.raises(SourceError, match="not JSON"):
        fetch_symbol("X", "2020-01-01", "2020-02-01", fetcher=lambda u, t: b"<html>")


def test_download_records_failures_and_is_immutable(tmp_path):
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()

    def fetcher(url, timeout):
        if "/chart/BAD" in url:
            raise http_error(404)
        return good

    snap = download_snapshot(
        ["AAA", "BAD", "AAA"],
        "2020-01-01",
        "2020-02-01",
        tmp_path / "s",
        fetcher=fetcher,
        sleep=lambda s: None,
    )
    assert list(snap["files"]) == ["AAA"] and "HTTP 404" in snap["failures"]["BAD"]
    assert snap["request"]["symbols"] == ["AAA", "BAD"] and snap["test_only"] is True
    assert (tmp_path / "s" / "raw" / "AAA.json").read_bytes() == good
    with pytest.raises(FileExistsError):
        download_snapshot(["AAA"], "2020-01-01", "2020-02-01", tmp_path / "s", fetcher=fetcher)


def test_competing_download_cannot_publish_or_overwrite(tmp_path):
    root = tmp_path / "s"
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()
    attempted = []

    def fetcher(url, timeout):
        assert root.is_dir() and not list(root.iterdir())  # reserved, not partially published
        with pytest.raises(FileExistsError):
            download_snapshot(
                ["AAA"],
                "2020-01-01",
                "2020-02-01",
                root,
                fetcher=lambda u, t: pytest.fail("competing writer made a request"),
            )
        attempted.append(True)
        return good

    download_snapshot(["AAA"], "2020-01-01", "2020-02-01", root, fetcher=fetcher)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert attempted == [True]
    with pytest.raises(FileExistsError):
        download_snapshot(["AAA"], "2020-01-01", "2020-02-01", root, fetcher=fetcher)
    assert before == {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def windows_rename(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows' rename rules on any CI host: no rename or replace onto an existing folder.

    Windows itself enforces them in the Windows CI job; elsewhere stand-ins do.
    """
    rename, replace = os.rename, os.replace

    def rename_without_replacement(
        src: str | os.PathLike[str], dst: str | os.PathLike[str]
    ) -> None:
        if os.path.lexists(dst):
            raise FileExistsError(f"{dst}: Windows rename refuses an existing destination")
        rename(src, dst)

    def replace_no_folder(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        if os.path.isdir(dst):
            raise PermissionError(f"{dst}: Windows cannot replace a folder")
        replace(src, dst)

    monkeypatch.setattr(yahoo, "_RENAME_REFUSES_EXISTING_TARGET", True)
    if os.name != "nt":
        monkeypatch.setattr(os, "rename", rename_without_replacement)
        monkeypatch.setattr(os, "replace", replace_no_folder)


def test_download_publishes_with_windows_rename_rules(tmp_path: Path, windows_rename: None) -> None:
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()
    manifest = download_snapshot(
        ["AAA"], "2020-01-01", "2020-02-01", tmp_path / "s", fetcher=lambda u, t: good
    )
    assert json.loads((tmp_path / "s" / "snapshot.json").read_bytes()) == manifest
    assert (tmp_path / "s" / manifest["files"]["AAA"]["path"]).read_bytes() == good
    assert [p.name for p in tmp_path.iterdir()] == ["s"]  # no staging folder left


def test_windows_publication_leaves_a_competing_reservation_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_rename: None
) -> None:
    # Another writer reserves the path between giving up the reservation and the rename.
    root = tmp_path / "s"
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()
    rename: Callable[[str | os.PathLike[str], str | os.PathLike[str]], None] = os.rename

    def competitor_first(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        Path(dst).mkdir()
        rename(src, dst)

    monkeypatch.setattr(os, "rename", competitor_first)
    with pytest.raises(FileExistsError):
        download_snapshot(["AAA"], "2020-01-01", "2020-02-01", root, fetcher=lambda u, t: good)
    assert root.is_dir() and not list(root.iterdir())  # the competitor's reservation stays
    assert [p.name for p in tmp_path.iterdir()] == ["s"]


@pytest.mark.parametrize("winner", ["first", "second"])
def test_windows_publishes_the_first_completed_rename_of_two_writers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_rename: None, winner: str
) -> None:
    # The first writer gives its reservation up. Before it renames, a second one reserves
    # the path, downloads and gives its reservation up too. Either rename can now complete
    # first; that one publishes, and the other fails without touching the snapshot.
    root = tmp_path / "s"
    payloads = {
        name: json.dumps(fake_chart(bars(1, days), "AAA")).encode()
        for name, days in (("first", 5), ("second", 6))
    }
    rename: Callable[[str | os.PathLike[str], str | os.PathLike[str]], None] = os.rename
    waiting: list[str | os.PathLike[str]] = []

    def download(name: str) -> None:
        download_snapshot(
            ["AAA"], "2020-01-01", "2020-02-01", root, fetcher=lambda u, t: payloads[name]
        )

    def rename_when_both_wait(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        assert not os.path.lexists(dst)  # no reservation is left
        waiting.append(src)
        if len(waiting) == 2:  # the second writer, called from the first one's rename below
            if winner == "first":
                rename(waiting[0], dst)
            rename(src, dst)
        elif winner == "first":
            with pytest.raises(FileExistsError):
                download("second")  # completes this writer's rename before its own
        else:
            download("second")
            rename(src, dst)

    monkeypatch.setattr(os, "rename", rename_when_both_wait)
    if winner == "first":
        download("first")
    else:
        with pytest.raises(FileExistsError):
            download("first")
    assert len(waiting) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["s"]  # one snapshot, no staging folder
    (entry,) = json.loads((root / "snapshot.json").read_bytes())["files"].values()
    assert (root / entry["path"]).read_bytes() == payloads[winner]
    assert len(list(root.iterdir())) == 2


def test_a_failed_reservation_removal_does_not_hide_the_first_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_rename: None
) -> None:
    # Explorer open inside the empty reservation can stop its removal on Windows. The caller
    # sees that error, not a second one from the cleanup's own attempt to remove it.
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()
    calls: list[Path] = []

    def held_rmdir(self: Path) -> None:
        calls.append(self)
        raise PermissionError(f"in use, attempt {len(calls)}")

    monkeypatch.setattr(Path, "rmdir", held_rmdir)
    with pytest.raises(PermissionError) as raised:
        download_snapshot(
            ["AAA"], "2020-01-01", "2020-02-01", tmp_path / "s", fetcher=lambda u, t: good
        )
    assert str(raised.value) == "in use, attempt 1"
    assert calls == [tmp_path / "s", tmp_path / "s"]  # the cleanup tried once more


def test_windows_publishes_when_the_reservation_was_removed_meanwhile(
    tmp_path: Path, windows_rename: None
) -> None:
    # Someone removes the empty reservation during the fetch. The path is free, so the
    # download publishes, as POSIX's replace does, and nothing is treated as still ours.
    root = tmp_path / "s"
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()

    def fetch_after_removal(url: str, timeout: float) -> bytes:
        root.rmdir()
        return good

    manifest = download_snapshot(
        ["AAA"], "2020-01-01", "2020-02-01", root, fetcher=fetch_after_removal
    )
    assert json.loads((root / "snapshot.json").read_bytes()) == manifest
    assert [p.name for p in tmp_path.iterdir()] == ["s"]


def test_an_interrupt_after_the_reservation_removal_leaves_a_new_reservation_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_rename: None
) -> None:
    # Ctrl+C right after the reservation is removed, before the rename, and another
    # writer reserves the path while this one cleans up. The cleanup must not remove the
    # other writer's folder, and the KeyboardInterrupt still gets through.
    root = tmp_path / "s"
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()
    rmdir = Path.rmdir
    interrupted = False

    def rmdir_then_interrupt(self: Path) -> None:
        nonlocal interrupted
        rmdir(self)
        if self == root and not interrupted:
            interrupted = True
            self.mkdir()  # the other writer's reservation
            raise KeyboardInterrupt

    monkeypatch.setattr(Path, "rmdir", rmdir_then_interrupt)
    with pytest.raises(KeyboardInterrupt):
        download_snapshot(["AAA"], "2020-01-01", "2020-02-01", root, fetcher=lambda u, t: good)
    assert root.is_dir() and not list(root.iterdir())  # the other writer's reservation stays
    assert [p.name for p in tmp_path.iterdir()] == ["s"]  # no staging folder left


def test_unexpected_download_failure_cleans_staging_and_allows_retry(tmp_path):
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()

    def fetcher(url, timeout):
        if "/chart/BBB" in url:
            raise RuntimeError("interrupted after first file")
        return good

    with pytest.raises(RuntimeError, match="interrupted"):
        download_snapshot(
            ["AAA", "BBB"], "2020-01-01", "2020-02-01", tmp_path / "s", fetcher=fetcher
        )
    assert not list(tmp_path.iterdir())
    download_snapshot(["AAA"], "2020-01-01", "2020-02-01", tmp_path / "s", fetcher=fetcher)
    assert (tmp_path / "s" / "snapshot.json").exists()


def test_existing_empty_destination_is_not_claimed(tmp_path):
    root = tmp_path / "s"
    root.mkdir()
    with pytest.raises(FileExistsError):
        download_snapshot(
            ["AAA"],
            "2020-01-01",
            "2020-02-01",
            root,
            fetcher=lambda u, t: pytest.fail("existing path must not be used"),
        )
    assert root.is_dir() and not list(root.iterdir())


def test_snapshot_symbol_file_names_do_not_collide(tmp_path):
    good = json.dumps(fake_chart(bars(1, 5), "AAA")).encode()
    snap = download_snapshot(
        ["A/B", "A_B"], "2020-01-01", "2020-02-01", tmp_path / "s", fetcher=lambda u, t: good
    )
    assert len({f["path"] for f in snap["files"].values()}) == 2


def test_replay_resolves_dates_filters_rows_and_preserves_request(tmp_path):
    src = bars(2, 80)
    write_fake_snapshot(src, tmp_path / "s")
    requested = (str(src["date"].min().date()), str(src["date"].max().date()))
    assert snapshot_range(tmp_path / "s") == requested
    raw, prov = load_snapshot(tmp_path / "s", start="2020-02-01", end="2020-03-01")
    assert raw["date"].min() == pd.Timestamp("2020-02-03")
    assert raw["date"].max() == pd.Timestamp("2020-02-28")
    assert prov["selection"]["start"] == "2020-02-01"
    assert prov["selection"]["end"] == "2020-03-01"
    assert prov["snapshot"]["request"]["start"] == requested[0]
    with pytest.raises(SourceError, match="within the snapshot"):
        load_snapshot(tmp_path / "s", start="2019-01-01")


@pytest.mark.parametrize(
    "field,value",
    [
        ("exchangeTimezoneName", "Europe/Amsterdam"),
        ("currency", "EUR"),
        ("exchangeName", "AMS"),
        ("instrumentType", "CRYPTOCURRENCY"),
        ("dataGranularity", "1h"),
        ("exchangeName", None),
    ],
)
def test_publication_rejects_unsupported_source_metadata(tmp_path, field, value):
    payload = fake_chart(bars(1, 5), "X")
    payload["chart"]["result"][0]["meta"][field] = value
    download_snapshot(
        ["X"],
        "2020-01-01",
        "2020-02-01",
        tmp_path / "s",
        fetcher=lambda u, t: json.dumps(payload).encode(),
    )
    out = tmp_path / "bundle"
    with pytest.raises(SourceError, match="only USD US equity/ETF"):
        main(
            [
                "yahoo",
                "publish",
                "--snapshot",
                str(tmp_path / "s"),
                "--out",
                str(out),
                "--dataset-id",
                "unsupported",
            ]
        )
    assert not out.exists()


def test_replay_adjusts_prices_and_preserves_dollar_volume(tmp_path):
    src = bars(2, 30)
    write_fake_snapshot(src, tmp_path / "s", adj_factors={"SYN000": 0.8})
    raw, prov = load_snapshot(tmp_path / "s")
    a = raw[raw["instrument"] == "SYN000"].reset_index(drop=True)
    s = src[src["instrument"] == "SYN000"].reset_index(drop=True)
    np.testing.assert_allclose(a["close"], s["close"] * 0.8)
    np.testing.assert_allclose(a["open"] / a["close"], s["open"] / s["close"])
    np.testing.assert_allclose(a["close"] * a["volume"], s["close"] * s["volume"])
    assert prov["test_only"] and set(prov["snapshot"]["files"]) == {"SYN000", "SYN001"}
    only, _ = load_snapshot(tmp_path / "s", ["SYN001"])
    assert set(only["instrument"]) == {"SYN001"}
    with pytest.raises(SourceError, match="not in snapshot"):
        load_snapshot(tmp_path / "s", ["ZZZ"])


def test_same_snapshot_gives_same_dataset_hash(tmp_path):
    write_fake_snapshot(bars(4, 60), tmp_path / "s")
    hashes = set()
    for i, fmt in enumerate(["csv", "parquet", "csv"]):
        raw, prov = load_snapshot(tmp_path / "s")
        clean, _ = clean_bars(raw.sample(frac=1, random_state=i))
        m = publish_market_bars(
            clean,
            tmp_path / f"b{i}",
            dataset_id="y",
            fmt=fmt,
            metadata=yahoo_metadata("USD", "test"),
            provenance=prov,
        )
        hashes.add(m.content_sha256)
    assert len(hashes) == 1


def test_replay_detects_modified_snapshot(tmp_path):
    write_fake_snapshot(bars(1, 10), tmp_path / "s")
    path = tmp_path / "s" / "raw" / "SYN000.json"
    path.write_bytes(path.read_bytes().replace(b'"USD"', b'"EUR"'))
    with pytest.raises(SourceError, match="SHA-256"):
        load_snapshot(tmp_path / "s")
    with pytest.raises(SourceError, match=r"no snapshot\.json"):
        load_snapshot(tmp_path / "missing")


def test_cli_download_and_offline_publish_reports_rejected_rows(tmp_path, monkeypatch, capsys):
    src = bars(2, 20)
    src.loc[src.index[3], "close"] = np.nan  # Yahoo returns null rows; cleaning rejects them
    payloads = {s: json.dumps(fake_chart(g, s)).encode() for s, g in src.groupby("instrument")}
    monkeypatch.setattr(
        "invest_data.yahoo.http_get",
        lambda url, timeout: payloads[url.split("/chart/")[1].split("?")[0]],
    )
    monkeypatch.setattr("invest_data.yahoo.time.sleep", lambda s: None)
    symbols = tmp_path / "symbols.txt"
    symbols.write_text("# test list\nSYN000\nSYN001  # second\n")
    snap = tmp_path / "snap"
    assert (
        main(
            [
                "yahoo",
                "download",
                "--snapshot",
                str(snap),
                "--symbols-file",
                str(symbols),
                "--start",
                "2020-01-01",
                "--end",
                "2020-03-01",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["downloaded"] == 2

    monkeypatch.setattr("invest_data.yahoo.http_get", None)  # publishing never touches the network
    out = tmp_path / "bundle"
    assert (
        main(
            [
                "yahoo",
                "publish",
                "--snapshot",
                str(snap),
                "--out",
                str(out),
                "--dataset-id",
                "yahoo-test",
                "--format",
                "parquet",
            ]
        )
        == 0
    )
    manifest, frame = read_market_bars(out)
    assert len(frame) == len(src) - 1
    assert manifest.metadata["calendar"] == "XNYS" and "TEST-ONLY" in manifest.metadata["note"]
    assert manifest.provenance["cleaning"]["rejected_by_reason"] == {
        "missing_or_nonfinite_value": 1
    }
    rejected = pd.read_csv(tmp_path / "bundle.rejected.csv")
    assert rejected["reason"].tolist() == ["missing_or_nonfinite_value"]


def test_cli_download_without_symbols_or_results_fails(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        main(
            [
                "yahoo",
                "download",
                "--snapshot",
                str(tmp_path / "s"),
                "--start",
                "2020-01-01",
                "--end",
                "2020-02-01",
            ]
        )

    def refuse(url, timeout):
        raise http_error(404)

    monkeypatch.setattr("invest_data.yahoo.http_get", refuse)
    assert (
        main(
            [
                "yahoo",
                "download",
                "--snapshot",
                str(tmp_path / "s"),
                "--symbols",
                "X",
                "--start",
                "2020-01-01",
                "--end",
                "2020-02-01",
            ]
        )
        == 1
    )


@pytest.mark.parametrize(
    "start, end",
    [("2024-1-2", "2024-01-03"), ("2024-01-02", "20240103"), ("2024/01/02", "2024-01-03")],
)
def test_download_refuses_dates_that_are_not_yyyy_mm_dd(tmp_path, start, end):
    """A snapshot's request bounds must replay by default (BH-2026-10-13-4).

    On ``main`` ``2024-1-2`` was saved as given and the default replay then failed with
    ``Invalid isoformat string``.
    """

    def never(url, timeout):
        raise AssertionError("no request may be sent")

    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        download_snapshot(["AAA"], start, end, tmp_path / "snap", fetcher=never)
    assert not (tmp_path / "snap").exists()
    # Refused before the destination is reserved: a taken one would be refused otherwise.
    (tmp_path / "taken").mkdir()
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        download_snapshot(["AAA"], start, end, tmp_path / "taken", fetcher=never)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        chart_url("AAA", start, end)


def test_cli_date_errors_exit_without_a_traceback(tmp_path, monkeypatch):
    def never(url, timeout):
        raise AssertionError("no request may be sent")

    monkeypatch.setattr("invest_data.yahoo.http_get", never)
    args = ["--snapshot", str(tmp_path / "s"), "--symbols", "AAA"]
    with pytest.raises(SystemExit, match="YYYY-MM-DD"):
        main(["yahoo", "download", *args, "--start", "2024-1-2", "--end", "2024-01-03"])
    assert not (tmp_path / "s").exists()
    write_fake_snapshot(bars(1, 20), tmp_path / "snap")
    out = ["--out", str(tmp_path / "b"), "--dataset-id", "y"]
    with pytest.raises(SystemExit, match="YYYY-MM-DD"):
        main(
            ["yahoo", "publish", "--snapshot", str(tmp_path / "snap"), *out, "--start", "2020-1-6"]
        )
    assert not (tmp_path / "b").exists()


def test_cli_publish_that_keeps_no_rows_publishes_nothing(tmp_path):
    """Every bar null (a delisted symbol, say): nothing is published (BH-2026-10-13-3)."""
    src = bars(1, 10)
    src["close"] = np.nan
    write_fake_snapshot(src, tmp_path / "snap")
    out = tmp_path / "b"
    args = ["--snapshot", str(tmp_path / "snap"), "--out", str(out), "--dataset-id", "y"]
    with pytest.raises(SystemExit, match=r"every row .*rejected"):
        main(["yahoo", "publish", *args])
    assert not out.exists()
    rejected = pd.read_csv(tmp_path / "b.rejected.csv")
    assert len(rejected) == 10 and set(rejected["reason"]) == {"missing_or_nonfinite_value"}
