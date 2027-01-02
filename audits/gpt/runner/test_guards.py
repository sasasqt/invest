# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license

import contextlib
import copy
import gzip
import hashlib
import io
import ipaddress
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("CONTRACT_CHECKS", "1")

import isolated_runner
import runner_workload
import verify_snapshot
from ci_evidence import classify
from contract import ContractViolation
from isolated_runner import (
    blob_digest,
    ca_bundle,
    checked,
    container_user,
    docker_command,
    execution_command,
    git_environment,
    host_tool,
    program,
    read_blobs,
    run_bounded,
    source_entries,
    stage_source,
)
from runner_workload import semantic_hash, semantic_manifest
from verify_installed import applicable_requirements, verify_versions
from verify_snapshot import SnapshotError, verify

BLOB = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"  # the empty blob


def listing(*rows):
    """Build ``git ls-tree -rz`` output from (mode, kind, path) rows."""
    return b"".join(
        f"{mode} {kind} {BLOB}\t".encode()
        + (path if isinstance(path, bytes) else path.encode())
        + b"\0"
        for mode, kind, path in rows
    )


def fixture_repository(root, files):
    source = root / "original"
    source.mkdir()
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    for name, payload in files.items():
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_bytes(payload)
    subprocess.run(["git", "-C", str(source), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(source),
            "-c",
            "core.autocrlf=false",
            "-c",
            "user.name=Audit Fixture",
            "-c",
            "user.email=audit@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    revision = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    return source, revision


class SnapshotTests(unittest.TestCase):
    def test_missing_manifest_is_blocked(self):
        (self.snapshot / "snapshot.json").unlink()
        self.assertEqual(verify(self.reference, self.snapshot)["status"], "blocked")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.snapshot = self.root / "snapshot"
        (self.snapshot / "raw").mkdir(parents=True)
        # This is a generated toy byte fixture, not vendor data.
        self.payload = b'{"toy":true}\n'
        self.file = self.snapshot / "raw" / "AAA.json"
        self.file.write_bytes(self.payload)
        self.expected = {
            "request": {"start": "2010-01-01", "end": "2024-12-31"},
            "files": {
                "AAA": {
                    "path": "raw/AAA.json",
                    "bytes": len(self.payload),
                    "sha256": hashlib.sha256(self.payload).hexdigest(),
                }
            },
        }
        self.reference = self.root / "expected.json"
        self.save()

    def save(self):
        self.reference.write_text(json.dumps(self.expected))
        (self.snapshot / "snapshot.json").write_text(json.dumps(self.expected))

    def test_manifest_of_the_wrong_shape_is_rejected(self):
        """Review round 6 (A3): a list where an object belongs crashed with AttributeError,
        which the command line did not catch."""
        request = self.expected["request"]
        for manifest in ([], {"request": request, "files": []}):
            with self.subTest(manifest=manifest):
                self.reference.write_text(json.dumps(manifest))
                with self.assertRaisesRegex(SnapshotError, "files object"):
                    verify(self.reference, self.snapshot)

    def test_command_line_rejects_malformed_input_without_a_traceback(self):
        """CONTRACT.md W3: wrong input is rejected with exit 2, never a traceback."""
        script = Path(__file__).with_name("verify_snapshot.py")
        manifest = self.snapshot / "snapshot.json"
        request = self.expected["request"]
        cases = {
            "nested snapshot manifest": (None, "[" * 100000),
            "entry is a list": ({"request": request, "files": {"AAA": []}}, None),
            "request is text": ({"request": "2010", "files": {}}, None),
            "manifest not UTF-8": ("\udcff", None),
        }
        for case, (reference, snapshot_text) in cases.items():
            with self.subTest(case=case):
                self.save()
                if reference == "\udcff":
                    self.reference.write_bytes(b'{"files": {"\xff": 1}}')
                elif reference is not None:
                    self.reference.write_text(json.dumps(reference))
                if snapshot_text is not None:
                    manifest.write_text(snapshot_text)
                run = subprocess.run(
                    [
                        sys.executable,
                        str(script),
                        "--expected",
                        str(self.reference),
                        "--snapshot",
                        str(self.snapshot),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                self.assertNotIn("Traceback", run.stderr)
                self.assertEqual(run.returncode, 2)
                self.assertEqual(json.loads(run.stdout)["status"], "rejected")

    def test_present_input_of_the_wrong_kind_is_rejected_not_blocked(self):
        """Review round 6 (A4): only missing input is blocked; a folder or a special
        file where a regular file belongs is rejected."""
        self.file.unlink()
        self.file.mkdir()
        with self.assertRaisesRegex(SnapshotError, "not a regular file"):
            verify(self.reference, self.snapshot)
        self.file.rmdir()
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.file)
            with self.assertRaisesRegex(SnapshotError, "not a regular file"):
                verify(self.reference, self.snapshot)
            self.file.unlink()
        self.file.write_bytes(self.payload)
        manifest = self.snapshot / "snapshot.json"
        manifest.unlink()
        manifest.mkdir()
        with self.assertRaisesRegex(SnapshotError, "manifest is not a regular file"):
            verify(self.reference, self.snapshot)
        not_a_folder = self.root / "snapshot-file"
        not_a_folder.write_bytes(b"")
        with self.assertRaisesRegex(SnapshotError, "root is not a directory"):
            verify(self.reference, not_a_folder)

    def test_malformed_or_unsafe_manifest_is_rejected_even_without_a_snapshot(self):
        """Review round 7 (F1, W3): a malformed entry or an unsafe path was reported as
        blocked when the raw file or the whole snapshot was missing."""
        request = self.expected["request"]
        entry = {"path": "raw/a", "bytes": 1, "sha256": "0" * 64}
        cases = {
            "no hash": {"AAA": {"path": "raw/AAA.json"}},
            "bytes as text": {"AAA": dict(entry, bytes="1")},
            "bytes as bool": {"AAA": dict(entry, bytes=True)},
            "entry is a number": {"AAA": 5},
            "parent escape": {"AAA": dict(entry, path="../a")},
            "duplicate": {"AAA": entry, "BBB": dict(entry, path="raw/./a")},
        }
        for case, files in cases.items():
            for snapshot in (self.snapshot, self.root / "missing"):
                with self.subTest(case=case, snapshot=snapshot.name):
                    self.expected = {"request": request, "files": files}
                    self.save()
                    self.file.unlink(missing_ok=True)
                    with self.assertRaises(SnapshotError):
                        verify(self.reference, snapshot)

    def test_entry_that_could_never_verify_is_rejected_even_without_a_snapshot(self):
        """Review round 8 (W3): a digest that is not 64 lower-case hex digits, a negative
        size, the raw folder itself or a NUL in the path passed the type check, so such
        a manifest was reported as blocked while its snapshot or raw file was missing."""
        request = self.expected["request"]
        entry = {"path": "raw/a", "bytes": 1, "sha256": "0" * 64}
        cases = {
            "short digest": dict(entry, sha256="abc"),
            "upper-case digest": dict(entry, sha256="A" * 64),
            "negative size": dict(entry, bytes=-1),
            "raw folder itself": dict(entry, path="raw"),
            "NUL in path": dict(entry, path="raw/a\0b"),
        }
        for case, value in cases.items():
            for snapshot in (self.snapshot, self.root / "missing"):
                with self.subTest(case=case, snapshot=snapshot.name):
                    self.expected = {"request": request, "files": {"AAA": value}}
                    self.save()
                    with self.assertRaises(SnapshotError):
                        verify(self.reference, snapshot)

    def test_raw_paths_that_no_file_can_have_are_rejected(self):
        """Review round 9 (W3): a raw path that is also another entry's folder can never
        verify, and a name over 255 bytes or with a lone surrogate is refused on every
        host, yet each was reported as blocked: without a snapshot, and for the folder
        clash even with every file that can exist in place."""
        request = self.expected["request"]
        good = self.expected["files"]["AAA"]
        entry = {"bytes": 1, "sha256": "0" * 64}
        cases = {
            "file and folder": {"AAA": good, "BBB": dict(entry, path="raw/AAA.json/x")},
            "name over 255 bytes": {"AAA": dict(entry, path="raw/" + "a" * 256)},
            "lone surrogate": {"AAA": dict(entry, path="raw/\ud800")},
        }
        for case, files in cases.items():
            for snapshot in (self.snapshot, self.root / "missing"):
                with self.subTest(case=case, snapshot=snapshot.name):
                    self.expected = {"request": request, "files": files}
                    self.save()
                    with self.assertRaises(SnapshotError) as caught:
                        verify(self.reference, snapshot)
                    if case == "file and folder":
                        self.assertEqual(
                            str(caught.exception), "Raw path is a folder of another raw path"
                        )
        # A 255-byte name is still a name (checked without the file system, since a
        # Windows host may not open a path over 260 characters).
        self.assertTrue(verify_snapshot._name_fits("a" * 255))

    def test_raw_path_no_path_call_can_open_is_rejected(self):
        """Review round 10 (W3): a raw path of 4096 UTF-8 bytes or more (Linux PATH_MAX)
        can never be opened wherever the snapshot is, yet was reported as blocked when
        the snapshot was missing."""
        request = self.expected["request"]
        entry = {"bytes": 1, "sha256": "0" * 64}
        long_path = "raw/" + "/".join(["d" * 200] * 21) + "/f.json"
        self.assertGreaterEqual(len(long_path.encode()), 4096)
        for snapshot in (self.snapshot, self.root / "missing"):
            with self.subTest(snapshot=snapshot.name):
                self.expected = {"request": request, "files": {"AAA": dict(entry, path=long_path)}}
                self.save()
                with self.assertRaisesRegex(SnapshotError, "^Unsafe raw path for AAA$"):
                    verify(self.reference, snapshot)
        # 4096 bytes is past the limit, one byte fewer is still a path (both checked
        # without the file system).
        fits = "raw/" + "/".join(["d" * 255] * 15) + "/" + "e" * 251
        self.assertEqual(len(fits.encode()), 4095)
        verify_snapshot._entry("AAA", dict(entry, path=fits))
        with self.assertRaisesRegex(SnapshotError, "^Unsafe raw path for AAA$"):
            verify_snapshot._entry("AAA", dict(entry, path=fits + "e"))

    def test_an_empty_raw_file_verifies(self):
        """Mutation testing (round 9): no test had a raw file of 0 bytes, so a check that
        refused a size of 0 (not only a negative one) went unnoticed."""
        self.file.write_bytes(b"")
        self.expected["files"]["AAA"].update(bytes=0, sha256=hashlib.sha256(b"").hexdigest())
        self.save()
        result = verify(self.reference, self.snapshot)
        self.assertEqual((result["status"], result["verified_bytes"]), ("verified", 0))

    def test_raw_paths_windows_reads_as_rooted_or_drive_paths_are_rejected(self):
        """Review round 6 (C1): on Windows these made the symlink walk loop forever."""
        for raw in ("raw/\\x", "raw/C:x", "raw/sub\\..\\x", "raw/name:stream"):
            with self.subTest(raw=raw):
                self.expected["files"]["AAA"]["path"] = raw
                self.save()
                with self.assertRaisesRegex(SnapshotError, "Unsafe raw path"):
                    verify(self.reference, self.snapshot)

    def test_raw_names_no_windows_file_can_have_are_rejected(self):
        """Review round 10 (C1, W3): no Windows file name holds ? * " < > | or a control
        character. Windows' stat fails with error 123, which pathlib and os.path read as
        "absent", so such an entry was reported as blocked with every file in place (shown
        on the windows-2025 job). They are refused on every host, as output names are."""
        request = self.expected["request"]
        good = self.expected["files"]["AAA"]
        for name in ("a?b", "a*b", 'a"b', "a<b", "a>b", "a|b", "a\x01b", "a\x1fb", "a\x7fb"):
            with self.subTest(name=repr(name)):
                entry = {"bytes": 1, "sha256": "0" * 64, "path": f"raw/{name}.json"}
                self.expected = {"request": request, "files": {"AAA": good, "BBB": entry}}
                self.save()
                try:
                    result = verify(self.reference, self.snapshot)
                except SnapshotError as exc:
                    self.assertEqual(str(exc), "Unsafe raw path for BBB")
                else:
                    self.fail(f"{result['status']} for a name no Windows file can have")
        # A space, a capital X or a printable non-ASCII character is still a name.
        for name in ("BRK B", "XOM", "a~b", "caf\u00e9"):
            entry = {"bytes": 1, "sha256": "0" * 64, "path": f"raw/{name}.json"}
            self.assertEqual(verify_snapshot._entry("BBB", entry)[1], entry)

    def test_matching_fixture(self):
        result = verify(self.reference, self.snapshot)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["verified_bytes"], len(self.payload))

    def test_json_formatting_is_not_data_identity(self):
        (self.snapshot / "snapshot.json").write_text(json.dumps(self.expected, indent=4))
        self.assertEqual(verify(self.reference, self.snapshot)["status"], "verified")

    def test_missing_directory_is_blocked(self):
        self.assertEqual(verify(self.reference, self.root / "missing")["status"], "blocked")

    def test_missing_raw_file_is_blocked(self):
        self.file.unlink()
        self.assertEqual(verify(self.reference, self.snapshot)["missing"], ["raw/AAA.json"])

    def test_tampering_same_length_is_rejected(self):
        self.file.write_bytes(self.payload.replace(b"true", b"null"))
        with self.assertRaisesRegex(SnapshotError, "SHA-256"):
            verify(self.reference, self.snapshot)

    def test_wrong_size_is_rejected(self):
        self.file.write_bytes(self.payload + b"x")
        with self.assertRaisesRegex(SnapshotError, "byte count"):
            verify(self.reference, self.snapshot)

    def test_changed_request_is_rejected(self):
        different = copy.deepcopy(self.expected)
        different["request"]["start"] = "2011-01-01"
        (self.snapshot / "snapshot.json").write_text(json.dumps(different))
        with self.assertRaisesRegex(SnapshotError, "differs"):
            verify(self.reference, self.snapshot)

    def test_reserved_window_rejected_before_raw_read(self):
        self.expected["request"]["end"] = "2025-01-01"
        self.save()
        with self.assertRaisesRegex(SnapshotError, "pre-2025"):
            verify(self.reference, self.snapshot)

    def test_parent_escape_is_rejected(self):
        self.expected["files"]["AAA"]["path"] = "raw/../../outside"
        self.save()
        with self.assertRaisesRegex(SnapshotError, "Unsafe"):
            verify(self.reference, self.snapshot)

    def test_absolute_path_is_rejected(self):
        self.expected["files"]["AAA"]["path"] = "/etc/passwd"
        self.save()
        with self.assertRaisesRegex(SnapshotError, "Unsafe"):
            verify(self.reference, self.snapshot)

    def test_raw_symlink_is_rejected(self):
        outside = self.root / "outside"
        outside.write_bytes(self.payload)
        self.file.unlink()
        self.file.symlink_to(outside)
        with self.assertRaisesRegex(SnapshotError, "Symlink"):
            verify(self.reference, self.snapshot)

    def test_a_linked_folder_inside_the_snapshot_is_rejected(self):
        """Review round 19 (R19C-T2): only a linked raw file was tested, so a check of the
        last path component alone passed every suite, and a raw path through a linked
        folder that stays inside the snapshot verified."""
        real = self.snapshot / "raw" / "real"
        real.mkdir()
        self.file.rename(real / "AAA.json")
        try:
            (self.snapshot / "raw" / "sub").symlink_to(real, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:  # Windows without the right
            self.skipTest(f"cannot create a symbolic link here: {exc}")
        self.expected["files"]["AAA"]["path"] = "raw/sub/AAA.json"
        self.save()
        with self.assertRaises(SnapshotError) as caught:
            verify(self.reference, self.snapshot)
        self.assertEqual(str(caught.exception), "Symlink in raw path for AAA")

    def test_both_request_dates_must_be_text(self):
        """Review round 19 (R19C-T2): only a missing request was tested, so a check of the
        start date alone passed; a non-text end date then failed in date.fromisoformat
        with Python's message instead of the manifest's reason."""
        for key in ("start", "end"):
            for value in (None, 20240101, ["2024-01-01"]):
                with self.subTest(key=key, value=value):
                    self.expected["request"] = {"start": "2010-01-01", "end": "2024-12-31"}
                    self.expected["request"][key] = value
                    self.save()
                    with self.assertRaises(SnapshotError) as caught:
                        verify(self.reference, self.snapshot)
                    self.assertEqual(
                        str(caught.exception), "Manifest request must name its start and end dates"
                    )

    def test_duplicate_manifest_key_is_rejected(self):
        (self.snapshot / "snapshot.json").write_text('{"request":{},"request":{}}')
        with self.assertRaisesRegex(SnapshotError, "Duplicate"):
            verify(self.reference, self.snapshot)

    def save_utf8(self):
        """Both manifests as UTF-8 text with non-ASCII characters left unescaped."""
        text = json.dumps(self.expected, ensure_ascii=False)
        for path in (self.reference, self.snapshot / "snapshot.json"):
            path.write_text(text, encoding="utf-8")

    def test_each_result_is_reported_in_full(self):
        """Mutation testing (round 8): most tests read only a result's status, and no
        manifest held a non-ASCII path (read with the locale's encoding on Windows)."""
        second = "café".encode()
        (self.snapshot / "raw" / "BÉ.json").write_bytes(second)
        self.expected["files"]["BÉ"] = {
            "path": "raw/BÉ.json",
            "bytes": len(second),
            "sha256": hashlib.sha256(second).hexdigest(),
        }
        self.save_utf8()
        common = {"request": self.expected["request"], "observations_interpreted": False}
        self.assertEqual(
            verify(self.reference, self.snapshot),
            {
                "status": "verified",
                "files": 2,
                "verified_bytes": len(self.payload) + len(second),
                "missing": [],
                **common,
            },
        )
        self.file.unlink()
        self.assertEqual(
            verify(self.reference, self.snapshot),
            {
                "status": "blocked",
                "files": 2,
                "verified_bytes": len(second),
                "missing": ["raw/AAA.json"],
                **common,
            },
        )
        (self.snapshot / "snapshot.json").unlink()
        self.assertEqual(
            verify(self.reference, self.snapshot),
            {"status": "blocked", "reason": "snapshot manifest unavailable"},
        )
        self.assertEqual(
            verify(self.reference, self.root / "missing"),
            {"status": "blocked", "reason": "matching snapshot directory unavailable"},
        )

    def test_a_missing_file_does_not_end_the_check_of_later_files(self):
        self.expected["files"]["BBB"] = {
            "path": "raw/BBB.json",
            "bytes": len(self.payload),
            "sha256": "0" * 64,
        }
        (self.snapshot / "raw" / "BBB.json").write_bytes(self.payload)
        self.save()
        self.file.unlink()
        with self.assertRaisesRegex(SnapshotError, "^Wrong SHA-256 for BBB$"):
            verify(self.reference, self.snapshot)

    def test_a_one_day_request_is_permitted(self):
        self.expected["request"] = {"start": "2024-12-31", "end": "2024-12-31"}
        self.save()
        self.assertEqual(verify(self.reference, self.snapshot)["status"], "verified")

    def test_each_rejection_names_its_reason(self):
        """Mutation testing (round 8): the command line prints the reason, and most tests
        matched only a word of it."""
        base = copy.deepcopy(self.expected)

        def manifest(change):
            def apply(reference, snapshot):
                expected = copy.deepcopy(base)
                change(expected)
                for path in (reference, snapshot / "snapshot.json"):
                    path.write_text(json.dumps(expected), encoding="utf-8")
                return snapshot

            return apply

        def snapshot_manifest(text):
            def apply(reference, snapshot):
                (snapshot / "snapshot.json").write_text(text, encoding="utf-8")
                return snapshot

            return apply

        def raw(replace):
            def apply(reference, snapshot):
                replace(snapshot / "raw" / "AAA.json", snapshot)
                return snapshot

            return apply

        def linked_root(reference, snapshot):
            link = snapshot.with_name("link")
            link.symlink_to(snapshot, target_is_directory=True)
            return link

        def file_root(reference, snapshot):
            other = snapshot.with_name("file")
            other.write_bytes(b"")
            return other

        def linked_manifest(reference, snapshot):
            moved = snapshot.with_name("moved.json")
            (snapshot / "snapshot.json").rename(moved)
            (snapshot / "snapshot.json").symlink_to(moved)
            return snapshot

        def folder_manifest(reference, snapshot):
            (snapshot / "snapshot.json").unlink()
            (snapshot / "snapshot.json").mkdir()
            return snapshot

        def linked_raw(path, snapshot):
            moved = snapshot.with_name("outside.json")
            path.rename(moved)
            path.symlink_to(moved)

        def folder_raw(path, snapshot):
            path.unlink()
            path.mkdir()

        entry = base["files"]["AAA"]
        cases = {
            "Manifest must be an object with a files object": manifest(
                lambda m: m.update(files=[])
            ),
            "Manifest lists no raw files": manifest(lambda m: m.update(files={})),
            "Manifest request must name its start and end dates": manifest(
                lambda m: m.pop("request")
            ),
            "Only an already-inspected pre-2025 request is permitted": manifest(
                lambda m: m["request"].update(start="2024-02-01", end="2024-01-31")
            ),
            "Malformed manifest entry for AAA": manifest(lambda m: m["files"]["AAA"].pop("sha256")),
            "Unsafe raw path for AAA": manifest(
                lambda m: m["files"]["AAA"].update(path="other/AAA.json")
            ),
            "Duplicate raw path": manifest(lambda m: m["files"].update(BBB=dict(entry))),
            "Snapshot root must not be a symlink": linked_root,
            "Snapshot root is not a directory": file_root,
            "Snapshot manifest must not be a symlink": linked_manifest,
            "Snapshot manifest is not a regular file": folder_manifest,
            "Snapshot manifest differs from the recorded request/file identity": (
                snapshot_manifest(json.dumps({**base, "request": {"start": "2011-01-01"}}))
            ),
            "JSON nested too deeply: snapshot.json": snapshot_manifest("[" * 100000),
            "Symlink in raw path for AAA": raw(linked_raw),
            "Raw path is not a regular file for AAA": raw(folder_raw),
            "Wrong byte count for AAA": raw(lambda path, _: path.write_bytes(b"x")),
            "Wrong SHA-256 for AAA": raw(
                lambda path, _: path.write_bytes(self.payload.replace(b"t", b"T"))
            ),
        }
        for number, (reason, apply) in enumerate(cases.items()):
            with self.subTest(reason=reason):
                root = self.root / f"case{number}"
                snapshot = root / "snapshot"
                (snapshot / "raw").mkdir(parents=True)
                (snapshot / "raw" / "AAA.json").write_bytes(self.payload)
                reference = root / "expected.json"
                for path in (reference, snapshot / "snapshot.json"):
                    path.write_text(json.dumps(base), encoding="utf-8")
                target = apply(reference, snapshot)
                with self.assertRaises(SnapshotError) as caught:
                    verify(reference, target)
                self.assertEqual(str(caught.exception), reason)


class EvidenceTests(unittest.TestCase):
    def test_queued_job_is_pending_not_fresh_execution(self):
        jobs = [self.job(started=None, status="queued", conclusion=None)]
        result = classify({"head_sha": "pinned"}, jobs, "pinned", "2026-10-31T07:40:00Z")
        item = next(x for x in result if x["name"] == "checks (3.11)")
        self.assertEqual(item["evidence"], "pending_not_started")

    def job(self, started="2026-10-31T07:40:27Z", **overrides):
        return {
            "id": 1,
            "name": "checks (3.11)",
            "started_at": started,
            "status": "completed",
            "conclusion": "success",
            "run_attempt": 2,
            **overrides,
        }

    def test_wrong_revision_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "revision"):
            classify({"head_sha": "other"}, [], "pinned", "2026-10-31T07:40:00Z")

    def test_copied_attempt_number_does_not_make_old_job_fresh(self):
        result = classify(
            {"head_sha": "pinned"},
            [self.job("2026-10-08T22:04:20Z")],
            "pinned",
            "2026-10-31T07:40:00Z",
        )
        self.assertEqual(
            next(x for x in result if x["name"] == "checks (3.11)")["evidence"], "historical_reused"
        )

    def test_fresh_failure_is_retained(self):
        result = classify(
            {"head_sha": "pinned"},
            [self.job(conclusion="failure")],
            "pinned",
            "2026-10-31T07:40:00Z",
        )
        item = next(x for x in result if x["name"] == "checks (3.11)")
        self.assertEqual((item["evidence"], item["conclusion"]), ("fresh", "failure"))

    def test_unrun_jobs_remain_missing(self):
        result = classify({"head_sha": "pinned"}, [], "pinned", "2026-10-31T07:40:00Z")
        self.assertEqual(len(result), 6)
        self.assertTrue(all(x["evidence"] == "missing" for x in result))

    def test_newest_job_wins_without_hiding_failure(self):
        jobs = [self.job("2026-10-08T22:04:20Z"), self.job(conclusion="failure", id=2)]
        result = classify({"head_sha": "pinned"}, jobs, "pinned", "2026-10-31T07:40:00Z")
        item = next(x for x in result if x["name"] == "checks (3.11)")
        self.assertEqual(item["job_id"], 2)
        self.assertEqual(item["conclusion"], "failure")

    def test_each_row_reports_the_chosen_job_in_full(self):
        """Review round 19 (R19C-T2): the tests read one or two fields of one row, so
        eleven hand mutants of classify passed every suite: a job started at the request
        time read as reused, the oldest of two unstarted attempts was chosen, a queued
        newer attempt was hidden behind a started older one, rows came in set order, and
        a row lost its job ID, status, conclusion, start time or link."""
        import ci_evidence

        def url(number):
            return f"https://example.invalid/job/{number}"

        def classify_one(*jobs):
            result = classify({"head_sha": "pinned"}, list(jobs), "pinned", requested)
            self.assertEqual([row["name"] for row in result], sorted(ci_evidence.EXPECTED_JOBS))
            return next(x for x in result if x["name"] == "checks (3.11)")

        requested = "2026-10-31T07:40:00Z"
        started = self.job(requested, id=7, status="in_progress", conclusion=None, html_url=url(7))
        self.assertEqual(
            classify_one(started),
            {
                "name": "checks (3.11)",
                "job_id": 7,
                "status": "in_progress",
                "conclusion": None,
                "evidence": "fresh",  # started at the request time, not before it
                "started_at": requested,
                "url": url(7),
            },
        )
        queued = self.job(None, id=3, status="queued", conclusion=None, html_url=url(3))
        cancelled = self.job(None, id=4, status="completed", conclusion="cancelled")
        cancelled["html_url"] = url(4)
        pending = {
            "name": "checks (3.11)",
            "job_id": 4,
            "status": "completed",
            "conclusion": "cancelled",
            "evidence": "pending_not_started",
            "started_at": None,
            "url": url(4),
        }
        self.assertEqual(classify_one(cancelled, queued), pending)
        self.assertEqual(classify_one(queued, cancelled), pending)
        # A newer attempt that has not started yet keeps an older started one from
        # counting as the evidence.
        older = self.job("2026-10-31T07:41:00Z", id=2, html_url=url(2))
        self.assertEqual(classify_one(older, cancelled), pending)


REAL_HOST_TOOL = isolated_runner.host_tool


def docker_anywhere(name):
    """Tests that only build a Docker command must also run where Docker is not
    installed, such as inside the audit container (CI on b27cf37)."""
    return "/abs/docker" if name == "docker" else REAL_HOST_TOOL(name)


class RunnerContractTests(unittest.TestCase):
    def setUp(self):
        stub = patch("isolated_runner.host_tool", side_effect=docker_anywhere)
        stub.start()
        self.addCleanup(stub.stop)

    def test_root_container_identity_rejected(self):
        with self.assertRaisesRegex(ValueError, "unprivileged"):
            execution_command(
                "sha256:" + "0" * 64, "/tmp/a", "/tmp/b", "/tmp/c", "/tmp/d", 10, 0, 0
            )

    def test_offline_restricted_command(self):
        command = execution_command(
            "sha256:" + "0" * 64,
            "/tmp/source",
            "/tmp/output",
            "/tmp/tools",
            "/tmp/sentinel",
            12345,
            1000,
            1000,
        )
        for required in (
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=2g",
            "--pids-limit=256",
            "TMPDIR=/work/tmp",
            # Review round 8: the workload must be PID 1 for its cleanup (W2), whatever
            # the daemon's default for an init process.
            "--init=false",
        ):
            self.assertIn(required, command)
        self.assertNotIn("--privileged", command)
        self.assertNotIn("--env-file", command)
        # Review round 9: the Docker CLI fills in every proxy variable that config.json
        # names (httpProxy, httpsProxy, ftpProxy, noProxy, allProxy) and the run leaves unset.
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "NO_PROXY", "ALL_PROXY"):
            for variant in (name, name.lower()):
                self.assertIn(variant + "=", command)
        self.assertFalse(any("AUDIT_HOST_CANARY=" in item for item in command))
        self.assertTrue(any("dst=/input,readonly" in item for item in command))
        self.assertTrue(any("dst=/audit,readonly" in item for item in command))
        self.assertFalse(any("docker.sock,dst=" in item for item in command))

    def test_the_container_command_is_exactly_the_documented_one(self):
        """Mutation testing (round 9): the test above checks flags one by one, so a
        changed environment value, mount target, tmpfs option, workload path or probe
        argument, or an off-by-one UID check, went unnoticed (only the CI audit would
        have failed)."""
        paths = {name: Path(f"/tmp/{name}").resolve() for name in ("source", "tools", "output")}
        command = execution_command(
            "sha256:" + "0" * 64,
            paths["source"],
            paths["output"],
            paths["tools"],
            "/tmp/sentinel",
            12345,
            1,
            1,
        )
        environment = {
            "HOME": "/work/home",
            "MPLCONFIGDIR": "/work/matplotlib",
            "TMPDIR": "/work/tmp",
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "PYTHONHASHSEED": "0",
        }
        proxies = ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "ALL_PROXY", "NO_PROXY")
        environment.update({name: "" for name in proxies})
        environment.update({name.lower(): "" for name in proxies})
        expected = [
            "run",
            "--rm",
            "--init=false",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=256",
            "--memory=2g",
            "--cpus=2",
            "--user",
            "1:1",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=256m",
            "--mount",
            f"type=bind,src={paths['source']},dst=/input,readonly",
            "--mount",
            f"type=bind,src={paths['tools']},dst=/audit,readonly",
            "--mount",
            f"type=bind,src={paths['output']},dst=/work",
        ]
        for name, value in environment.items():
            expected += ["--env", f"{name}={value}"]
        expected += ["sha256:" + "0" * 64, "python", "/audit/runner_workload.py"]
        if os.name != "nt":
            expected += ["--sentinel", "/tmp/sentinel", "--host-pid", "12345"]
        self.assertTrue(command[1].startswith("--host="), command[:2])
        self.assertEqual(command[2:], expected)
        messages = {
            "Container execution requires an unprivileged UID": ("sha256:" + "0" * 64, 0, 1),
            "Execution requires a recorded immutable image ID": ("python:3.13", 1, 1),
        }
        for message, (image, uid, gid) in messages.items():
            with self.subTest(message=message):
                with self.assertRaises(ValueError) as caught:
                    execution_command(image, "/tmp/a", "/tmp/b", "/tmp/c", None, None, uid, gid)
                self.assertEqual(str(caught.exception), message)
        # Review round 13 (R13A-X3): Docker parses a mount as CSV, so a double quote or
        # a line break in a path breaks it as a comma does.
        for mark in (",", '"', "\n", "\r"):
            with self.subTest(mark=mark), self.assertRaises(ValueError) as caught:
                execution_command(
                    "sha256:" + "0" * 64, f"/tmp/a{mark}b", "/tmp/b", "/tmp/c", None, None, 1, 1
                )
            self.assertEqual(
                str(caught.exception),
                "A mount path must not contain a comma, a double quote or a line break",
            )

    def test_mutable_image_tag_rejected(self):
        with self.assertRaisesRegex(ValueError, "immutable"):
            execution_command(
                "python:latest", "/tmp/a", "/tmp/b", "/tmp/c", "/tmp/d", 10, 1000, 1000
            )

    def test_mount_option_injection_rejected(self):
        with self.assertRaisesRegex(ValueError, "comma"):
            execution_command(
                "sha256:" + "0" * 64,
                "/tmp/a,readonly=false",
                "/tmp/b",
                "/tmp/c",
                "/tmp/d",
                10,
                1000,
                1000,
            )

    def test_genuine_revision_preserved_without_git_credential_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "original"
            source.mkdir()
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            (source / "example.txt").write_text("trusted toy fixture\n")
            subprocess.run(["git", "-C", str(source), "add", "example.txt"], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(source),
                    "-c",
                    "user.name=Audit Fixture",
                    "-c",
                    "user.email=audit@example.invalid",
                    "commit",
                    "-qm",
                    "fixture",
                ],
                check=True,
            )
            revision = subprocess.check_output(
                ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
            ).strip()
            # A harmless fake value proves local config is not copied.
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(source),
                    "config",
                    "http.extraheader",
                    "X-Audit-Fake: NON_SECRET_TEST",
                ],
                check=True,
            )
            staged = root / "staged"
            records = stage_source(source, staged, revision)
            self.assertEqual(len(records), 1)
            self.assertNotIn("NON_SECRET_TEST", (staged / ".git/config").read_text())
            actual = subprocess.check_output(
                ["git", "-C", str(staged), "rev-parse", "HEAD"], text=True
            ).strip()
            self.assertEqual(actual, revision)
            dirty = subprocess.check_output(
                ["git", "-C", str(staged), "status", "--porcelain"], text=True
            )
            self.assertEqual(dirty, "")

    def test_semantic_gate_preserves_numeric_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            one, two = root / "one", root / "two"
            for item in (one, two):
                item.mkdir()
                (item / "figure.png").write_bytes(b"TOY_NONEMPTY_FIGURE")
                (item / "metrics.json").write_text(
                    json.dumps({"created_at": item.name, "output": str(item), "return": 0.25})
                )
            self.assertEqual(semantic_hash(one), semantic_hash(two))
            (two / "metrics.json").write_text(
                json.dumps({"created_at": "later", "return": 0.5, "output": str(two)})
            )
            self.assertNotEqual(semantic_hash(one), semantic_hash(two))

    def test_missing_semantic_outputs_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "semantic records"):
                semantic_hash(directory)


class PortableHostTests(unittest.TestCase):
    """Host-side parts that differ between Linux and Windows (Windows port, PR #36)."""

    def test_staging_uses_committed_bytes_not_checked_out_bytes(self):
        """Git on Windows checks text out with CRLF; the old byte check failed every file."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"dir/text.txt": b"line\nnext\n"})
            (source / "dir/text.txt").write_bytes(b"line\r\nnext\r\n")  # as autocrlf would
            records = stage_source(source, root / "staged", revision)
            self.assertEqual((root / "staged/dir/text.txt").read_bytes(), b"line\nnext\n")
            self.assertEqual(
                records, [{"path": "dir/text.txt", "git_blob": blob_digest(b"line\nnext\n")}]
            )
            self.assertEqual((root / "staged/.git/HEAD").read_bytes(), revision.encode() + b"\n")

    def test_files_sharing_folders_are_staged(self):
        files = {"dir/a.txt": b"a\n", "dir/b.txt": b"b\n", "dir/sub/c.txt": b"c\n", "top": b"t"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, files)
            records = stage_source(source, root / "staged", revision)
            self.assertEqual([row["path"] for row in records], sorted(files))
            for name, payload in files.items():
                self.assertEqual((root / "staged" / name).read_bytes(), payload)

    def test_host_tools_come_only_from_absolute_path_folders(self):
        """Review round 5: never a program from the current folder or a relative entry."""
        filename = "tool.cmd" if os.name == "nt" else "tool"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in (root / "cwd", root / "cwd/relative", root / "bin"):
                folder.mkdir(parents=True, exist_ok=True)
                (folder / filename).write_text("", encoding="utf-8")
                (folder / filename).chmod(0o755)
            listed = os.pathsep.join([".", "", "relative", str(root / "bin")])
            previous = os.getcwd()
            os.chdir(root / "cwd")
            try:
                with patch.dict(os.environ, {"PATH": listed}):
                    self.assertEqual(host_tool("tool"), str(root / "bin" / filename))
                    self.assertEqual(program("tool"), str(root / "bin" / filename))
                with patch.dict(os.environ, {"PATH": os.pathsep.join([".", "relative"])}):
                    self.assertIsNone(host_tool("tool"))
                    with self.assertRaisesRegex(RuntimeError, "tool executable unavailable"):
                        program("tool")
            finally:
                os.chdir(previous)

    def test_a_folder_named_like_a_program_is_skipped(self):
        """Mutation testing: a folder carries the search bit, so it must also be a file."""
        filename = "tool.cmd" if os.name == "nt" else "tool"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first" / filename).mkdir(parents=True)
            (root / "second").mkdir()
            (root / "second" / filename).write_text("", encoding="utf-8")
            (root / "second" / filename).chmod(0o755)
            listed = os.pathsep.join([str(root / "first"), str(root / "second")])
            with patch.dict(os.environ, {"PATH": listed}):
                self.assertEqual(host_tool("tool"), str(root / "second" / filename))

    def test_no_path_variable_finds_no_program(self):
        with patch.dict(os.environ):
            os.environ.pop("PATH", None)
            self.assertIsNone(host_tool("git"))

    @unittest.skipIf(os.name == "nt", "simulates the Windows lookup with POSIX file names")
    def test_windows_lookup_adds_pathext_suffixes_only_to_a_bare_name(self):
        """Mutation testing: the Windows branch ran only on Windows CI, never under mutmut."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for filename in ("tool.xyz", "tool.bat", "solo.com", "Named.Cmd"):
                (folder / filename).write_text("", encoding="utf-8")
                (folder / filename).chmod(0o755)
            with patch.object(isolated_runner.os, "name", "nt"):
                # A POSIX folder has no drive, so the drive-less PATH guard skips it.
                with patch.dict(os.environ, {"PATH": directory, "PATHEXT": ".XYZ;.BAT;.CMD"}):
                    self.assertIsNone(host_tool("tool"))
                # Give every folder a drive so the PATHEXT handling itself is tested.
                with patch.object(isolated_runner.os.path, "splitdrive", lambda path: ("C:", path)):
                    with patch.dict(os.environ, {"PATH": directory, "PATHEXT": ".XYZ;.BAT;.CMD"}):
                        self.assertEqual(host_tool("tool"), str(folder / "tool.xyz"))
                        self.assertEqual(host_tool("Named.Cmd"), str(folder / "Named.Cmd"))
                        self.assertIsNone(host_tool("solo"))
                    with patch.dict(os.environ, {"PATH": directory}):
                        os.environ.pop("PATHEXT", None)
                        self.assertEqual(host_tool("solo"), str(folder / "solo.com"))
                        self.assertEqual(host_tool("tool"), str(folder / "tool.bat"))

    def test_collection_checks_refuse_a_host_that_is_not_linux(self):
        """Review round 6: the container probes take a host path and process ID, which
        name nothing inside the Linux container from a Windows or macOS host."""
        import collection_checks

        argv = ["collection_checks.py", "--python-version", "3.11", "--output", "unused"]
        created = AssertionError("collection_checks went on to create its output")
        with patch.object(sys, "argv", argv), patch.object(sys, "platform", "win32"):
            with patch.object(Path, "mkdir", side_effect=created):
                with self.assertRaisesRegex(SystemExit, "Linux host"):
                    collection_checks.main()

    def test_checked_returns_at_its_timeout_when_a_grandchild_holds_the_pipe(self):
        """Review round 6 (C4): on Windows, subprocess.run reads the pipes to their end
        after the kill, so a launcher's child (Git for Windows' cmd\\git.exe, a Docker
        CLI plugin) kept checked() waiting until that child exited."""
        script = (
            "import subprocess, sys, time; "
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(15)'], "
            "stdout=sys.stdout, stderr=sys.stderr); time.sleep(60)"
        )
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            isolated_runner.checked([sys.executable, "-c", script], timeout=2)
        self.assertLess(time.monotonic() - started, 10)

    def test_a_container_listing_ended_by_a_signal_never_counts_as_removed(self):
        """Review round 18 (R18A-T1), P1: a program that a signal ends exits negative on
        POSIX and may print nothing. checked() was tested only with positive statuses,
        so `returncode > 0` passed the suites, and then a killed `docker container ls`
        (no output) verified the removal and collection started."""

        def docker(argv, **kwargs):
            status = -9 if "ls" in argv else 0
            return subprocess.CompletedProcess(argv, status, "", "")

        with (
            patch("isolated_runner.program", return_value=str(Path("bin", "docker"))),
            patch("isolated_runner.run_captured", side_effect=docker),
            self.assertRaises(RuntimeError) as caught,
        ):
            isolated_runner.remove_container("invest-audit-" + "0" * 32, {})
        self.assertEqual(str(caught.exception), "docker exited -9: ")

    def test_every_host_program_runs_through_the_bounded_helper(self):
        """Review round 6 (C4): the image build (a Docker CLI plugin), the Git object
        reads, the tree listing and the container removal called subprocess.run
        directly, so on Windows their timeouts could wait for a grandchild too."""
        import ast

        tree = ast.parse(Path(isolated_runner.__file__).read_text(encoding="utf-8"))
        direct = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "run"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "subprocess"
        ]
        self.assertEqual(direct, [], "lines that call subprocess.run directly")

    def test_bounded_helper_ends_its_program_when_the_wait_is_interrupted(self):
        """Review round 7: subprocess.run killed its program on any exception, such as
        KeyboardInterrupt; run_captured killed it only at its timeout."""
        made = []

        class Interrupted(subprocess.Popen):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                made.append(self)

            def communicate(self, *args, **kwargs):
                raise KeyboardInterrupt

        with patch.object(isolated_runner.subprocess, "Popen", Interrupted):
            with self.assertRaises(KeyboardInterrupt):
                isolated_runner.run_captured(
                    [sys.executable, "-c", "import time; time.sleep(60)"], timeout=60
                )
        try:
            self.assertIsNotNone(made[0].returncode, "the program still runs")
        finally:
            if made[0].poll() is None:
                made[0].kill()
                made[0].wait()

    def test_bounded_helper_returns_at_its_timeout_while_input_is_unread(self):
        """Review round 7: Python 3.11 on Windows writes the input before it starts
        timing, so a program that stopped reading its input (git cat-file with a
        request larger than the pipe) kept run_captured waiting past its timeout."""
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            isolated_runner.run_captured(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                input=b"x" * (1 << 20),
                timeout=2,
            )
        self.assertLess(time.monotonic() - started, 10)

    def test_bounded_helper_passes_input_and_keeps_bytes(self):
        echo = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1])"
        result = isolated_runner.run_captured(
            [sys.executable, "-c", echo], input=b"ab\x00", timeout=60
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"\x00ba", b""))

    @unittest.skipUnless(os.name == "nt", "a Windows path without a drive")
    def test_ca_bundle_ignores_a_file_at_the_current_drive_root(self):
        """Review round 6 (C2): "/etc/ssl/certs/..." names a folder on the current drive
        on Windows, where any local user may create it."""
        planted = Path(os.path.abspath("/etc/ssl/certs/ca-certificates.crt"))
        created = not planted.exists()
        if created:
            planted.parent.mkdir(parents=True, exist_ok=True)
            planted.write_text(
                "-----BEGIN CERTIFICATE-----\nplanted\n-----END CERTIFICATE-----\n",
                encoding="ascii",
            )
        try:
            with tempfile.TemporaryDirectory() as directory:
                try:
                    chosen = ca_bundle(Path(directory))
                except RuntimeError:
                    chosen = None
                self.assertNotEqual(chosen and Path(chosen).resolve(), planted.resolve())
        finally:
            if created:
                planted.unlink()

    @unittest.skipUnless(os.name == "nt", "a Windows path without a drive")
    def test_host_tools_never_come_from_a_path_entry_without_a_drive(self):
        """Review round 6 (C3): Python 3.11 calls "\\tools" absolute, yet it names a
        folder at the current drive's root."""
        folder = Path(os.path.abspath("\\audit-test-tools-" + uuid.uuid4().hex))
        folder.mkdir()
        try:
            (folder / "docker.exe").write_bytes(b"")
            with patch.dict(os.environ, {"PATH": "\\" + folder.name}):
                self.assertIsNone(host_tool("docker"))
        finally:
            (folder / "docker.exe").unlink()
            folder.rmdir()

    def test_ordinary_paths_are_listed_in_order(self):
        rows = [("100644", "blob", "README.md"), ("100755", "blob", "tools/run.sh")]
        self.assertEqual(
            source_entries(listing(*rows)),
            [("README.md", "100644", BLOB), ("tools/run.sh", "100755", BLOB)],
        )

    def test_paths_other_hosts_would_read_differently_are_refused(self):
        paths = (
            "CON",
            "dir/nul.txt",
            "trailing.",
            "dir./file",
            "a:b",
            "back\\slash",
            "a\nb",
            "a\tb",
        )
        for path in paths:
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, "not portable"):
                    source_entries(listing(("100644", "blob", path)))
        with self.assertRaisesRegex(ValueError, "not valid UTF-8"):
            source_entries(listing(("100644", "blob", b"bad-\xff")))

    def test_links_and_submodules_are_refused(self):
        for mode, kind in (("120000", "blob"), ("160000", "commit"), ("100664", "blob")):
            with self.subTest(mode=mode):
                with self.assertRaisesRegex(ValueError, "ordinary tracked files"):
                    source_entries(listing((mode, kind, "item")))

    def test_case_clashes_are_refused(self):
        for pair in (("Readme", "README"), ("a", "A/b"), ("Dir/x", "dir/y")):
            with self.subTest(pair=pair):
                rows = [("100644", "blob", path) for path in pair]
                with self.assertRaisesRegex(ValueError, "clash when case is ignored"):
                    source_entries(listing(*rows))
        rows = [("100644", "blob", "dir/x"), ("100644", "blob", "dir/y")]
        self.assertEqual(len(source_entries(listing(*rows))), 2)

    def test_missing_object_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            source, _ = fixture_repository(Path(directory), {"a.txt": b"a\n"})
            with self.assertRaisesRegex(ValueError, "missing or not a blob"):
                read_blobs(source, ["1" * 40])
            self.assertEqual(read_blobs(source, [blob_digest(b"a\n")]), [b"a\n"])
            self.assertEqual(read_blobs(source, []), [])

    def test_docker_always_targets_the_local_daemon(self):
        with patch("isolated_runner.host_tool", return_value="/abs/docker"):
            command = docker_command("info")
        self.assertEqual(command[0], "/abs/docker")
        expected = (
            "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
        )
        self.assertEqual(command[1:], [f"--host={expected}", "info"])

    def test_container_user_is_never_root(self):
        uid, gid = container_user()
        self.assertGreater(uid, 0)
        self.assertGreater(gid, 0)
        if os.name == "nt":
            self.assertEqual((uid, gid), (65534, 65534))

    def test_ca_bundle_prefers_the_system_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "system.pem"
            bundle.write_text("-----BEGIN CERTIFICATE-----\n", encoding="ascii")
            with patch.object(isolated_runner, "SYSTEM_CA_BUNDLE", str(bundle)):
                self.assertEqual(ca_bundle(Path(directory)), bundle)

    def test_a_ca_bundle_path_docker_would_split_is_copied_into_the_output(self):
        """Review round 13 (R13C-F2): `--secret id=proxy_ca,src=<path>` is comma-separated,
        so a CA file under a folder named "certs,corp" (SSL_CERT_FILE, tried first on
        Windows) split the secret and the build failed after staging."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "certs,corp"
            folder.mkdir()
            bundle = folder / "ca.pem"
            bundle.write_text("-----BEGIN CERTIFICATE-----\n", encoding="ascii")
            output = Path(directory) / "output"
            output.mkdir()
            paths = isolated_runner.ssl.DefaultVerifyPaths(
                str(bundle), None, "SSL_CERT_FILE", str(bundle), "SSL_CERT_DIR", None
            )
            with (
                patch.object(isolated_runner, "SYSTEM_CA_BUNDLE", None),
                patch.object(isolated_runner.ssl, "get_default_verify_paths", return_value=paths),
            ):
                chosen = ca_bundle(output)
            self.assertNotIn(",", str(chosen))
            self.assertEqual(chosen.parent, output)
            self.assertEqual(chosen.read_bytes(), bundle.read_bytes())

    @unittest.skipUnless(os.name == "nt", "the Windows certificate store")
    def test_the_windows_store_export_keeps_only_server_roots_once(self):
        """Mutation testing (round 13): the export's store names, encoding and trust
        filter, and its file, could change and the Windows test only saw a PEM start.
        The image build must trust exactly the X.509 entries of ROOT and CA that are
        trusted for every purpose or for server authentication, each once."""
        server, email = isolated_runner.SERVER_AUTH, "1.3.6.1.5.5.7.3.4"
        stores = {
            "ROOT": [
                (b"root-all", "x509_asn", True),
                (b"root-server", "x509_asn", {server, email}),
                (b"root-email", "x509_asn", {email}),
                (b"root-pkcs7", "pkcs_7_asn", True),
                (b"root-all", "x509_asn", True),
            ],
            "CA": [(b"ca-server", "x509_asn", {server}), (b"root-server", "x509_asn", True)],
        }
        paths = isolated_runner.ssl.DefaultVerifyPaths(None, None, None, None, None, None)
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(isolated_runner, "SYSTEM_CA_BUNDLE", None),
                patch.object(isolated_runner.ssl, "get_default_verify_paths", return_value=paths),
                patch.object(
                    isolated_runner.ssl, "enum_certificates", stores.__getitem__, create=True
                ),
            ):
                exported = ca_bundle(Path(directory))
            self.assertEqual(exported, Path(directory) / "build-ca-bundle.pem")
            expected = "".join(
                isolated_runner.ssl.DER_cert_to_PEM_cert(der)
                for der in (b"root-all", b"root-server", b"ca-server")
            )
            self.assertEqual(exported.read_bytes(), expected.encode("ascii"))

    def test_ca_bundle_without_any_source(self):
        paths = isolated_runner.ssl.DefaultVerifyPaths(None, None, None, None, None, None)
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(isolated_runner, "SYSTEM_CA_BUNDLE", str(Path(directory) / "none")),
                patch.object(isolated_runner.ssl, "get_default_verify_paths", return_value=paths),
            ):
                if os.name == "nt":  # the Windows certificate store is exported as PEM
                    exported = ca_bundle(Path(directory))
                    text = exported.read_text(encoding="ascii")
                    self.assertTrue(text.startswith("-----BEGIN CERTIFICATE-----\n"))
                    self.assertNotIn("\r", text)
                else:
                    with self.assertRaisesRegex(RuntimeError, "No CA bundle"):
                        ca_bundle(Path(directory))

    def test_container_removal_is_forced_and_verified_among_stopped_containers(self):
        """Review round 19 (R19A-T1), P1: only the listing's exit status and output were
        tested, so leaving out the forced removal, its --force or its timeout, the
        listing's --all (Docker lists a stopped container only with it), its anchored
        name filter, or the cleaned environment of either call passed every suite."""
        calls = []

        def docker(argv, **kwargs):
            calls.append((list(argv), kwargs))
            return subprocess.CompletedProcess(argv, 0, "", "")

        name = "invest-audit-" + "0" * 32
        env = {"AUDIT_HOST_CANARY": "NON_SECRET_HOST_ENV_FIXTURE"}
        with (
            patch("isolated_runner.program", return_value="/abs/docker"),
            patch("isolated_runner.run_captured", side_effect=docker),
        ):
            self.assertIs(isolated_runner.remove_container(name, env), True)
        host = f"--host={isolated_runner.DOCKER_ENDPOINT}"
        self.assertEqual(
            [argv for argv, _ in calls],
            [
                ["/abs/docker", host, "container", "rm", "--force", name],
                [
                    "/abs/docker",
                    host,
                    "container",
                    "ls",
                    "--all",
                    "--filter",
                    f"name=^/{name}$",
                    "--format",
                    "{{.ID}}",
                ],
            ],
        )
        for argv, kwargs in calls:
            with self.subTest(step=argv[3]):
                self.assertIs(kwargs.get("env"), env)
                self.assertEqual(kwargs.get("timeout"), 30)

    @unittest.skipIf(os.name == "nt", "Windows has no executable bit")
    def test_a_file_without_the_executable_bit_is_skipped(self):
        """Review round 19 (R19A-T2): no test had a non-executable file of a program's
        name ahead of the real one, so dropping the X_OK check passed the suites (the
        runner then failed to start the shadowing file instead of using the program)."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder, mode in (("first", 0o644), ("second", 0o755)):
                (root / folder).mkdir()
                (root / folder / "tool").write_text("", encoding="utf-8")
                (root / folder / "tool").chmod(mode)
            listed = os.pathsep.join([str(root / "first"), str(root / "second")])
            with patch.dict(os.environ, {"PATH": listed}):
                self.assertEqual(host_tool("tool"), str(root / "second" / "tool"))

    @unittest.skipIf(os.name == "nt", "simulates the Windows lookup with POSIX file names")
    def test_windows_lookup_never_takes_a_bare_name_without_a_listed_suffix(self):
        """Review round 19 (R19A-T2): a file named exactly like the program but without a
        PATHEXT suffix (CreateProcess would append .exe to it) was never in a test folder,
        so also trying the bare name first passed the suites."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for filename in ("tool", "tool.bat"):
                (folder / filename).write_text("", encoding="utf-8")
                (folder / filename).chmod(0o755)
            with (
                patch.object(isolated_runner.os, "name", "nt"),
                patch.object(isolated_runner.os.path, "splitdrive", lambda path: ("C:", path)),
                patch.dict(os.environ, {"PATH": directory, "PATHEXT": ".BAT"}),
            ):
                self.assertEqual(host_tool("tool"), str(folder / "tool.bat"))

    def test_an_image_id_with_trailing_text_is_refused(self):
        """Review round 19 (R19A-T2): only a tag was tested, so matching the image ID's
        start instead of all of it passed the suites."""
        for image in ("sha256:" + "0" * 64 + "-mutable", "sha256:" + "0" * 64 + "\n"):
            with self.subTest(image=image), self.assertRaises(ValueError) as caught:
                execution_command(image, "/tmp/a", "/tmp/b", "/tmp/c", None, None, 1, 1)
            self.assertEqual(
                str(caught.exception), "Execution requires a recorded immutable image ID"
            )

    def test_a_file_and_a_folder_of_the_same_name_are_refused_as_listed(self):
        """Review round 19 (R19A-T2): a crafted tree can hold a file and a folder of the
        same name. Only names differing in case were tested, so dropping the file/folder
        kind from the clash check passed the suites (the refusal then came only while
        writing, as an alias on this host)."""
        rows = [("100644", "blob", "a"), ("100644", "blob", "a/b")]
        with self.assertRaises(ValueError) as caught:
            source_entries(listing(*rows))
        self.assertEqual(str(caught.exception), "Source paths clash when case is ignored: a/b")

    def test_host_uv_has_a_timeout(self):
        """Review round 19 (R19A-T3): no test reached host_uv's timeout, so dropping it
        passed the suites and a hanging uv would hold the runner past every deadline."""
        with patch("isolated_runner.checked", return_value="") as called:
            flags = ["--no-config", "--offline", "--no-build", "--no-python-downloads"]
            isolated_runner.host_uv(["/abs/uv", "lock", *flags])
        self.assertEqual(called.call_args.kwargs, {"timeout": 600})

    def test_host_uv_without_any_one_safety_flag_is_a_q5_violation(self):
        """ChatGPT's INV-PR42-O2: Q5 names four flags since round 19, but the suites only
        ran callers that pass all four, so dropping one flag from the check passed them.
        Each missing flag must be named in the violation, before uv runs."""
        flags = ["--no-config", "--offline", "--no-build", "--no-python-downloads"]
        with patch.dict(os.environ, {"CONTRACT_CHECKS": "1"}):
            for missing in flags:
                with self.subTest(missing=missing):
                    argv = ["/abs/uv", "lock", *[flag for flag in flags if flag != missing]]
                    with patch("isolated_runner.checked") as called:
                        with self.assertRaises(ContractViolation) as caught:
                            isolated_runner.host_uv(argv)
                    self.assertEqual(str(caught.exception), f"Q5: host uv ran without {missing}")
                    called.assert_not_called()
            with patch("isolated_runner.checked", return_value="") as called:
                isolated_runner.host_uv(["/abs/uv", "lock", *flags])
            called.assert_called_once()

    def test_a_folder_where_a_ca_bundle_is_expected_is_skipped(self):
        """Review round 19 (R19A-T2): only files were tested, so accepting any existing
        path passed the suites; a folder would reach the build's secret and fail it."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "system.pem"
            folder.mkdir()
            bundle = Path(directory) / "python.pem"
            bundle.write_text("-----BEGIN CERTIFICATE-----\n", encoding="ascii")
            paths = isolated_runner.ssl.DefaultVerifyPaths(
                str(bundle), None, "SSL_CERT_FILE", str(bundle), "SSL_CERT_DIR", None
            )
            with (
                patch.object(isolated_runner, "SYSTEM_CA_BUNDLE", str(folder)),
                patch.object(isolated_runner.ssl, "get_default_verify_paths", return_value=paths),
            ):
                self.assertEqual(ca_bundle(Path(directory)), bundle)

    def test_a_docker_daemon_query_that_times_out_blocks_as_unreachable(self):
        """Review round 19 (R19A-T3): only a failing `docker info` was tested, so catching
        RuntimeError alone passed the suites, and a hanging daemon then ended in a
        traceback with no runner.json instead of the documented blocked result."""
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            argv = ["isolated_runner.py", "--source", directory, "--expected-sha", "0" * 40]
            argv += ["--python-version", "3.11", "--output", str(output)]
            hung = subprocess.TimeoutExpired(["docker", "info"], 60)
            with (
                patch.object(sys, "argv", argv),
                patch("isolated_runner.host_tool", return_value="/abs/docker"),
                patch("isolated_runner.checked", side_effect=hung) as called,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(isolated_runner.main(), 2)
            self.assertEqual(called.call_args.kwargs["timeout"], 60)
            report = json.loads((output / "results/runner.json").read_text("utf-8"))
            self.assertEqual(report, {"status": "blocked", "reason": "Docker daemon unreachable"})
            self.assertFalse((output / "verified-source").exists())


FIXTURE_GIT = dict(
    os.environ,
    GIT_AUTHOR_NAME="Audit Fixture",
    GIT_AUTHOR_EMAIL="audit@example.invalid",
    GIT_COMMITTER_NAME="Audit Fixture",
    GIT_COMMITTER_EMAIL="audit@example.invalid",
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_CONFIG_NOSYSTEM="1",
)


def git_in(repo, *args, data=None, env=None):
    return (
        subprocess.run(
            ["git", "-C", str(repo), *args],
            input=data,
            env=env or FIXTURE_GIT,
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )


def write_tree(repo, node):
    """Write nested {name: bytes or dict} into the object store; return the tree ID."""
    rows = []
    for name, value in sorted(node.items()):
        if isinstance(value, dict):
            rows.append(f"040000 tree {write_tree(repo, value)}\t{name}")
        else:
            digest = git_in(repo, "hash-object", "-w", "--stdin", data=value)
            rows.append(f"100644 blob {digest}\t{name}")
    return git_in(repo, "mktree", data=("\n".join(rows) + "\n").encode())


def crafted_commit(root, files):
    """A repository whose checked-out HEAD is a commit built straight from ``files``.

    ``git add`` refuses paths such as ``.git/index``; a commit made with plumbing
    holds them, and a fetched commit could too.
    """
    repo = root / "crafted"
    git_in(root, "init", "-q", str(repo))
    commit = git_in(repo, "commit-tree", "-m", "crafted", write_tree(repo, files))
    git_in(repo, "update-ref", "refs/heads/main", commit)
    git_in(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    return repo, commit


class StagingSafetyTests(unittest.TestCase):
    """Review round 1 findings R3-1 to R3-3: staging must stage exactly the commit."""

    def test_commit_cannot_run_a_host_command_while_staging(self):
        """R3-1: committed .git/commondir pointed Git at committed config (fsmonitor)."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "MARKER"
            empty_index = root / "empty-index"
            git_in(root, "init", "-q", str(root / "scratch"))
            git_in(
                root / "scratch",
                "read-tree",
                "--empty",
                env=dict(FIXTURE_GIT, GIT_INDEX_FILE=str(empty_index)),
            )
            repo, commit = crafted_commit(
                root,
                {
                    ".git": {"commondir": b"../evil\n", "index": empty_index.read_bytes()},
                    "evil": {
                        "config": b"[core]\n\trepositoryformatversion = 0\n"
                        b"\tbare = false\n\tfsmonitor = sh evil/fsm.sh\n",
                        "fsm.sh": f'echo ran > "{marker.as_posix()}"\n'.encode(),
                        "objects": {"info": {"alternates": b"../../.git/objects\n"}},
                        "refs": {"keep": b""},
                    },
                    "README": b"ordinary\n",
                },
            )
            with self.assertRaisesRegex(ValueError, "Git metadata"):
                stage_source(repo, root / "staged", commit)
            self.assertFalse(marker.exists(), "the host ran a command from the commit")

    def test_paths_with_spaces_stage_at_the_committed_path(self):
        """Mutation testing: a path must be split only at "/", never at whitespace."""
        files = {"dir name/file name.txt": b"spaced\n", "top level.txt": b"top\n"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, files)
            stage_source(source, root / "staged", revision)
            for name, payload in files.items():
                self.assertEqual((root / "staged" / name).read_bytes(), payload)

    def test_staged_files_keep_the_committed_modes(self):
        """Mutation testing: nothing checked the staged file modes or Git's filemode."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, _ = fixture_repository(root, {"run.sh": b"#!/bin/sh\n", "data.txt": b"x\n"})
            git_in(source, "update-index", "--chmod=+x", "run.sh")
            git_in(source, "commit", "-qm", "executable")
            revision = git_in(source, "rev-parse", "HEAD")
            stage_source(source, root / "staged", revision)
            config = (root / "staged/.git/config").read_text(encoding="utf-8")
            self.assertIn(f"filemode = {'false' if os.name == 'nt' else 'true'}\n", config)
            if os.name != "nt":  # Windows has no executable bit
                self.assertEqual(stat.S_IMODE((root / "staged/run.sh").stat().st_mode), 0o755)
                self.assertEqual(stat.S_IMODE((root / "staged/data.txt").stat().st_mode), 0o644)

    def test_only_object_files_reach_the_staged_object_store(self):
        """Mutation testing: other files in the object store must stay behind."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            objects = source / ".git/objects"
            for stray in ("info/stray", "pack/notes.txt"):
                (objects / stray).parent.mkdir(exist_ok=True)
                (objects / stray).write_text("not an object\n", encoding="utf-8")
            stage_source(source, root / "staged", revision)
            staged = root / "staged/.git/objects"
            copied = {p.relative_to(staged).as_posix() for p in staged.rglob("*") if p.is_file()}
            self.assertTrue(copied)
            self.assertFalse({"info/stray", "pack/notes.txt"} & copied)

    def test_only_objects_the_commit_reaches_are_staged(self):
        """Review round 12 (R12A-S1): every loose object and pack of the source's store
        was copied into the staged .git, which the container mounts at /input, so a
        stash with an untracked .env, a blob once added and then unstaged, and an
        unpushed branch reached the audited code (generated canaries here)."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, first = fixture_repository(root, {"a.txt": b"one\n"})
            (source / "a.txt").write_bytes(b"two\n")
            git_in(source, "commit", "-qam", "second")
            revision = git_in(source, "rev-parse", "HEAD")
            canaries = {kind: f"CANARY_{kind}_{uuid.uuid4().hex}" for kind in ("add", "stash")}
            (source / "secret.env").write_text(canaries["add"], encoding="utf-8")
            git_in(source, "add", "secret.env")
            git_in(source, "rm", "-q", "--cached", "secret.env")
            (source / "secret.env").unlink()
            (source / ".env").write_text(canaries["stash"], encoding="utf-8")
            git_in(source, "stash", "push", "-q", "-u")
            canaries["branch"] = f"CANARY_branch_{uuid.uuid4().hex}"
            branch = git_in(
                source,
                "commit-tree",
                "-p",
                revision,
                "-m",
                "private",
                write_tree(source, {"notes.txt": canaries["branch"].encode()}),
            )
            git_in(source, "update-ref", "refs/heads/private", branch)
            staged = root / "staged"
            stage_source(source, staged, revision)
            every = subprocess.run(
                ["git", "-C", str(staged), "cat-file", "--batch-all-objects", "--batch"],
                env=FIXTURE_GIT,
                capture_output=True,
                check=True,
            ).stdout
            for kind, value in canaries.items():
                with self.subTest(kind=kind):
                    self.assertFalse(value.encode() in every, f"{kind} object staged")
            self.assertEqual(git_in(staged, "rev-list", "HEAD").split(), [revision, first])
            self.assertEqual(git_in(staged, "status", "--porcelain"), "")

    def test_staging_never_writes_into_the_source_object_store(self):
        """Review round 13 (R13A-X1): `git pack-objects <base>` run in the source makes
        its pack as a temporary file in the source's own object store and then renames
        it to <base> in the staged copy, so a checkout the host user cannot write was
        refused, and an --output on another file system or drive failed (EXDEV) and
        left the temporary pack in the source."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            store = source / ".git/objects"
            folders = [store, *(path for path in store.rglob("*") if path.is_dir())]
            modes = {folder: stat.S_IMODE(folder.stat().st_mode) for folder in folders}
            try:
                for folder in folders:
                    folder.chmod(0o555)
                probe = store / "pack" / "probe"
                try:
                    probe.touch()
                except OSError:
                    pass
                else:
                    probe.unlink()
                    self.skipTest("this user can write a read-only folder (root, or Windows)")
                stage_source(source, root / "staged", revision)
            finally:
                for folder, mode in modes.items():
                    folder.chmod(mode)
            staged = root / "staged"
            self.assertEqual(git_in(staged, "rev-list", "HEAD").split(), [revision])
            self.assertEqual(git_in(staged, "status", "--porcelain"), "")

    @unittest.skipUnless(os.name == "nt", "drives exist only on Windows")
    def test_staging_from_another_drive_than_the_output(self):
        """Review round 13 (R13A-X1, Windows side): Git for Windows makes a pack it writes
        to a named file in the source's own store and then moves it, which fails across
        drives; the CI checkout is on D: and the temporary folder on C:, and the verbose
        logs of both windows-2025 jobs show this test as run, not skipped (checked on
        6ff172b, 2026-11-07)."""
        here = Path(__file__).resolve().parent
        with (
            tempfile.TemporaryDirectory() as directory,
            tempfile.TemporaryDirectory(dir=here) as beside,
        ):
            if Path(directory).drive.casefold() == Path(beside).drive.casefold():
                self.skipTest("the checkout and the temporary folder share a drive")
            source, revision = fixture_repository(Path(beside), {"a.txt": b"a\n"})
            staged = Path(directory) / "staged"
            stage_source(source, staged, revision)
            self.assertEqual(git_in(staged, "rev-list", "HEAD").split(), [revision])
            self.assertEqual(git_in(staged, "status", "--porcelain"), "")

    def test_binary_pack_bytes_survive_the_pipe_into_index_pack(self):
        """Review round 13 (R13C-C1): the staged pack goes from pack-objects' output
        through the runner into index-pack's input. A text-mode pipe (a Windows risk)
        would change a CR LF pair or stop at 0x1A; an incompressible blob that holds both
        must reach the staged object store and the staged file unchanged."""
        data = b"\r\n\x1a\x00" * 256 + os.urandom(65536)

        def blob(repo, revision):
            argv = ["git", "-C", str(repo), "cat-file", "blob", f"{revision}:blob.bin"]
            return subprocess.run(argv, env=FIXTURE_GIT, capture_output=True, check=True).stdout

        with tempfile.TemporaryDirectory() as directory:
            source, revision = fixture_repository(Path(directory), {"blob.bin": data})
            committed = blob(source, revision)
            staged = Path(directory) / "staged"
            stage_source(source, staged, revision)
            self.assertEqual(blob(staged, revision), committed)
            self.assertEqual((staged / "blob.bin").read_bytes(), committed)
            self.assertEqual(git_in(staged, "fsck", "--strict", "--no-dangling"), "")

    def test_staging_refusals_name_their_cause_exactly(self):
        """Mutation testing (round 12): the staging refusals were matched as a regex
        search or not at all, so a message with its cause dropped or changed, or Git's
        error text decoded strictly, still passed. The host error line shows them to the
        reader, so they are compared exactly."""
        real_run = isolated_runner.run_captured

        def failing(subcommand):
            def run(argv, **kwargs):
                if subcommand in argv:
                    return subprocess.CompletedProcess(argv, 128, b"", b"fatal: bad \xff\n")
                return real_run(argv, **kwargs)

            return run

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            git_dir = Path(git_in(source, "rev-parse", "--path-format=absolute", "--git-dir"))
            store = git_dir / "objects"
            digest = blob_digest(b"a\n")

            def planted(path, make):
                @contextlib.contextmanager
                def change():
                    make(path)
                    try:
                        yield
                    finally:
                        path.unlink()

                return change

            def symlink(path):
                try:
                    path.symlink_to(store / "info")
                except OSError as exc:  # Windows without the privilege
                    self.skipTest(f"symbolic links unavailable: {exc}")

            cases = [
                ("Expected revision must be a full Git SHA", revision[:12], None),
                ("Source HEAD differs from the expected revision", "0" * 40, None),
                (
                    "git exited 128: fatal: bad \ufffd",
                    revision,
                    lambda: patch("isolated_runner.run_captured", side_effect=failing("ls-tree")),
                ),
                (
                    "git exited 128: fatal: bad \ufffd",
                    revision,
                    lambda: patch(
                        "isolated_runner.run_captured", side_effect=failing("pack-objects")
                    ),
                ),
                (
                    "git exited 128: fatal: bad \ufffd",
                    revision,
                    lambda: patch(
                        "isolated_runner.run_captured", side_effect=failing("index-pack")
                    ),
                ),
                (
                    "Source paths alias each other on this host: a.txt",
                    revision,
                    lambda: patch(
                        "isolated_runner.source_entries",
                        return_value=[("a.txt", "100644", digest)] * 2,
                    ),
                ),
                (
                    "Materialize Git objects locally before staging",
                    revision,
                    planted(store / "info/alternates", lambda path: path.write_text("x\n")),
                ),
                ("Symlink in Git object store", revision, planted(store / "link", symlink)),
                (
                    "Invalid shallow-boundary metadata",
                    revision,
                    planted(
                        git_dir / "shallow", lambda path: path.write_text(revision.upper() + "\n")
                    ),
                ),
            ]
            for number, (message, sha, context) in enumerate(cases):
                with self.subTest(message=message, case=number):
                    with context() if context else contextlib.nullcontext():
                        with self.assertRaises((ValueError, RuntimeError)) as caught:
                            stage_source(source, root / f"staged-{number}", sha)
                    self.assertEqual(str(caught.exception), message)

    def test_every_git_call_while_staging_has_a_timeout_and_a_clean_environment(self):
        """Mutation testing (round 12): no test noticed a Git call while staging that
        lost its timeout (a Git that hangs would hang the run) or its environment
        (inherited GIT_* variables point Git at another repository). The calls on the
        staged copy also leave out the host's system and global configuration."""
        calls = []
        real_run = isolated_runner.run_captured

        def record(argv, **kwargs):
            calls.append((list(argv), kwargs))
            return real_run(argv, **kwargs)

        def subcommand(argv):
            rest = argv[1:]
            while rest[0] in ("-C", "-c"):
                rest = rest[2:]
            return rest[0]

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            staged = root / "staged"
            with patch("isolated_runner.run_captured", side_effect=record):
                stage_source(source, staged, revision)
        expected = ["--version", "rev-parse", "ls-tree", "cat-file", "rev-parse"]
        # The staged copy's object set is compared with its own history on every run
        # (round 15, R15A-M1) and its own listing of the commit's tree with the file
        # list (round 17, R17A-X1); the source's listing is the test-mode reference.
        expected += ["pack-objects", "index-pack", "reset", "cat-file", "rev-list", "ls-tree"]
        if isolated_runner.contract.enabled():
            expected += ["rev-list"]
        self.assertEqual([subcommand(argv) for argv, _ in calls], expected)
        for argv, kwargs in calls:
            with self.subTest(argv=argv):
                self.assertEqual(Path(argv[0]).stem.lower(), "git")
                limit = 60 if argv[1:] == ["--version"] else isolated_runner.GIT_TIMEOUT
                self.assertEqual(kwargs.get("timeout"), limit)
                env = kwargs.get("env")
                self.assertIsNotNone(env)
                self.assertEqual(env.get("GIT_NO_REPLACE_OBJECTS"), "1")
                if argv[1:3] == ["-C", str(staged)]:
                    self.assertEqual(
                        (env.get("GIT_CONFIG_NOSYSTEM"), env.get("GIT_CONFIG_GLOBAL")),
                        ("1", os.devnull),
                    )

    def test_a_path_into_the_git_folder_is_refused_even_past_the_name_check(self):
        """Mutation testing (round 12): the staged .git folder is made before any
        committed file is written, so a path into it is refused even if the name check
        missed it; no test noticed when that folder was not made first."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            entry = (".git/config", "100644", blob_digest(b"a\n"))
            staged = root / "staged"
            with patch("isolated_runner.source_entries", return_value=[entry]):
                with self.assertRaisesRegex(
                    ValueError, "^Source paths alias each other on this host: "
                ):
                    stage_source(source, staged, revision)
            self.assertFalse((staged / ".git/config").exists())

    def test_staging_stops_when_git_returns_fewer_blobs_than_it_listed(self):
        """Mutation testing (round 12): nothing noticed when the listed paths and the
        blobs read for them were paired without checking that both lists end together."""
        real = isolated_runner.read_blobs
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n", "b.txt": b"b\n"})
            with patch(
                "isolated_runner.read_blobs",
                side_effect=lambda folder, digests: real(folder, digests)[:-1],
            ):
                with self.assertRaisesRegex(ValueError, r"^zip\(\) argument 2 is shorter"):
                    stage_source(source, root / "staged", revision)

    @unittest.skipUnless(
        isolated_runner.contract.enabled(), "tests a contract check (CONTRACT_CHECKS=1)"
    )
    def test_the_test_mode_reports_each_broken_staging_rule(self):
        """Mutation testing (round 12): no test broke a Q4 check of staging on purpose,
        so a check that lost its condition, rule or message still passed."""
        real_digest, real_blobs, real_checked = (
            isolated_runner.blob_digest,
            isolated_runner.read_blobs,
            isolated_runner.checked,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            private = git_in(
                source,
                "commit-tree",
                "-p",
                revision,
                "-m",
                "private",
                write_tree(source, {"notes.txt": b"private\n"}),
            )
            git_in(source, "update-ref", "refs/heads/private", private)
            digests = iter([True, False])  # the read checks the blob, then the copy

            def wrong_copy(payload):
                return real_digest(payload) if next(digests) else "0" * 40

            def extra_file(folder, wanted):
                (root / f"staged-{number}" / "extra.txt").write_bytes(b"extra\n")
                return real_blobs(folder, wanted)

            def every_ref(argv, **kwargs):
                # The source's listing (the test-mode reference) names every ref; the
                # staged copy still holds exactly the commit's history.
                if "rev-list" in argv and str(source) in argv:
                    argv = [*argv[:-1], "--all", argv[-1]]
                return real_checked(argv, **kwargs)

            cases = [
                ("Q4: a.txt", patch("isolated_runner.blob_digest", side_effect=wrong_copy)),
                (
                    "Q4: staged paths differ",
                    patch("isolated_runner.read_blobs", side_effect=extra_file),
                ),
                (
                    "Q4: staged Git objects differ from the source's listing of the commit's"
                    " history",
                    patch("isolated_runner.checked", side_effect=every_ref),
                ),
            ]
            for number, (message, change) in enumerate(cases):
                with self.subTest(message=message):
                    with change, self.assertRaises(ContractViolation) as caught:
                        stage_source(source, root / f"staged-{number}", revision)
                    self.assertEqual(str(caught.exception), message)

    def test_a_pack_with_more_objects_than_the_history_is_refused(self):
        """Review round 15 (R15A-M1): the staged store is compared with the staged
        copy's own history on every run, not only in test mode (a bent object index
        in the source made pack-objects pack another branch; see the multi-pack-index
        test), so a pack that holds more than the commit reaches is refused."""
        real_run = isolated_runner.run_captured
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            private = git_in(
                source, "commit-tree", "-m", "private", write_tree(source, {"n.txt": b"p\n"})
            )
            git_in(source, "update-ref", "refs/heads/private", private)

            def every_ref(argv, **kwargs):
                if "pack-objects" in argv:
                    argv = [*argv[:-1], "--all", argv[-1]]
                return real_run(argv, **kwargs)

            for mode in ("1", "0"):
                with (
                    self.subTest(CONTRACT_CHECKS=mode),
                    patch.dict(os.environ, {"CONTRACT_CHECKS": mode}),
                    patch("isolated_runner.run_captured", side_effect=every_ref),
                    self.assertRaisesRegex(ValueError, "^Staged Git objects differ"),
                ):
                    stage_source(source, root / f"staged-{mode}", revision)

    def test_a_failed_listing_of_the_staged_history_names_gits_error(self):
        """Review round 16 (R16A-E1): a `rev-list` on the staged copy that fails for a
        reason of its own (memory, a signal, a read error) was reported as "Staged Git
        objects differ from the commit's history", Git's status and words discarded, so
        a reader would look for a corrupted source index instead of the host fault."""
        real_run = isolated_runner.run_captured
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})

            def failing(argv, **kwargs):
                if "rev-list" in argv and any(
                    str(item).startswith(str(root / "staged-")) for item in argv[:3]
                ):
                    stderr = b"fatal: Out of memory, malloc failed (tried to allocate 1 \xff)\n"
                    return subprocess.CompletedProcess(argv, 128, b"", stderr)
                return real_run(argv, **kwargs)

            # One staged folder per mode: Git writes the staged pack index read-only,
            # and Windows refuses shutil.rmtree on it (the temporary directory's own
            # cleanup clears the attribute).
            for mode in ("1", "0"):
                with (
                    self.subTest(CONTRACT_CHECKS=mode),
                    patch.dict(os.environ, {"CONTRACT_CHECKS": mode}),
                    patch("isolated_runner.run_captured", side_effect=failing),
                    self.assertRaises(ValueError) as caught,
                ):
                    stage_source(source, root / f"staged-{mode}", revision)
                self.assertEqual(
                    str(caught.exception),
                    "Staged Git history could not be listed: git exited 128: "
                    "fatal: Out of memory, malloc failed (tried to allocate 1 \ufffd)",
                )

    def test_a_failed_listing_of_the_staged_tree_names_gits_error(self):
        """Review round 17 (mutation testing after R17A-X1): the staged copy's own
        `ls-tree`, whose listing must equal the source's, can fail for a reason of its
        own like the `rev-list` above; its error branch had no test, so ten mutants of
        the message it raises survived the suites."""
        real_run = isolated_runner.run_captured
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})

            def failing(argv, **kwargs):
                if "ls-tree" in argv and any(
                    str(item).startswith(str(root / "staged-")) for item in argv[:3]
                ):
                    stderr = b"fatal: unable to read tree (1 \xff)\n"
                    return subprocess.CompletedProcess(argv, 128, b"", stderr)
                return real_run(argv, **kwargs)

            for mode in ("1", "0"):
                with (
                    self.subTest(CONTRACT_CHECKS=mode),
                    patch.dict(os.environ, {"CONTRACT_CHECKS": mode}),
                    patch("isolated_runner.run_captured", side_effect=failing),
                    self.assertRaises(ValueError) as caught,
                ):
                    stage_source(source, root / f"staged-{mode}", revision)
                self.assertEqual(
                    str(caught.exception),
                    "Staged Git tree could not be listed: git exited 128: "
                    "fatal: unable to read tree (1 \ufffd)",
                )

    def test_a_listing_killed_by_a_signal_names_the_signal(self):
        """Review round 18 (R18A-T1): a listing that a signal ends has a negative exit
        status on POSIX and may print nothing. The tests above pinned only 128, so a
        check written as `returncode > 0` passed the suites and read such a host fault
        as a bent source index ("Staged Git objects differ...", "Staged Git tree
        differs..."), the misreport round 16 fixed."""
        real_run = isolated_runner.run_captured
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n", "d/b.txt": b"b\n"})
            cases = {
                "source ls-tree": (
                    lambda argv: "ls-tree" in argv and argv[2] == str(source),
                    RuntimeError,
                    "git exited -9: ",
                ),
                "staged rev-list": (
                    lambda argv: "rev-list" in argv and argv[2].startswith(str(root / "staged-")),
                    ValueError,
                    "Staged Git history could not be listed: git exited -9: ",
                ),
                "staged ls-tree": (
                    lambda argv: "ls-tree" in argv and argv[2].startswith(str(root / "staged-")),
                    ValueError,
                    "Staged Git tree could not be listed: git exited -9: ",
                ),
            }
            for number, (case, (matches, kind, message)) in enumerate(cases.items()):

                def killed(argv, matches=matches, **kwargs):
                    if matches([str(item) for item in argv]):
                        return subprocess.CompletedProcess(argv, -9, b"", b"")
                    return real_run(argv, **kwargs)

                for mode in ("1", "0"):
                    with (
                        self.subTest(case, CONTRACT_CHECKS=mode),
                        patch.dict(os.environ, {"CONTRACT_CHECKS": mode}),
                        patch("isolated_runner.run_captured", side_effect=killed),
                        self.assertRaises(kind) as caught,
                    ):
                        stage_source(source, root / f"staged-{number}-{mode}", revision)
                    self.assertEqual(str(caught.exception), message)

    def test_a_path_query_or_pack_step_killed_by_a_signal_names_the_signal(self):
        """Review round 19 (R19A-T4): round 18 pinned negative statuses for the listings,
        checked() and read_blobs, not for checked_path or the two pack steps, so
        `returncode > 0` there still passed every suite: a killed path query (no output)
        read as "No Git object store in the common Git folder: ." (the current folder),
        and a killed pack-objects or index-pack surfaced as the next Git step's error."""
        real_run = isolated_runner.run_captured
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n", "d/b.txt": b"b\n"})
            # checked_path names the program file (git.exe on Windows); the pack steps say git.
            program_name = Path(isolated_runner.program("git")).name
            cases = {
                "common Git folder query": (
                    lambda argv: "--git-common-dir" in argv,
                    f"{program_name} exited -9: ",
                ),
                "pack-objects": (lambda argv: "pack-objects" in argv, "git exited -9: "),
                "index-pack": (lambda argv: "index-pack" in argv, "git exited -9: "),
            }
            for number, (case, (matches, message)) in enumerate(cases.items()):

                def killed(argv, matches=matches, **kwargs):
                    if matches([str(item) for item in argv]):
                        return subprocess.CompletedProcess(argv, -9, b"", b"")
                    return real_run(argv, **kwargs)

                for mode in ("1", "0"):
                    with (
                        self.subTest(case, CONTRACT_CHECKS=mode),
                        patch.dict(os.environ, {"CONTRACT_CHECKS": mode}),
                        patch("isolated_runner.run_captured", side_effect=killed),
                        self.assertRaises(RuntimeError) as caught,
                    ):
                        stage_source(source, root / f"killed-{number}-{mode}", revision)
                    self.assertEqual(str(caught.exception), message)

    @unittest.skipUnless(os.name == "nt", "the legacy file-name encoding exists only on Windows")
    def test_a_checkout_under_a_non_ascii_folder_stages_with_the_legacy_encoding(self):
        """Review round 12 (R12C-C1): with PYTHONLEGACYWINDOWSFSENCODING=1, os.fsdecode
        reads bytes in the ANSI code page, while Git for Windows prints the common Git
        folder in UTF-8, so a checkout under a folder named with an accented letter was
        refused as having no Git object store."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory, "Jos\u00e9")
            root.mkdir()
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            staged = Path(directory, "staged")
            code = (
                "import sys\n"
                "from pathlib import Path\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "from isolated_runner import stage_source\n"
                "stage_source(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])\n"
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    code,
                    str(Path(__file__).resolve().parent),
                    str(source),
                    str(staged),
                    revision,
                ],
                env=dict(os.environ, PYTHONLEGACYWINDOWSFSENCODING="1"),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((staged / "a.txt").read_bytes(), b"a\n")

    def test_filters_from_host_git_configuration_never_run_while_staging(self):
        """Mutation testing: the staged index reset must not read the host user's global
        configuration, where a filter that the commit's .gitattributes names would run."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker, home = root / "filter-ran", root / "home"
            home.mkdir()
            script = root / "probe_filter.py"
            script.write_text(
                "import pathlib, sys\n"
                "pathlib.Path(sys.argv[1]).touch()\n"
                "sys.stdout.buffer.write(sys.stdin.buffer.read())\n",
                encoding="utf-8",
            )
            quoted = " ".join(
                f'"{Path(item).as_posix()}"' for item in (sys.executable, script, marker)
            )
            (home / ".gitconfig").write_text(
                f'[filter "probe"]\n\tclean = {quoted}\n', encoding="utf-8"
            )
            files = {".gitattributes": b"* filter=probe\n", "a.txt": b"a\n"}
            source, revision = fixture_repository(root, files)
            host = {"HOME": str(home), "XDG_CONFIG_HOME": str(root / "xdg")}
            with patch.dict(os.environ, host):
                stage_source(source, root / "staged", revision)
            self.assertFalse(marker.exists(), "a host Git filter ran during staging")
            # The probe works: the same reset with the host configuration runs it.
            (root / "staged/.git/index").unlink()
            git_in(
                root / "staged", "reset", "-q", "--mixed", revision, env=dict(os.environ, **host)
            )
            self.assertTrue(marker.exists())

    def test_source_given_as_a_subfolder_still_stages_the_whole_commit(self):
        """Review round 5 (A2, Q4): ls-tree without --full-tree listed only the subtree."""
        files = {"sub/inner.txt": b"inner\n", "top.txt": b"root\n"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, files)
            records = stage_source(source / "sub", root / "staged", revision)
            self.assertEqual([row["path"] for row in records], sorted(files))
            for name, payload in files.items():
                self.assertEqual((root / "staged" / name).read_bytes(), payload)

    def test_linked_worktree_stages_the_commit(self):
        """Review round 6: a linked worktree's own Git folder holds no objects, so the
        staged index reset failed with "Could not parse object <sha>"."""
        files = {"sub/inner.txt": b"inner\n", "top.txt": b"root\n"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, files)
            worktree = root / "worktree"
            git_in(source, "worktree", "add", "-q", "--detach", str(worktree), revision)
            staged = root / "staged"
            records = stage_source(worktree, staged, revision)
            self.assertEqual([row["path"] for row in records], sorted(files))
            for name, payload in files.items():
                self.assertEqual((staged / name).read_bytes(), payload)
            self.assertEqual(git_in(staged, "status", "--porcelain"), "")

    @unittest.skipUnless(sys.platform.startswith("linux"), "folder names that are not UTF-8")
    def test_a_checkout_under_a_folder_whose_name_is_not_utf8_stages(self):
        """Review round 11 (R11A-E2): the common Git folder was read from rev-parse as
        text with replacement characters, so under a folder whose name holds a byte that
        is not UTF-8 no objects were copied and staging failed at `git reset` with
        "Could not parse object", a message about the wrong cause."""
        files = {"sub/inner.txt": b"inner\n", "top.txt": b"root\n"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory, os.fsdecode(b"folder-\xff"))
            root.mkdir()
            source, revision = fixture_repository(root, files)
            staged = Path(directory, "staged")
            records = stage_source(source, staged, revision)
            self.assertEqual([row["path"] for row in records], sorted(files))
            for name, payload in files.items():
                self.assertEqual((staged / name).read_bytes(), payload)

    def test_a_common_git_folder_without_objects_is_refused(self):
        """Review round 11 (R11A-E2): a common Git folder that holds no object store
        (it names nothing, or not a repository) is refused before anything is copied."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"top.txt": b"root\n"})
            with patch("isolated_runner.checked_path", return_value=root / "elsewhere"):
                with self.assertRaisesRegex(ValueError, "No Git object store"):
                    stage_source(source, root / "staged", revision)

    def test_a_failed_path_query_names_the_programs_error(self):
        """checked_path raises with the program's name, exit status and error text (bytes
        that are not UTF-8 replaced), honours its timeout, and keeps every byte of the
        path but the line end: a carriage return is a line end only on Windows."""
        name = re.escape(Path(sys.executable).name)
        failing = [
            sys.executable,
            "-c",
            "import sys; sys.stderr.buffer.write(b'no \\xff'); sys.exit(3)",
        ]
        with self.assertRaisesRegex(RuntimeError, rf"^{name} exited 3: no \ufffd$"):
            isolated_runner.checked_path(failing, timeout=60)
        for printed, expected in (
            (b"/a b \n", "/a b "),
            (b"/a\r\n", "/a" if os.name == "nt" else "/a\r"),
            (b"/a\n\n", "/a\n"),
            (b"/Jos\xc3\xa9\n", "/José"),  # Git prints UTF-8 (R12C-C1)
        ):
            with self.subTest(printed=printed):
                printing = [
                    sys.executable,
                    "-c",
                    f"import sys; sys.stdout.buffer.write({printed!r})",
                ]
                self.assertEqual(isolated_runner.checked_path(printing, timeout=60), Path(expected))
        sleeping = [sys.executable, "-c", "import time; time.sleep(60)"]
        with self.assertRaises(subprocess.TimeoutExpired):
            isolated_runner.checked_path(sleeping, timeout=0.5)

    def test_unreadable_commit_tree_names_gits_error(self):
        """Review round 5: a failed ls-tree raised CalledProcessError without Git's message."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"top.txt": b"root\n"})
            tree = git_in(source, "rev-parse", revision + "^{tree}")
            loose = source / ".git/objects" / tree[:2] / tree[2:]
            # Git writes object files read-only, and Windows refuses to delete those.
            loose.chmod(stat.S_IREAD | stat.S_IWRITE)
            loose.unlink()
            with self.assertRaisesRegex(RuntimeError, r"git exited \d+: fatal: \S"):
                stage_source(source, root / "staged", revision)

    def test_paths_into_git_metadata_are_refused(self):
        for path in (".git/config", ".GIT/config", "sub/.Git/hooks/x", "GIT~1/config", "git~1"):
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, "Git metadata"):
                    source_entries(listing(("100644", "blob", path)))
        rows = [("100644", "blob", path) for path in (".github/x", ".gitignore", "a.git/b")]
        self.assertEqual(len(source_entries(listing(*rows))), 3)

    def test_a_path_listed_twice_is_refused(self):
        """Fuzzing (Atheris) shrank this: a crafted tree object can list one path twice."""
        rows = [("100644", "blob", "A"), ("100644", "blob", "A")]
        with self.assertRaisesRegex(ValueError, "listed twice"):
            source_entries(listing(*rows))

    def test_names_windows_could_read_as_a_short_name_are_refused(self):
        """R3-3: on NTFS, AAAAAA~1 can name the folder AAAAAAAAAA."""
        for path in ("AAAAAA~1/b.py", "PROGRA~1", "dir/AB12~3.TXT", "x~1.py"):
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, "not portable"):
                    source_entries(listing(("100644", "blob", path)))
        rows = [
            ("100644", "blob", path)
            for path in ("notes~", "a~b", "backup~1.toml", "LONGNAME9~1", "x~1y.toolong")
        ]
        self.assertEqual(len(source_entries(listing(*rows))), 5)

    def test_folders_that_alias_on_the_host_are_refused(self):
        """R3-3: a folder that already exists is never merged into another path."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"Alpha/a.py": b"a\n", "beta/b.py": b"b\n"})
            staged = root / "staged"
            real_mkdir = Path.mkdir

            def mkdir(self, *args, **kwargs):  # emulate a host that also names Alpha "beta"
                real_mkdir(self, *args, **kwargs)
                if self == staged / "Alpha":
                    os.symlink("Alpha", staged / "beta", target_is_directory=True)

            try:
                os.symlink(root, root / "probe", target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"symbolic links unavailable: {exc}")
            with patch.object(Path, "mkdir", mkdir):
                with self.assertRaisesRegex(ValueError, "alias"):
                    stage_source(source, staged, revision)

    def test_replace_refs_do_not_change_the_staged_tree(self):
        """R3-2: Git honours refs/replace/ unless told not to. Review round 8: before
        Git 2.43 a configured core.useReplaceRefs=true overrode GIT_NO_REPLACE_OBJECTS
        (this host's Git is newer, so the configured case shows only on an older one)."""
        for configured in (False, True):
            with self.subTest(configured=configured), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source, revision = fixture_repository(root, {"README": b"committed\n"})
                (source / "README").write_bytes(b"replacement\n")
                git_in(source, "commit", "-qam", "other")
                other = git_in(source, "rev-parse", "HEAD")
                git_in(source, "reset", "-q", "--hard", revision)
                git_in(source, "replace", revision, other)
                if configured:
                    git_in(source, "config", "core.useReplaceRefs", "true")
                records = stage_source(source, root / "staged", revision)
                self.assertEqual((root / "staged/README").read_bytes(), b"committed\n")
                self.assertEqual(records[0]["git_blob"], blob_digest(b"committed\n"))
                status = git_in(root / "staged", "status", "--porcelain", "--untracked-files=no")
                self.assertEqual(status, "")
        env = isolated_runner.git_environment()
        self.assertEqual(
            [
                env.get(key)
                for key in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0")
            ],
            ["4", "core.useReplaceRefs", "false"],
        )
        self.assertEqual(
            [
                env.get(f"GIT_CONFIG_{part}_{index}")
                for index in (2, 3)
                for part in ("KEY", "VALUE")
            ],
            ["core.commitGraph", "false", "pack.useBitmaps", "false"],
        )

    def test_a_host_graft_file_does_not_change_the_staged_history(self):
        """Review round 13 (R13A-X2): Git still reads the deprecated info/grafts, which
        rewrites a commit's parents; a graft naming an unpushed branch as HEAD's parent
        packed that branch into the staged .git (and left HEAD's real parent out). The
        Q4 test-mode check ran rev-list under the same graft and did not notice."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, first = fixture_repository(root, {"a.txt": b"one\n"})
            (source / "a.txt").write_bytes(b"two\n")
            git_in(source, "commit", "-qam", "second")
            revision = git_in(source, "rev-parse", "HEAD")
            canary = f"CANARY_graft_{uuid.uuid4().hex}"
            private = git_in(
                source,
                "commit-tree",
                "-m",
                "private",
                write_tree(source, {"notes.txt": canary.encode()}),
            )
            git_in(source, "update-ref", "refs/heads/private", private)
            (source / ".git/info").mkdir(exist_ok=True)
            (source / ".git/info/grafts").write_text(f"{revision} {private}\n", encoding="ascii")
            staged = root / "staged"
            stage_source(source, staged, revision)
            every = subprocess.run(
                ["git", "-C", str(staged), "cat-file", "--batch-all-objects", "--batch"],
                env=FIXTURE_GIT,
                capture_output=True,
                check=True,
            ).stdout
            self.assertNotIn(canary.encode(), every)
            self.assertEqual(git_in(staged, "rev-list", "HEAD").split(), [revision, first])

    def private_branch_fixture(self, root):
        """Two commits on main and a private root commit (older, so a crafted graph
        stays consistent) whose tree holds a canary."""
        source, first = fixture_repository(root, {"a.txt": b"one\n"})
        (source / "a.txt").write_bytes(b"two\n")
        git_in(source, "commit", "-qam", "second")
        revision = git_in(source, "rev-parse", "HEAD")
        canary = f"CANARY_cache_{uuid.uuid4().hex}"
        dated = dict(FIXTURE_GIT, GIT_AUTHOR_DATE="2000-01-01T00:00:00Z")
        dated["GIT_COMMITTER_DATE"] = dated["GIT_AUTHOR_DATE"]
        private = git_in(
            source,
            "commit-tree",
            "-m",
            "private",
            write_tree(source, {"notes.txt": canary.encode()}),
            env=dated,
        )
        git_in(source, "update-ref", "refs/heads/private", private)
        return source, first, revision, private, canary

    def assert_staged_history(self, source, revision, first, canary):
        staged = source.parent / "staged"
        stage_source(source, staged, revision)
        every = subprocess.run(
            ["git", "-C", str(staged), "cat-file", "--batch-all-objects", "--batch"],
            env=FIXTURE_GIT,
            capture_output=True,
            check=True,
        ).stdout
        self.assertNotIn(canary.encode(), every)
        self.assertEqual(git_in(staged, "rev-list", "HEAD").split(), [revision, first])

    def test_a_bitmap_written_under_a_graft_does_not_change_the_staged_history(self):
        """Review round 14 (R14A-G1): `git repack -adb` writes a pack bitmap under a
        graft file, and pack-objects takes a commit's reachable set from a bitmap, so
        the grafted history (the private branch) was packed although the graft file
        itself was ignored, and the Q4 check raised."""
        with tempfile.TemporaryDirectory() as directory:
            source, first, revision, private, canary = self.private_branch_fixture(Path(directory))
            (source / ".git/info").mkdir(exist_ok=True)
            (source / ".git/info/grafts").write_text(f"{revision} {private}\n", encoding="ascii")
            git_in(source, "-c", "repack.writeBitmaps=true", "repack", "-adb", "-q")
            (source / ".git/info/grafts").unlink()
            self.assertTrue(list((source / ".git/objects/pack").glob("*.bitmap")))
            self.assert_staged_history(source, revision, first, canary)

    def test_a_commit_graph_with_other_parents_does_not_change_the_staged_history(self):
        """Review round 14 (R14A-G1): Git takes a commit's parents from a commit-graph
        file without reading the commit, so a corrupted or planted graph naming the
        private commit as the audited commit's parent packed that branch and left the
        real parent out (`git commit-graph verify` reports such a graph)."""
        with tempfile.TemporaryDirectory() as directory:
            source, first, revision, private, canary = self.private_branch_fixture(Path(directory))
            git_in(source, "commit-graph", "write", "--reachable")
            graph = source / ".git/objects/info/commit-graph"
            data = bytearray(graph.read_bytes())
            self.assertEqual(bytes(data[:6]), b"CGPH\x01\x01")  # version 1, SHA-1
            chunks = {}
            for index in range(data[6] + 1):
                name, offset = struct.unpack(">4sQ", data[8 + 12 * index : 20 + 12 * index])
                chunks[name] = offset
            fanout, oids = chunks[b"OIDF"], chunks[b"OIDL"]
            count = struct.unpack(">I", data[fanout + 1020 : fanout + 1024])[0]
            listed = [data[oids + 20 * n : oids + 20 * n + 20].hex() for n in range(count)]
            entry = chunks[b"CDAT"] + 36 * listed.index(revision)
            data[entry + 20 : entry + 24] = struct.pack(">I", listed.index(private))
            data[-20:] = hashlib.sha1(data[:-20]).digest()
            graph.chmod(0o644)  # Git writes the graph read-only
            graph.write_bytes(data)
            verify = subprocess.run(
                ["git", "-C", str(source), "commit-graph", "verify"],
                env=FIXTURE_GIT,
                capture_output=True,
            )
            self.assertEqual(verify.returncode, 1, verify.stderr)
            self.assert_staged_history(source, revision, first, canary)

    def bend_multi_pack_index(self, source, victim, other):
        """Repack the source into one pack with a multi-pack-index whose offset entry for
        ``victim`` is replaced by ``other``'s (trailer checksum recomputed), so that every
        read of ``victim`` through the index returns ``other``'s bytes; `git
        multi-pack-index verify` reports such an index."""
        git_in(source, "repack", "-adq")
        git_in(source, "multi-pack-index", "write")
        git_in(source, "config", "core.multiPackIndex", "true")
        index = source / ".git/objects/pack/multi-pack-index"
        data = bytearray(index.read_bytes())
        self.assertEqual(bytes(data[:6]), b"MIDX\x01\x01")  # version 1, SHA-1
        chunks = {}
        for item in range(data[6] + 1):
            name, offset = struct.unpack(">4sQ", data[12 + 12 * item : 24 + 12 * item])
            chunks[name] = offset
        fanout, oids, offsets = chunks[b"OIDF"], chunks[b"OIDL"], chunks[b"OOFF"]
        count = struct.unpack(">I", data[fanout + 1020 : fanout + 1024])[0]
        listed = [data[oids + 20 * n : oids + 20 * n + 20].hex() for n in range(count)]
        bent, source_entry = offsets + 8 * listed.index(victim), offsets + 8 * listed.index(other)
        data[bent : bent + 8] = data[source_entry : source_entry + 8]
        data[-20:] = hashlib.sha1(data[:-20]).digest()
        index.chmod(0o644)  # Git writes the index read-only
        index.write_bytes(data)
        verify = subprocess.run(
            ["git", "-C", str(source), "multi-pack-index", "verify"],
            env=FIXTURE_GIT,
            capture_output=True,
        )
        self.assertEqual(verify.returncode, 1, verify.stderr)

    def test_a_multi_pack_index_with_bent_offsets_does_not_stage_another_branch(self):
        """Review round 15 (R15A-M1): a multi-pack-index (an object index, not a cache)
        whose entry for the audited commit's parent points at the private root commit
        made pack-objects pack that commit's tree; the test mode raised Q4, a production
        run staged the private branch's objects. `git multi-pack-index verify` reports
        such an index; a pack .idx bent the same way would do the same."""
        with tempfile.TemporaryDirectory() as directory:
            source, first, revision, private, _ = self.private_branch_fixture(Path(directory))
            self.bend_multi_pack_index(source, first, private)
            staged = source.parent / "staged"
            # The genuine parent's tree was never packed, so the staged copy cannot list
            # its history (round 16: the refusal carries Git's words).
            with self.assertRaisesRegex(
                ValueError, "^Staged Git history could not be listed: git exited 128: "
            ):
                stage_source(source, staged, revision)

    def test_a_bent_tree_entry_with_the_same_blobs_under_other_names_is_refused(self):
        """Review round 17 (R17A-X1): a multi-pack-index entry for a tree of the audited
        commit that points at a tree holding the same blob under another name, or with
        another mode, leaves the object closure unchanged, so the staged store equalled
        its own history and both Q4 checks passed, while ls-tree (the file list) had
        followed the bent entry: the staged copy carried the other tree's names and
        modes, not the commit's, in both modes."""
        cases = (
            ("rename", "100644 blob {blob}\trenamed.txt", "\tdir/renamed.txt"),
            ("mode", "100755 blob {blob}\tx.txt", "100755 blob"),
        )
        for label, entry, shown in cases:
            for mode in ("1", "0"):
                with (
                    tempfile.TemporaryDirectory() as directory,
                    self.subTest(case=label, CONTRACT_CHECKS=mode),
                    patch.dict(os.environ, {"CONTRACT_CHECKS": mode}),
                ):
                    root = Path(directory)
                    source, revision = fixture_repository(
                        root, {"a.txt": b"one\n", "dir/x.txt": b"X1\n"}
                    )
                    blob = git_in(source, "rev-parse", f"{revision}:dir/x.txt")
                    entry_row = (entry.format(blob=blob) + "\n").encode()
                    other_dir = git_in(source, "mktree", data=entry_row)
                    a_row = git_in(source, "ls-tree", write_tree(source, {"a.txt": b"one\n"}))
                    root_rows = f"040000 tree {other_dir}\tdir\n{a_row}\n".encode()
                    other_root = git_in(source, "mktree", data=root_rows)
                    other = git_in(source, "commit-tree", "-m", "other", other_root)
                    git_in(source, "update-ref", "refs/heads/other", other)
                    victim = git_in(source, "rev-parse", f"{revision}:dir")
                    self.bend_multi_pack_index(source, victim, other_dir)
                    # The source's own view of the commit now lists the other tree's entry.
                    self.assertIn(shown, git_in(source, "ls-tree", "-r", revision))
                    with self.assertRaisesRegex(
                        ValueError, "^Staged Git tree differs from the commit's paths$"
                    ):
                        stage_source(source, root / "staged", revision)

    def test_inherited_git_variables_do_not_redirect_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            other = root / "other"
            git_in(root, "init", "-q", str(other))
            redirect = {
                "GIT_DIR": str(other / ".git"),
                "GIT_INDEX_FILE": str(root / "elsewhere-index"),
                "GIT_OBJECT_DIRECTORY": str(other / ".git/objects"),
            }
            with patch.dict(os.environ, redirect):
                records = stage_source(source, root / "staged", revision)
            self.assertEqual(records, [{"path": "a.txt", "git_blob": blob_digest(b"a\n")}])
            self.assertFalse((root / "elsewhere-index").exists())
            self.assertTrue((root / "staged/.git/index").is_file())

    def test_git_environment_drops_inherited_variables(self):
        inherited = {"GIT_DIR": "elsewhere", "GIT_CONFIG_PARAMETERS": "'core.fsmonitor'='x'"}
        with patch.dict(os.environ, inherited):
            plain, isolated = git_environment(), git_environment(isolated=True)
        for env in (plain, isolated):
            self.assertFalse(set(inherited) & set(env))
            self.assertEqual(
                (env["GIT_NO_REPLACE_OBJECTS"], env["GIT_TERMINAL_PROMPT"]), ("1", "0")
            )
        # The source checkout still sees the host's own Git settings (safe.directory).
        self.assertFalse({"GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM"} & set(plain))
        self.assertEqual(
            (isolated["GIT_CONFIG_NOSYSTEM"], isolated["GIT_CONFIG_GLOBAL"]), ("1", os.devnull)
        )

    @unittest.skipUnless(
        sys.platform.startswith("linux") and not Path("/input").exists(),
        "reads /proc/self/status; /input must not exist on the test host",
    )
    def test_boundary_record_names_only_the_probes_that_ran(self):
        """Round 2 (R4-1): without a sentinel, no key may claim an outside-file check."""

        def no_network(*args, **kwargs):
            raise OSError("no network in this test")

        for sentinel, child_key in (
            (None, "child_inherits_env_denial"),
            ("host-only-sentinel", "child_inherits_outside_file_and_env_denial"),
        ):
            with self.subTest(sentinel=sentinel), tempfile.TemporaryDirectory() as directory:
                results = Path(directory)
                with patch.object(runner_workload.socket, "create_connection", no_network):
                    with self.assertRaisesRegex(RuntimeError, "boundary probe failed"):
                        # source_readable fails here: the host has no /input.
                        runner_workload.prove_boundary(sentinel, None, results)
                checks = json.loads((results / "boundary.json").read_text(encoding="utf-8"))
                self.assertIn(child_key, checks)
                self.assertTrue(checks[child_key])
                self.assertEqual(sentinel is not None, "outside_fixture_absent" in checks)
                if sentinel is None:
                    self.assertFalse([key for key in checks if "outside" in key])

    def test_capabilities_count_as_dropped_only_when_every_set_is_empty(self):
        """Review round 6 (A1): a non-root process has no effective capabilities whatever
        Docker granted it, so CapEff alone could not show a missing --cap-drop=ALL."""
        empty = "".join(
            f"{name}:\t0000000000000000\n"
            for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")
        )
        self.assertTrue(runner_workload.capabilities_dropped(empty))
        granted = empty.replace("CapBnd:\t0000000000000000", "CapBnd:\t00000000a80425fb")
        self.assertFalse(runner_workload.capabilities_dropped(granted))
        self.assertFalse(runner_workload.capabilities_dropped("CapEff:\t0000000000000000\n"))
        # Mutation testing (round 8): kernels before 4.3 list no ambient set, and an
        # ambient set that is not empty counts as granted.
        no_ambient = "".join(line + "\n" for line in empty.splitlines() if "CapAmb" not in line)
        self.assertTrue(runner_workload.capabilities_dropped(no_ambient))
        ambient = empty.replace("CapAmb:\t0000000000000000", "CapAmb:\t0000000000000400")
        self.assertFalse(runner_workload.capabilities_dropped(ambient))

    def test_each_listed_capability_set_must_be_present_and_empty(self):
        """Review round 19 (R19C-T1, W1): no test granted only the permitted or only the
        effective set, or left out one of the three required lines, so a check that read
        the bounding (and ambient) set alone passed every suite."""
        names = ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")
        for granted in ("CapPrm", "CapEff", "CapBnd"):
            with self.subTest(granted=granted):
                status = "".join(
                    f"{name}:\t{'0000000000000400' if name == granted else '0' * 16}\n"
                    for name in names
                )
                self.assertFalse(runner_workload.capabilities_dropped(status))
        for missing in ("CapPrm", "CapEff", "CapBnd"):
            with self.subTest(missing=missing):
                status = "".join(f"{name}:\t{'0' * 16}\n" for name in names if name != missing)
                self.assertFalse(runner_workload.capabilities_dropped(status))

    @staticmethod
    def proc_status(no_new_privs="1", **granted):
        """A /proc/self/status text: every capability set empty unless ``granted``; the
        seccomp line (mode 2 under Docker's default profile) precedes NoNewPrivs."""
        sets = {name: 0 for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")}
        sets.update(granted)
        return (
            "Name:\tpython\nUid:\t65534\t65534\t65534\t65534\n"
            + "".join(f"{name}:\t{value:016x}\n" for name, value in sets.items())
            + f"Seccomp:\t2\nNoNewPrivs:\t{no_new_privs}\n"
        )

    def probe_boundary(
        self,
        windows=False,
        uid=65534,
        status=None,
        sentinel_present=False,
        sentinel_hidden=False,
        host_visible=False,
        canary=False,
        socket_present=False,
        source_present=True,
        source_writable=False,
        connects=False,
        read_back="allowed",
    ):
        """Run prove_boundary against a faked container: the status text, the Docker
        socket and the host process's /proc entry are faked by path, the source folder,
        the sentinel and the results folder are real, and so is the child interpreter.
        ``sentinel_hidden`` hides a present sentinel from this process only, so the
        child alone finds it. Returns the recorded checks, whether the probe raised, the
        names left in the results folder and the addresses it tried to connect to."""
        real_read, real_exists = Path.read_text, Path.exists
        host_pid = 4242
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input"
            source.mkdir()
            if source_present:
                (source / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
            if not source_writable:
                (source / ".audit-write-probe").mkdir()  # a write there fails even as root
            results = root / "results"
            results.mkdir()
            sentinel = root / "host-only-sentinel"
            if sentinel_present:
                sentinel.write_text("NON_SECRET_OUTSIDE_FIXTURE", encoding="utf-8")
            faked = {
                "/var/run/docker.sock": socket_present,
                f"/proc/{host_pid}/environ": host_visible,
            }
            if sentinel_hidden:
                faked[str(sentinel)] = False
            text = status if status is not None else self.proc_status()

            def read_text(path, *args, **kwargs):
                if str(path) == "/proc/self/status":
                    return text
                if path.name == "write-positive-control" and read_back != "allowed":
                    return read_back
                return real_read(path, *args, **kwargs)

            def exists(path, *args, **kwargs):
                if str(path) in faked:
                    return faked[str(path)]
                return real_exists(path, *args, **kwargs)

            addresses = []

            def connect(address, *args, **kwargs):
                addresses.append(address)
                if connects:
                    return contextlib.nullcontext()
                raise OSError("Network is unreachable")

            with (
                patch.object(Path, "read_text", read_text),
                patch.object(Path, "exists", exists),
                patch.object(runner_workload, "INPUT", source),
                patch.object(runner_workload.os, "getuid", lambda: uid, create=True),
                patch.object(runner_workload.socket, "create_connection", connect),
                patch.dict(os.environ),
            ):
                os.environ.pop("AUDIT_HOST_CANARY", None)
                if canary:
                    os.environ["AUDIT_HOST_CANARY"] = "NON_SECRET_HOST_ENV_FIXTURE"
                try:
                    runner_workload.prove_boundary(
                        None if windows else str(sentinel),
                        None if windows else host_pid,
                        results,
                    )
                    raised = False
                except RuntimeError as error:
                    self.assertIn("boundary probe failed", str(error))
                    raised = True
            checks = json.loads((results / "boundary.json").read_text(encoding="utf-8"))
            return checks, raised, sorted(path.name for path in results.iterdir()), addresses

    @unittest.skipUnless(os.name == "posix", "the workload runs only in the Linux container")
    def test_each_boundary_probe_reports_what_it_found(self):
        """Review round 19 (R19C-T1): the only host test of prove_boundary checked which
        keys boundary.json names, never their values, and the Docker controls run only a
        container where every probe passes; 18 of 20 hand mutants (a probe that always
        reports success, the child checking nothing, a wrong status line, the last check
        left out of the verdict) passed every suite. Each probe must report what it found,
        and any probe that fails must stop the workload."""
        child = "child_inherits_outside_file_and_env_denial"
        expected = {
            "unprivileged_uid": True,
            "no_new_privileges": True,
            "no_capabilities": True,
            "outside_fixture_absent": True,
            "host_process_not_visible": True,
            "host_canary_env_absent": True,
            "container_socket_absent": True,
            "source_readable": True,
            "source_write_denied": True,
            "network_connection_denied": True,
            child: True,
            "output_writable": True,
        }
        checks, raised, left, addresses = self.probe_boundary()
        self.assertEqual(checks, expected)
        self.assertFalse(raised)
        self.assertEqual(left, ["boundary.json"])  # the write control is removed again
        # The network probe must aim at an address outside the container: a loopback
        # address is refused under any network setting.
        self.assertTrue(addresses)
        self.assertTrue(all(ipaddress.ip_address(host).is_global for host, _ in addresses))
        broken = {
            ("unprivileged_uid",): {"uid": 0},
            ("no_new_privileges",): {"status": self.proc_status(no_new_privs="0")},
            ("no_capabilities",): {"status": self.proc_status(CapBnd=0xA80425FB)},
            ("outside_fixture_absent", child): {"sentinel_present": True},
            ("host_process_not_visible",): {"host_visible": True},
            ("host_canary_env_absent", child): {"canary": True},
            ("container_socket_absent",): {"socket_present": True},
            ("source_readable",): {"source_present": False},
            ("source_write_denied",): {"source_writable": True},
            ("network_connection_denied",): {"connects": True},
            (child,): {"sentinel_present": True, "sentinel_hidden": True},
            ("output_writable",): {"read_back": "changed"},
        }
        for failing, setting in broken.items():
            with self.subTest(failing=failing):
                checks, raised, left, _ = self.probe_boundary(**setting)
                self.assertEqual(checks, {key: key not in failing for key in expected})
                self.assertTrue(raised)
        # A Windows host passes neither host probe; the child checks the environment only.
        windows = {
            key: value
            for key, value in expected.items()
            if key not in ("outside_fixture_absent", "host_process_not_visible", child)
        } | {"child_inherits_env_denial": True}
        checks, raised, _, _ = self.probe_boundary(windows=True)
        self.assertEqual((checks, raised), (windows, False))
        checks, raised, _, _ = self.probe_boundary(windows=True, canary=True)
        self.assertEqual(
            checks,
            windows | {"host_canary_env_absent": False, "child_inherits_env_denial": False},
        )
        self.assertTrue(raised)

    @unittest.skipUnless(os.name == "posix", "the workload runs only in the Linux container")
    def test_a_status_without_a_no_new_privs_line_fails_the_probe_with_its_record(self):
        """Review round 19 (R19C-F1): Linux before 4.10 lists no NoNewPrivs line (the
        capability check already allows the ambient line that Linux before 4.3 lacks), and
        the probe ended with StopIteration: a traceback and no boundary.json."""
        status = "".join(
            line + "\n"
            for line in self.proc_status().splitlines()
            if not line.startswith(("NoNewPrivs:", "CapAmb:"))
        )
        checks, raised, left, _ = self.probe_boundary(status=status)
        self.assertTrue(raised)
        self.assertEqual(left, ["boundary.json"])
        self.assertEqual([key for key, value in checks.items() if not value], ["no_new_privileges"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "process groups and /proc")
    def test_a_workload_step_leaves_no_process_running(self):
        """Review round 6 (A2): a step's background process ran on into later steps,
        their timings and the results folder."""

        def running(pid):
            try:
                state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            except (OSError, IndexError):
                return False
            return state != "Z"  # a killed orphan may wait to be reaped

        with tempfile.TemporaryDirectory() as directory:
            results = Path(directory)
            pidfile = results / "background.pid"
            # Absolute programs: a suite may run with a PATH that holds only git.
            sleeper = f'"{sys.executable}" -c "import time; time.sleep(60)"'
            script = f'{sleeper} & echo $! > "{pidfile}"; exit 0'
            result = runner_workload.execute(
                "leftover", ["/bin/sh", "-c", script], directory, results, timeout=60
            )
            pid = int(pidfile.read_text())
            try:
                deadline = time.monotonic() + 5
                while running(pid) and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertEqual(result["exit"], 0)
                self.assertFalse(running(pid), "the step's background process still runs")
            finally:
                if running(pid):
                    os.kill(pid, 9)

    @unittest.skipUnless(sys.platform.startswith("linux"), "sessions and /proc")
    def test_a_process_in_its_own_group_does_not_outlive_its_step(self):
        """Review round 7: killing the step's process group missed a process that made
        its own group in the same session (GNU timeout, a shell with job control)."""
        child = (
            "import os, sys, time\n"
            "if os.fork() == 0:\n"
            "    os.setpgid(0, 0)\n"
            "    open(sys.argv[1], 'w').write(str(os.getpid()))\n"
            "    time.sleep(60)\n"
            "    os._exit(0)\n"
            "time.sleep(0.3)\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            results = Path(directory) / "results"
            results.mkdir()
            pidfile = Path(directory) / "grouped.pid"
            runner_workload.execute(
                "grouped", [sys.executable, "-c", child, str(pidfile)], directory, results, 60
            )
            pid = int(pidfile.read_text())
            try:
                deadline = time.monotonic() + 5
                while self.process_runs(pid) and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertFalse(self.process_runs(pid), "the step's grouped process still runs")
            finally:
                if self.process_runs(pid):
                    os.kill(pid, 9)

    @unittest.skipUnless(sys.platform.startswith("linux"), "sessions, threads and /proc")
    def test_a_process_whose_main_thread_exited_does_not_outlive_its_step(self):
        """Review round 8 (W2): when a process's main thread exits while another thread
        runs, /proc shows its leader as a zombie, so the session scan passed it over."""
        child = (
            "import ctypes, os, sys, threading, time\n"
            "if os.fork() == 0:\n"
            "    os.setpgid(0, 0)\n"
            "    threading.Thread(target=time.sleep, args=(60,)).start()\n"
            "    open(sys.argv[1], 'w').write(str(os.getpid()))\n"
            "    ctypes.CDLL(None).pthread_exit(None)\n"
            "time.sleep(0.3)\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            results = Path(directory) / "results"
            results.mkdir()
            pidfile = Path(directory) / "threaded.pid"
            runner_workload.execute(
                "threaded", [sys.executable, "-c", child, str(pidfile)], directory, results, 60
            )
            pid = int(pidfile.read_text())

            def threads_run():
                try:
                    tasks = os.listdir(f"/proc/{pid}/task")
                except OSError:
                    return False
                return any(self.process_runs(f"{pid}/task/{task}") for task in tasks)

            try:
                deadline = time.monotonic() + 5
                while threads_run() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertFalse(threads_run(), "the step's threaded process still runs")
            finally:
                if threads_run():
                    os.kill(pid, 9)

    @staticmethod
    def process_runs(pid):
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except (OSError, IndexError):
            return False
        return state not in ("Z", "X")

    @unittest.skipUnless(
        sys.platform.startswith("linux")
        and hasattr(os, "geteuid")
        and os.geteuid() == 0
        and shutil.which("unshare"),
        "needs root and unshare for a PID namespace",
    )
    def test_container_init_stops_and_reaps_every_leftover(self):
        """Review round 7 (F2, W2): a process in its own group (set -m, setpgid) or
        session survived the step's killpg, and killed orphans stayed zombies of PID 1."""
        driver = (
            "import os, sys, time; from pathlib import Path; sys.path.insert(0, sys.argv[1]);"
            " import runner_workload as rw; assert os.getpid() == 1; rw.CONTAINER_INIT = True;"
            " r = Path(sys.argv[2]);"
            " rw.execute('leftovers', ['/bin/bash', '-c', 'sleep 300 & set -m; sleep 301 &"
            " setsid sleep 302 & sleep 0.2'], r, r, timeout=30); time.sleep(0.3);"
            " print(sorted(p for p in os.listdir('/proc') if p.isdigit() and p != '1'))"
        )
        probe = ["unshare", "--pid", "--fork", "--mount-proc", sys.executable, "-c", "0"]
        if subprocess.run(probe, capture_output=True, timeout=60, check=False).returncode:
            self.skipTest("no PID namespace here (unshare needs CAP_SYS_ADMIN)")
        with tempfile.TemporaryDirectory() as directory:
            run = subprocess.run(
                [
                    "unshare",
                    "--pid",
                    "--fork",
                    "--mount-proc",
                    sys.executable,
                    "-I",
                    "-c",
                    driver,
                    str(Path(__file__).resolve().parent),
                    directory,
                ],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        self.assertEqual(run.stdout.strip().splitlines()[-1:], ["[]"], run.stderr)

    def test_windows_host_skips_probes_that_mean_nothing_in_the_container(self):
        """R3-4: a Windows path or PID names nothing inside the Linux container."""
        sentinel = Path("out") / "host-only-sentinel"
        self.assertEqual(
            isolated_runner.boundary_arguments(sentinel, 4242, windows=False),
            ["--sentinel", str(sentinel), "--host-pid", "4242"],
        )
        self.assertEqual(isolated_runner.boundary_arguments(sentinel, 4242, windows=True), [])
        for partial in ((sentinel, None), (None, 4242)):
            self.assertEqual(isolated_runner.boundary_arguments(*partial, windows=False), [])
        with patch("isolated_runner.host_tool", side_effect=docker_anywhere):
            command = execution_command(
                "sha256:" + "0" * 64, ".", ".", ".", None, None, 65534, 65534
            )
        self.assertNotIn("--sentinel", command)
        self.assertNotIn("--host-pid", command)


def git_output(*items):
    """Fake ``git cat-file --batch`` output from (digest, payload) pairs."""
    return b"".join(f"{d} blob {len(p)}\n".encode() + p + b"\n" for d, p in items)


class RunnerBranchTests(unittest.TestCase):
    """Error paths that the end-to-end tests do not reach (coverage, profile rule 20)."""

    def test_failed_command_names_the_program_and_its_error(self):
        script = "import sys; sys.stderr.write('broken'); raise SystemExit(3)"
        with self.assertRaises(RuntimeError) as caught:
            checked([sys.executable, "-c", script])
        self.assertEqual(str(caught.exception), f"{Path(sys.executable).name} exited 3: broken")

    def test_program_output_is_read_as_utf8_with_bad_bytes_replaced(self):
        """Mutation testing (round 8): no test fed checked() bytes that are not UTF-8, or
        UTF-8 that the host's locale encoding (cp1252 on Windows) reads differently."""
        script = "import sys; sys.stdout.buffer.write(b'caf\\xc3\\xa9 \\xff')"
        self.assertEqual(checked([sys.executable, "-c", script]), "café �")

    def test_bounded_helper_returns_the_program_and_both_outputs(self):
        argv = [
            sys.executable,
            "-c",
            "import sys; print('out'); sys.stderr.write('err'); sys.exit(4)",
        ]
        result = isolated_runner.run_captured(argv, timeout=60)
        self.assertEqual(
            (result.args, result.returncode, result.stdout.strip(), result.stderr),
            (argv, 4, b"out", b"err"),
        )

    def test_non_positive_execution_limits_are_refused(self):
        for limits in ({"timeout": 0}, {"max_log_bytes": 0}):
            with self.subTest(limits=limits):
                with self.assertRaisesRegex(ValueError, "positive"):
                    run_bounded([sys.executable, "-c", "pass"], **limits)

    def test_log_reader_failure_is_an_error_not_a_quiet_empty_log(self):
        real = subprocess.Popen

        class Broken:
            def read1(self, size):
                raise OSError("pipe broke")

            def close(self):
                pass

        def popen(*args, **kwargs):
            process = real(*args, **kwargs)
            process.stdout.close()
            process.stdout = Broken()
            return process

        with patch("isolated_runner.subprocess.Popen", side_effect=popen):
            with self.assertRaisesRegex(RuntimeError, "log reader failed") as caught:
                run_bounded([sys.executable, "-c", "pass"], timeout=30)
        self.assertIsInstance(caught.exception.__cause__, OSError)

    def test_reader_that_cannot_start_still_ends_the_child(self):
        started = []
        real = subprocess.Popen

        def popen(*args, **kwargs):
            started.append(real(*args, **kwargs))
            return started[-1]

        with (
            patch("isolated_runner.subprocess.Popen", side_effect=popen),
            patch("isolated_runner.threading.Thread.start", side_effect=RuntimeError("no thread")),
        ):
            with self.assertRaisesRegex(RuntimeError, "no thread"):
                run_bounded([sys.executable, "-c", "import time; time.sleep(30)"])
        self.assertIsNotNone(started[0].poll())
        self.assertTrue(started[0].stdout.closed)

    def test_git_object_output_is_checked(self):
        good = b"payload\n"
        digest = blob_digest(good)
        cases = {
            "exited 1": subprocess.CompletedProcess([], 1, b"", b""),
            # A signal (negative on POSIX) fails the read even when the output looks whole.
            "exited -9": subprocess.CompletedProcess([], -9, git_output((digest, good)), b""),
            "ended early": subprocess.CompletedProcess([], 0, git_output((digest, good))[:-3], b""),
            "does not match": subprocess.CompletedProcess(
                [], 0, git_output((digest, b"payload!")).replace(b" 9\n", b" 8\n"), b""
            ),
            "Unexpected": subprocess.CompletedProcess(
                [], 0, git_output((digest, good)) + b"x", b""
            ),
            "missing or not a blob(?# wrong object ID)": subprocess.CompletedProcess(
                [], 0, git_output(("1" * 40, good)), b""
            ),
            "missing or not a blob(?# size not a number)": subprocess.CompletedProcess(
                [], 0, git_output((digest, good)).replace(b" 8\n", b" eight\n", 1), b""
            ),
            "ended early(?# no newline after the payload)": subprocess.CompletedProcess(
                [], 0, git_output((digest, good))[:-1] + b"!", b""
            ),
            "missing or not a blob(?# non-ASCII header)": subprocess.CompletedProcess(
                [], 0, git_output((digest, good)).replace(b" blob ", b" bl\xffb ", 1), b""
            ),
        }
        for message, result in cases.items():
            with self.subTest(message=message):
                with patch("isolated_runner.run_captured", return_value=result):
                    with self.assertRaisesRegex((RuntimeError, ValueError), message):
                        read_blobs(Path("."), [digest])

    def test_git_older_than_2_32_is_refused_before_staging(self):
        """Review round 7: Git before 2.32 ignores GIT_CONFIG_GLOBAL, so the staged
        index would be built with the host user's global configuration (and Git
        before 2.31 misreads --path-format); the README's floor was not enforced."""
        versions = {
            "git version 2.31.8": False,
            "git version 1.8.3.1": False,
            "git version 2.32.0": True,
            "git version 2.56.0.windows.4": True,
            "git version 2.39.3 (Apple Git-145)": True,
            "git version 3.0.0": True,
            "not git": False,
        }
        for text, accepted in versions.items():
            with self.subTest(version=text):
                with patch("isolated_runner.checked", return_value=text):
                    if accepted:
                        isolated_runner.require_git()
                    else:
                        with self.assertRaisesRegex(RuntimeError, "Git 2.32 or later"):
                            isolated_runner.require_git()
        with tempfile.TemporaryDirectory() as directory:
            with patch("isolated_runner.checked", return_value="git version 2.31.0"):
                with self.assertRaisesRegex(RuntimeError, "Git 2.32 or later"):
                    stage_source(Path(directory), Path(directory) / "staged", "a" * 40)
            self.assertFalse((Path(directory) / "staged").exists())

    def test_revision_must_be_full_and_checked_out(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            with self.assertRaisesRegex(ValueError, "full Git SHA"):
                stage_source(source, root / "one", revision[:12])
            with self.assertRaisesRegex(ValueError, "differs from the expected"):
                stage_source(source, root / "two", "0" * 40)

    def test_borrowed_object_store_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            (source / ".git/objects/info").mkdir(exist_ok=True)
            (source / ".git/objects/info/alternates").write_text("/elsewhere\n")
            with self.assertRaisesRegex(ValueError, "Materialize Git objects"):
                stage_source(source, root / "staged", revision)

    def test_linked_object_store_entry_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, revision = fixture_repository(root, {"a.txt": b"a\n"})
            try:
                (source / ".git/objects/zz").symlink_to(root, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"symbolic links unavailable: {exc}")
            with self.assertRaisesRegex(ValueError, "Symlink in Git object store"):
                stage_source(source, root / "staged", revision)

    def test_shallow_clone_keeps_its_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            origin, _ = fixture_repository(root, {"a.txt": b"a\n"})
            (origin / "b.txt").write_bytes(b"b\n")
            subprocess.run(["git", "-C", str(origin), "add", "-A"], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(origin),
                    "-c",
                    "user.name=F",
                    "-c",
                    "user.email=f@x.invalid",
                    "commit",
                    "-qm",
                    "second",
                ],
                check=True,
            )
            clone = root / "clone"
            subprocess.run(
                ["git", "clone", "-q", "--depth", "1", origin.as_uri(), str(clone)], check=True
            )
            revision = subprocess.check_output(
                ["git", "-C", str(clone), "rev-parse", "HEAD"], text=True
            ).strip()
            records = stage_source(clone, root / "staged", revision)
            self.assertEqual([row["path"] for row in records], ["a.txt", "b.txt"])
            self.assertEqual(
                (root / "staged/.git/shallow").read_bytes(), (clone / ".git/shallow").read_bytes()
            )
            # Git accepts upper-case hex here; the runner accepts only its own spelling.
            shallow = (clone / ".git/shallow").read_text()
            (clone / ".git/shallow").write_text(shallow.upper())
            with self.assertRaisesRegex(ValueError, "shallow-boundary"):
                stage_source(clone, root / "again", revision)


class SemanticCoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "metrics.json").write_text('{"return":0.25}', encoding="utf-8")
        (self.root / "figure.png").write_bytes(b"TOY_NONEMPTY_FIGURE")

    def compressed(self, value=b"value\n1\n", mtime=0):
        path = self.root / "table.csv.gz"
        path.write_bytes(gzip.compress(value, mtime=mtime))
        return path

    def test_compressed_numeric_change_is_detected(self):
        self.compressed()
        before = semantic_hash(self.root)
        self.compressed(b"value\n2\n")
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_gzip_header_timestamp_is_not_table_content(self):
        self.compressed(mtime=1)
        before = semantic_hash(self.root)
        self.compressed(mtime=2)
        self.assertEqual(before, semantic_hash(self.root))

    def test_deleted_compressed_table_is_detected(self):
        path = self.compressed()
        before = semantic_hash(self.root)
        path.unlink()
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_added_compressed_table_is_detected(self):
        before = semantic_hash(self.root)
        self.compressed()
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_corrupt_compressed_table_is_rejected(self):
        for payload in (b"not a gzip stream", gzip.compress(b"value\n1\n", mtime=0)[:-2]):
            with self.subTest(payload=payload):
                (self.root / "table.csv.gz").write_bytes(payload)
                with self.assertRaisesRegex(ValueError, "Invalid compressed CSV"):
                    semantic_hash(self.root)

    def ledger(self, **changes):
        record = {"recorded_at": "first", "factor_id": "A", "n_trials": 20, **changes}
        row = json.dumps(record, ensure_ascii=False)  # non-ASCII text stays raw
        (self.root / "ledger.jsonl").write_text(row + "\n", encoding="utf-8")

    def test_ledger_numeric_change_is_detected(self):
        self.ledger()
        before = semantic_hash(self.root)
        self.ledger(n_trials=21)
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_ledger_identity_change_is_detected(self):
        self.ledger()
        before = semantic_hash(self.root)
        self.ledger(factor_id="B")
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_ledger_row_with_a_raw_line_separator_in_a_string_is_one_record(self):
        """Review round 6 (D1): str.splitlines also splits at U+2028, U+2029 and U+0085,
        which JSON allows unescaped inside a string, so a valid row failed the gate."""
        for separator in ("\u2028", "\u2029", "\x85"):
            with self.subTest(separator=hex(ord(separator))):
                self.ledger(note=f"a{separator}b")
                before = semantic_hash(self.root)
                self.ledger(note=f"a{separator}c")
                self.assertNotEqual(before, semantic_hash(self.root))

    def test_a_carriage_return_never_ends_a_ledger_row(self):
        """Review round 7: reading as text turned a lone CR into a line feed, so CR as
        JSON whitespace split a valid row and a lone CR ended one."""
        (self.root / "ledger.jsonl").write_bytes(b'{"a":\r1}\r\n{"b":2}\n')
        semantic_hash(self.root)
        (self.root / "ledger.jsonl").write_bytes(b'{"a":1}\r{"b":2}\n')
        with self.assertRaises(ValueError):
            semantic_hash(self.root)

    def test_declared_ledger_timestamp_change_is_ignored(self):
        self.ledger()
        before = semantic_hash(self.root)
        self.ledger(recorded_at="later")
        self.assertEqual(before, semantic_hash(self.root))

    def test_volatile_keys_match_case_exactly(self):
        """Only the declared keys are left out of the comparison: a key that differs
        from one in case alone (Created_At) is content, so its change is detected
        (round 16 reviewer: a gate that folded case passed these tests)."""
        for key in ("Created_At", "CREATED_AT", "recorded_At"):
            with self.subTest(key=key):
                for value in ("first", "second"):
                    (self.root / "metrics.json").write_text(
                        json.dumps({"return": 0.25, key: value}), encoding="utf-8"
                    )
                    if value == "first":
                        before = semantic_hash(self.root)
                self.assertNotEqual(before, semantic_hash(self.root))

    def test_a_compressed_table_is_hashed_to_its_end(self):
        """W5 hashes every file whole: a change past the first MiB of a decompressed
        table is detected (round 16 reviewer: every fixture was tiny, so a gate that
        read a bounded prefix of the stream passed these tests)."""
        head = b"value\n" + b"1\n" * (1 << 20)
        self.compressed(head + b"1\n")
        before = semantic_hash(self.root)
        self.compressed(head + b"2\n")
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_hidden_files_and_folders_are_hashed_too(self):
        """W5 hashes every file of the output: a file, or a folder, whose name starts
        with a dot is content like any other (round 17 reviewer: no fixture had one, so
        a walk that skipped hidden entries passed these tests)."""
        before = semantic_hash(self.root)
        (self.root / ".state").write_bytes(b"first")
        hidden = semantic_hash(self.root)
        self.assertNotEqual(before, hidden)
        (self.root / ".state").write_bytes(b"second")
        self.assertNotEqual(hidden, semantic_hash(self.root))
        (self.root / ".cache").mkdir()
        (self.root / ".cache/rows.csv").write_bytes(b"a,1\n")
        paths = [Path(row["path"]) for row in semantic_manifest(self.root)["records"]]
        # Compared as paths: the record spells the host's separator today (the gate runs
        # in the Linux container; on windows-2025 the host tests see a backslash), and
        # either spelling of the same path passes.
        self.assertEqual(paths, [Path(".cache", "rows.csv"), Path(".state"), Path("metrics.json")])

    def test_other_artifact_changes_are_not_silently_ignored(self):
        path = self.root / "artifact.bin"
        path.write_bytes(b"first")
        before = semantic_hash(self.root)
        path.write_bytes(b"changed")
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_entries_that_are_not_plain_files_or_folders_fail_the_gate(self):
        """Review round 11 (R11C-F1): the gate skipped a folder reached through a
        symbolic link, a dangling link, a FIFO and a folder it could not list, so two
        outputs differing only there got one hash (a false repeatability pass). CONTRACT.md
        W5: every such entry fails the gate and the reason names it."""
        other = Path(self.temp.name + "-elsewhere")
        other.mkdir()
        self.addCleanup(shutil.rmtree, other)
        (other / "table.csv").write_text("v\n1\n", encoding="utf-8")

        def link(name, target):
            try:
                os.symlink(target, self.root / name)
            except (OSError, NotImplementedError) as exc:  # Windows without the right
                self.skipTest(f"cannot create a symbolic link here: {exc}")

        cases = {
            "linked-folder": lambda name: link(name, other),
            "linked-file.csv": lambda name: link(name, other / "table.csv"),
            "dangling.json": lambda name: link(name, "missing-target"),
        }
        if hasattr(os, "mkfifo"):
            cases["pipe"] = lambda name: os.mkfifo(self.root / name)
        probe = self.root / "probe"
        probe.mkdir()
        probe.chmod(0)
        try:
            os.listdir(probe)
            lists_anything = True  # root's override, or Windows, where chmod(0) hides nothing
        except PermissionError:
            lists_anything = False
        finally:
            probe.chmod(0o700)
            probe.rmdir()
        if not lists_anything:

            def unlistable(name):
                (self.root / name).mkdir()
                (self.root / name / "table.csv").write_text("v\n1\n", encoding="utf-8")
                (self.root / name).chmod(0)  # TemporaryDirectory resets it on cleanup

            cases["hidden"] = unlistable
        for name, make in cases.items():
            with self.subTest(entry=name):
                semantic_hash(self.root)  # the plain tree passes
                make(name)
                with self.assertRaisesRegex(ValueError, f"Workflow output .*: {re.escape(name)}$"):
                    semantic_hash(self.root)
                path = self.root / name
                if path.is_symlink() or not path.is_dir():
                    path.unlink()
                else:
                    path.chmod(0o700)
                    shutil.rmtree(path)

    def test_a_nested_entry_that_fails_the_gate_is_named_by_its_path(self):
        """Review round 19 (R19C-T2): every refused entry in the tests sat at the output
        root, so a reason that gave only the entry's last name (W5: the reason names it)
        passed every suite."""
        (self.root / "cases" / "S").mkdir(parents=True)
        try:
            os.symlink("missing-target", self.root / "cases" / "S" / "table.json")
        except (OSError, NotImplementedError) as exc:  # Windows without the right
            self.skipTest(f"cannot create a symbolic link here: {exc}")
        with self.assertRaises(ValueError) as caught:
            semantic_hash(self.root)
        self.assertEqual(
            str(caught.exception),
            "Workflow output entry is not a plain file or folder: "
            + str(Path("cases", "S", "table.json")),
        )

    def test_an_output_deeper_than_the_recursion_limit_is_hashed(self):
        """Review round 12 (own check): os.walk and rglob recurse on Python 3.11, so a
        workflow output nested about 1,000 folders deep raised RecursionError, which the
        gate's handler (ValueError and OSError) does not catch: the workload crashed."""
        folder = self.root
        for _ in range(sys.getrecursionlimit() + 100):  # two bytes of path a level
            folder = folder / "d"
            folder.mkdir()
        (folder / "table.csv").write_text("v\n1\n", encoding="utf-8")

        def remove_deepest_first():  # shutil.rmtree recurses too on Python 3.11
            (folder / "table.csv").unlink()
            current = folder
            while current != self.root:
                current.rmdir()
                current = current.parent

        self.addCleanup(remove_deepest_first)
        before = semantic_hash(self.root)
        (folder / "table.csv").write_text("v\n2\n", encoding="utf-8")
        self.assertNotEqual(before, semantic_hash(self.root))

    def test_a_folder_the_walk_cannot_list_fails_the_gate_even_as_root(self):
        """W5 with root's file-permission override, where chmod(0) hides nothing: a
        listing error is a gate failure that names the folder, not a skipped folder."""
        (self.root / "hidden").mkdir()
        real = os.scandir

        def scandir(path):
            if Path(path).name == "hidden":
                raise PermissionError(13, "Permission denied", str(path))
            return real(path)

        with patch("runner_workload.os.scandir", side_effect=scandir):
            with self.assertRaisesRegex(
                ValueError, r"cannot be listed \(Permission denied\): hidden$"
            ):
                semantic_hash(self.root)

    def test_a_missing_or_file_output_root_names_the_cause(self):
        """Review round 12 (R12C-F1): a root the workflow never created, or a file in its
        place, read "cannot be listed: ." with the cause dropped, which points a reader to
        permissions; the output folder is not collected, so the reason is all there is."""
        (self.root / "a-file").write_text("x", encoding="utf-8")
        for root in (self.root / "never-created", self.root / "a-file"):
            with self.subTest(root=root.name):
                try:
                    os.scandir(root).close()
                except OSError as exc:
                    cause = exc.strerror
                else:
                    self.fail("the root should not be listable")
                expected = rf"^Workflow output folder cannot be listed \({re.escape(cause)}\): \.$"
                with self.assertRaisesRegex(ValueError, expected):
                    semantic_manifest(root)

    def test_manifest_records_every_file_and_its_comparison(self):
        self.compressed()
        self.ledger()
        (self.root / "artifact.bin").write_bytes(b"first")
        manifest = semantic_manifest(self.root)
        self.assertEqual(manifest["version"], 2)
        self.assertEqual(
            {row["path"] for row in manifest["records"]},
            {"metrics.json", "table.csv.gz", "ledger.jsonl", "artifact.bin"},
        )
        self.assertEqual(manifest["figures_present_nonempty"], ["figure.png"])
        self.assertTrue(all(row["comparison"] and row["sha256"] for row in manifest["records"]))

    def test_each_kind_of_output_is_compared_as_documented(self):
        """Mutation testing (round 8): no test spelled out the manifest, so a changed
        comparison for one kind of file (CSV, text, JSON key order, a nested folder)
        went unseen. Every expected value here is written out independently."""
        root = str(self.root)
        (self.root / "metrics.json").write_text(
            json.dumps({"b": [root + "/x", {"created_at": 1, "v": 2}], "a": 1}), encoding="utf-8"
        )
        (self.root / "rows.jsonl").write_text(
            json.dumps({"z": 1, "y": 2, "recorded_at": 5})
            + "\n\n"
            + json.dumps({"a": root})
            + "\n",
            encoding="utf-8",
        )
        self.compressed(b"v\n1\n")
        (self.root / "plain.csv").write_bytes(root.encode() + b",1\n")
        for suffix in (".html", ".md", ".txt", ".yaml", ".yml"):
            (self.root / f"note{suffix}").write_text(f"at {root}\n", encoding="utf-8")
        (self.root / "data.bin").write_bytes(root.encode())
        (self.root / "sub").mkdir()
        (self.root / "sub" / "inner.json").write_text('{"k": "v"}', encoding="utf-8")

        def row(path, comparison, payload):
            digest = hashlib.sha256(payload).hexdigest()
            return {"path": str(Path(path)), "comparison": comparison, "sha256": digest}

        text = "UTF-8 text; output root normalized"
        json_kind = "json; declared volatile keys and output root normalized"
        expected = {
            "version": 2,
            "volatile_json_keys": ["created_at", "created_utc", "recorded_at", "retrieved_at"],
            "records": [
                row("data.bin", "raw bytes; no undeclared exclusion", root.encode()),
                row("metrics.json", json_kind, b'{"a": 1, "b": ["$RUN/x", {"v": 2}]}'),
                row("note.html", text, b"at $RUN\n"),
                row("note.md", text, b"at $RUN\n"),
                row("note.txt", text, b"at $RUN\n"),
                row("note.yaml", text, b"at $RUN\n"),
                row("note.yml", text, b"at $RUN\n"),
                row("plain.csv", "CSV bytes", root.encode() + b",1\n"),
                row(
                    "rows.jsonl",
                    "jsonl; record order retained; declared volatile keys normalized",
                    b'[{"y": 2, "z": 1}, {"a": "$RUN"}]',
                ),
                row("sub/inner.json", json_kind, b'{"k": "v"}'),
                row(
                    "table.csv.gz",
                    "decompressed CSV bytes; gzip header metadata excluded",
                    b"v\n1\n",
                ),
            ],
            "figures_present_nonempty": ["figure.png"],
            "figure_byte_comparison": "excluded; source tables participate in the gate",
        }
        self.assertEqual(semantic_manifest(self.root), expected)

    def test_json_nested_too_deeply_fails_the_gate_with_a_reason(self):
        """Review round 10: a JSON or JSONL output nested past the recursion limit raised
        RecursionError, which main's gate handler (ValueError, OSError) does not catch,
        so the workload stopped with a traceback and no benchmark summary."""
        deep = "[" * 100000 + "]" * 100000
        for name in ("metrics.json", "rows.jsonl"):
            with self.subTest(name=name):
                (self.root / "metrics.json").write_text("{}", encoding="utf-8")
                (self.root / name).write_text(deep + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, f"^JSON nested too deeply: {name}$"):
                    semantic_manifest(self.root)
                (self.root / name).unlink()
        (self.root / "metrics.json").write_text("[[[1]]]", encoding="utf-8")
        semantic_manifest(self.root)

    def test_records_and_a_nonempty_figure_are_both_required(self):
        (self.root / "figure.png").unlink()
        with self.assertRaisesRegex(
            ValueError, "^Workflow produced no semantic records or figures$"
        ):
            semantic_manifest(self.root)
        (self.root / "metrics.json").unlink()
        (self.root / "figure.png").write_bytes(b"x")
        with self.assertRaisesRegex(
            ValueError, "^Workflow produced no semantic records or figures$"
        ):
            semantic_manifest(self.root)
        (self.root / "metrics.json").write_text("{}", encoding="utf-8")
        (self.root / "figure.png").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "^Empty figure$"):
            semantic_manifest(self.root)


@unittest.skipUnless(os.name == "posix", "the workload reads /proc and runs only on Linux")
class WorkloadOrderTests(unittest.TestCase):
    """INV-PR36-001 (round 14): the workload recorded a failed installed-dependency check
    and went on to run the product's format, lint, type, test, link, CLI and workflow
    steps in that environment; only the final exit showed it. Both dependency checks
    (the build environment before the wheels are built, the runtime environment after
    the wheels are installed) must stop the workload at once (CONTRACT.md W6)."""

    @staticmethod
    def expected_steps():
        steps = [
            "boundary-probe",
            "audit-guard-tests",
            "build-environment",
            "build-workspace",
            "create-environment",
            "install-workspace",
            "installed-graph",
            "format",
            "lint",
            "types",
            "tests",
            "links",
            "cli-invest-data",
            "cli-invest-mine",
            "cli-invest-eval",
        ]
        if sys.version_info[:2] == (3, 11):
            steps.append("hash-seed-repeat")
            for name in ("data-preparation", "data-mining-framework", "strategy-evaluation"):
                steps += [name + "-venv", name + "-install"]
                if name == "strategy-evaluation":
                    steps.append("evaluation-independent-import")
                steps.append(name + "-tests")
        return steps + [f"synth-S-{repetition}" for repetition in range(8)]

    WHEELS = ("invest_data", "invest_mining", "invest_evaluation")

    def run_workload(
        self,
        failing,
        link_in=None,
        differ_in=None,
        wall_seconds=None,
        probe_failure=None,
        timed_out=None,
    ):
        """Run main with every step faked: each records its call and exits 1 only for
        the step named ``failing`` (or for each name of a tuple); the boundary probe
        records its call as the step ``boundary-probe`` and raises ``probe_failure``
        when one is given; the build step writes an empty wheel per workspace
        package; a workflow step writes a tiny repeatable output, with a link in it for
        the step named ``link_in`` and another table value for the step named
        ``differ_in``; ``wall_seconds`` maps a step name to the wall time its record
        reports (0.0 otherwise); the step named ``timed_out`` reports a timeout with
        exit 124. Returns the exit status (the RuntimeError instead
        when the probe raised one), the recorded calls, the records the workload
        wrote (None where it wrote none: the summary, the benchmark rows, the
        environment record and each sample's manifest file, with each workflow
        output's own manifest, hash and byte count, and the lock file's hash) and
        the work folder."""
        calls = []
        failing = {failing} if isinstance(failing, str) else set(failing or ())

        def fake_probe(sentinel, host_pid, results):
            calls.append(
                {"name": "boundary-probe", "argv": [sentinel, host_pid, results], "cwd": None}
                | {"timeout": None, "env": None}
            )
            if probe_failure is not None:
                raise probe_failure

        def fake_execute(name, argv, cwd, results, timeout=1200, env=None):
            calls.append({"name": name, "argv": argv, "cwd": cwd, "timeout": timeout, "env": env})
            if name == "build-workspace":
                wheels = Path(argv[argv.index("--wheel-dir") + 1])
                for package in self.WHEELS:
                    (wheels / f"{package}-1.0-py3-none-any.whl").write_bytes(b"")
            if name.startswith("synth-S-"):
                destination = Path(argv[2])
                destination.mkdir(parents=True)
                rows = 2 if name == differ_in else 1
                (destination / "table.json").write_text(f'{{"rows": {rows}}}', encoding="utf-8")
                (destination / "figure.png").write_bytes(b"\x89PNG")
                if name == link_in:
                    (destination / "link").symlink_to("table.json")
            return {
                "name": name,
                "argv": argv,
                "exit": 124 if name == timed_out else int(name in failing),
                "timeout": name == timed_out,
                "wall_seconds": (wall_seconds or {}).get(name, 0.0),
                "child_cpu_seconds": 0.0,
            }

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input").mkdir()
            (root / "input/pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
            (root / "input/uv.lock").write_bytes(b"version = 1\n")
            (root / "work").mkdir()
            with (
                patch.object(runner_workload, "WORK", root / "work"),
                patch.object(runner_workload, "INPUT", root / "input"),
                patch.object(runner_workload, "prove_boundary", fake_probe),
                patch.object(runner_workload, "execute", fake_execute),
                patch.object(sys, "argv", ["runner_workload.py"]),
                # main() sets the module global from os.getpid(); restore it, so a later
                # test in a run as PID 1 does not inherit True.
                patch.object(runner_workload, "CONTAINER_INIT", runner_workload.CONTAINER_INIT),
            ):
                try:
                    status = runner_workload.main()
                except RuntimeError as error:
                    status = error
            results = root / "work/results"
            summary = results / "benchmark-summary.json"
            raw = results / "benchmark-raw.jsonl"
            environment = results / "environment.json"
            outputs = [
                call
                for call in calls
                if call["name"].startswith("synth-S-") and call["name"] != link_in
            ]
            records = {
                "summary": json.loads(summary.read_text("utf-8")) if summary.is_file() else None,
                "raw": (
                    [json.loads(line) for line in raw.read_text("utf-8").splitlines()]
                    if raw.is_file()
                    else None
                ),
                "environment": (
                    json.loads(environment.read_text("utf-8")) if environment.is_file() else None
                ),
                "manifests": {
                    path.name: json.loads(path.read_text("utf-8"))
                    for path in results.glob("*-semantic-manifest.json")
                },
                "outputs": {
                    call["name"]: {
                        "manifest": runner_workload.semantic_manifest(call["argv"][2]),
                        "hash": runner_workload.semantic_hash(call["argv"][2]),
                        "bytes": sum(
                            path.stat().st_size
                            for path in runner_workload.output_files(call["argv"][2])
                        ),
                    }
                    for call in outputs
                },
                "lock_sha256": hashlib.sha256((root / "input/uv.lock").read_bytes()).hexdigest(),
            }
            return status, calls, records, root / "work"

    @staticmethod
    def names(calls):
        return [call["name"] for call in calls]

    def test_every_step_runs_in_order_when_every_check_passes(self):
        status, calls, records, _ = self.run_workload(failing=None)
        names = self.names(calls)
        self.assertEqual(names, self.expected_steps())
        self.assertEqual(status, 0)
        self.assertLess(names.index("build-environment"), names.index("build-workspace"))
        self.assertLess(names.index("install-workspace"), names.index("installed-graph"))
        self.assertEqual(records["summary"]["valid_measured_samples"], 7)
        self.assertIsInstance(records["summary"]["median_seconds"], float)
        self.assertEqual(records["summary"]["test_failures_retained"], [])
        self.assertEqual([row["warmup"] for row in records["raw"]], [True] + [False] * 7)
        self.assertTrue(all(row["correctness_gate"] for row in records["raw"]))

    def test_both_locked_version_checks_use_the_environment_they_prove(self):
        """W6: the build check runs the build interpreter against the build lock, the
        runtime check runs the runtime interpreter against the runtime lock with the
        workspace prefix, and every later product command runs that interpreter with
        its folder first on PATH."""
        _, calls, _, work = self.run_workload(failing=None)
        by_name = {call["name"]: call for call in calls}
        verifier = str(runner_workload.AUDIT / "verify_installed.py")
        source = work / "source"
        build = by_name["build-environment"]
        self.assertEqual(
            build["argv"],
            [
                runner_workload.BUILD_PYTHON,
                verifier,
                "--requirements",
                runner_workload.BUILD_REQUIREMENTS,
            ],
        )
        self.assertEqual(build["cwd"], source)
        self.assertEqual(by_name["build-workspace"]["argv"][0], runner_workload.BUILD_PYTHON)
        runtime = str(work / "env/bin/python")
        wheels = [
            str(work / "built" / f"{package}-1.0-py3-none-any.whl") for package in self.WHEELS
        ]
        self.assertEqual(
            by_name["install-workspace"]["argv"],
            [runtime, "-m", "pip", "install", "--no-index", "--no-deps", *sorted(wheels)],
        )
        graph = by_name["installed-graph"]
        self.assertEqual(
            graph["argv"],
            [
                runtime,
                verifier,
                "--requirements",
                runner_workload.REQUIREMENTS,
                "--workspace-prefix",
                f"{work / 'env'}/",
            ],
        )
        self.assertEqual(graph["cwd"], source)
        path = f"{work / 'env/bin'}:/usr/local/bin:/usr/bin:/bin"
        self.assertEqual(graph["env"]["PATH"], path)
        later = calls[calls.index(graph) + 1 :]
        self.assertTrue(later)
        for call in later:
            name = call["name"]
            with self.subTest(step=name):
                if name.startswith("cli-"):
                    self.assertEqual(call["argv"], [str(work / "env/bin" / name[4:]), "--help"])
                elif name.startswith("synth-S-"):
                    workflow = str(source / "scripts/synthetic_workflow.sh")
                    self.assertEqual(call["argv"][:2], ["bash", workflow])
                    self.assertEqual(call["timeout"], 60)
                elif name in ("format", "lint", "types", "tests", "links", "hash-seed-repeat"):
                    self.assertEqual(call["argv"][0], runtime)
                    self.assertEqual(call["cwd"], source)
                else:
                    continue  # the independent installs run their own interpreters
                self.assertEqual(call["env"]["PATH"], path)

    def test_a_failed_dependency_check_stops_the_workload_at_once(self):
        steps = (
            "audit-guard-tests",
            "build-environment",
            "build-workspace",
            "create-environment",
            "install-workspace",
            "installed-graph",
        )
        for failing in steps:
            with self.subTest(failing=failing):
                status, calls, records, _ = self.run_workload(failing)
                expected = self.expected_steps()
                self.assertEqual(self.names(calls), expected[: expected.index(failing) + 1])
                self.assertEqual(status, 1)
                self.assertIsNone(records["summary"])
                # environment.json describes a container that passed the guard tests:
                # it is written after them and before the build (round 17 reviewer).
                self.assertEqual(records["environment"] is None, failing == "audit-guard-tests")

    def test_a_failed_product_check_is_recorded_but_stops_nothing(self):
        """PR #32's rule, kept: a red product check (here lint) lets every later step
        run and shows in the summary and in the exit status."""
        status, calls, records, _ = self.run_workload("lint")
        self.assertEqual(self.names(calls), self.expected_steps())
        self.assertEqual(status, 1)
        self.assertEqual(records["summary"]["test_failures_retained"], ["lint"])
        self.assertEqual(records["summary"]["valid_measured_samples"], 7)

    def test_a_failed_independent_install_skips_only_its_own_later_steps(self):
        if sys.version_info[:2] != (3, 11):
            self.skipTest("the independent installs run only on Python 3.11")
        cases = {
            "data-preparation-venv": ["data-preparation-install", "data-preparation-tests"],
            "data-mining-framework-install": ["data-mining-framework-tests"],
            "strategy-evaluation-install": [
                "evaluation-independent-import",
                "strategy-evaluation-tests",
            ],
        }
        for failing, skipped in cases.items():
            with self.subTest(failing=failing):
                status, calls, records, _ = self.run_workload(failing)
                expected = [step for step in self.expected_steps() if step not in skipped]
                self.assertEqual(self.names(calls), expected)
                self.assertEqual(status, 1)
                self.assertEqual(records["summary"]["test_failures_retained"], [failing])

    def test_a_failed_workflow_case_ends_the_measurement(self):
        status, calls, records, _ = self.run_workload("synth-S-3")
        expected = self.expected_steps()
        self.assertEqual(self.names(calls), expected[: expected.index("synth-S-3") + 1])
        self.assertEqual(status, 1)
        self.assertEqual(records["summary"]["valid_measured_samples"], 2)
        self.assertIsNone(records["summary"]["median_seconds"])
        self.assertEqual(records["summary"]["test_failures_retained"], [])
        gates = [row["correctness_gate"] for row in records["raw"]]
        self.assertEqual(gates, [True, True, True, False])

    @unittest.skipUnless(os.name == "posix", "a link in the workload's output")
    def test_a_workflow_output_the_gate_refuses_ends_the_measurement(self):
        """W5: a link in a workflow output makes the semantic gate raise; the sample
        records the refusal and its reason, and the measurement ends there too
        (round 14 reviewer: the gate's exception branch had no test)."""
        status, calls, records, _ = self.run_workload(None, link_in="synth-S-2")
        expected = self.expected_steps()
        self.assertEqual(self.names(calls), expected[: expected.index("synth-S-2") + 1])
        self.assertEqual(status, 1)
        gates = [row["correctness_gate"] for row in records["raw"]]
        self.assertEqual(gates, [True, True, False])
        self.assertIn("link", records["raw"][-1]["reason"])
        self.assertEqual(records["summary"]["valid_measured_samples"], 1)

    def test_a_workflow_output_that_differs_fails_the_gate_and_ends_the_measurement(self):
        """The gate compares every later sample with the first one: a sample whose
        output differs (here one table value) records its own hash with
        correctness_gate false, and the measurement ends there (round 15 reviewer:
        every faked output was the same, so a comparison that always passed, or that
        compared each output with itself, survived these tests)."""
        status, calls, records, _ = self.run_workload(None, differ_in="synth-S-4")
        expected = self.expected_steps()
        self.assertEqual(self.names(calls), expected[: expected.index("synth-S-4") + 1])
        self.assertEqual(status, 1)
        rows = records["raw"]
        self.assertEqual([row["correctness_gate"] for row in rows], [True] * 4 + [False])
        self.assertEqual(len({row["semantic_hash"] for row in rows}), 2)
        self.assertNotEqual(rows[4]["semantic_hash"], rows[0]["semantic_hash"])
        self.assertNotIn("reason", rows[4])
        self.assertEqual(records["summary"]["valid_measured_samples"], 3)
        self.assertIsNone(records["summary"]["median_seconds"])
        self.assertEqual(records["summary"]["test_failures_retained"], [])

    def test_the_summary_statistics_come_from_the_measured_samples(self):
        """median_seconds is the median of the seven measured samples (not their mean),
        min_seconds and max_seconds their extremes, and the warm-up sample is in none."""
        seconds = (50.0, 3.0, 1.0, 8.0, 2.0, 9.0, 4.0, 30.0)
        times = {f"synth-S-{repetition}": value for repetition, value in enumerate(seconds)}
        _, _, records, _ = self.run_workload(None, wall_seconds=times)
        self.assertEqual([row["wall_seconds"] for row in records["raw"]], list(seconds))
        summary = records["summary"]
        self.assertEqual(summary["valid_measured_samples"], 7)
        self.assertEqual(summary["median_seconds"], 4.0)  # the mean would be 8.14...
        self.assertEqual(summary["min_seconds"], 1.0)
        self.assertEqual(summary["max_seconds"], 30.0)

    def test_the_hash_seed_repeat_and_the_independent_installs_prove_what_they_claim(self):
        """Python 3.11 only: the hash-seed repeat runs the product tests under another
        hash seed than the container's fixed one; each independent install makes its
        own interpreter, installs that package's wheel (and invest_data's) with pytest
        from the image's wheelhouse only, and runs that package's tests; the evaluation
        import check asserts that invest_mining is absent there."""
        if sys.version_info[:2] != (3, 11):
            self.skipTest("the hash-seed repeat and the independent installs run only on 3.11")
        _, calls, _, work = self.run_workload(None)
        by_name = {call["name"]: call for call in calls}
        runtime = str(work / "env/bin/python")
        source = work / "source"
        repeat = by_name["hash-seed-repeat"]
        self.assertEqual(repeat["argv"], [runtime, "-m", "pytest"])
        self.assertEqual(repeat["cwd"], source)
        self.assertEqual(repeat["env"]["PYTHONHASHSEED"], "12345")
        self.assertNotEqual(by_name["tests"]["env"].get("PYTHONHASHSEED"), "12345")
        wheel = lambda package: str(work / "built" / f"{package}-1.0-py3-none-any.whl")  # noqa: E731
        components = {
            "data-preparation": ("data-pipeline/data-preparation", "invest_data"),
            "data-mining-framework": ("data-mining-framework", "invest_mining"),
            "strategy-evaluation": ("strategy-evaluation", "invest_evaluation"),
        }
        for name, (component, package) in components.items():
            with self.subTest(component=name):
                isolated = work / f"independent-{name}"
                interpreter = str(isolated / "bin/python")
                self.assertEqual(
                    by_name[name + "-venv"]["argv"], [sys.executable, "-m", "venv", str(isolated)]
                )
                self.assertEqual(
                    by_name[name + "-install"]["argv"],
                    [
                        interpreter,
                        "-m",
                        "pip",
                        "install",
                        "--no-index",
                        "--find-links=/wheelhouse",
                        *sorted({wheel("invest_data"), wheel(package)}),
                        "pytest",
                    ],
                )
                self.assertEqual(
                    by_name[name + "-tests"]["argv"],
                    [
                        interpreter,
                        "-m",
                        "pytest",
                        "-p",
                        "no:cacheprovider",
                        str(source / component / "tests"),
                    ],
                )
        self.assertEqual(
            by_name["evaluation-independent-import"]["argv"],
            [
                str(work / "independent-strategy-evaluation/bin/python"),
                "-c",
                "import importlib.util as u; assert u.find_spec('invest_mining') is None",
            ],
        )

    def test_the_boundary_probe_runs_first_and_its_failure_stops_the_workload(self):
        """W1, and the README's "failed boundary probes stop product execution": the
        probe is the workload's first act, before the guard tests, and a probe that
        raises ends main before any step runs (round 16 reviewer: these tests replaced
        the probe with a no-op, so a main that never ran it, or ran it after the guard
        tests, passed them)."""
        status, calls, _, work = self.run_workload(None)
        self.assertEqual(status, 0)
        self.assertEqual(
            calls[0],
            {
                "name": "boundary-probe",
                "argv": [None, None, work / "results"],
                "cwd": None,
                "timeout": None,
                "env": None,
            },
        )
        failure = RuntimeError("Execution boundary probe failed; no project code imported")
        status, calls, records, _ = self.run_workload(None, probe_failure=failure)
        self.assertIs(status, failure)
        self.assertEqual(self.names(calls), ["boundary-probe"])
        self.assertEqual(
            (records["summary"], records["raw"], records["environment"]), (None, None, None)
        )

    def test_a_failed_warm_up_ends_the_measurement(self):
        """W5: the measurement ends at the first false gate, also the warm-up's (every
        earlier test failed a later sample, so a loop that went on after a failed
        warm-up passed them)."""
        status, calls, records, _ = self.run_workload("synth-S-0")
        expected = self.expected_steps()
        self.assertEqual(self.names(calls), expected[: expected.index("synth-S-0") + 1])
        self.assertEqual(status, 1)
        self.assertEqual([row["correctness_gate"] for row in records["raw"]], [False])
        summary = records["summary"]
        self.assertEqual(summary["valid_measured_samples"], 0)
        self.assertEqual(
            (summary["median_seconds"], summary["min_seconds"], summary["max_seconds"]),
            (None, None, None),
        )

    def test_every_failed_product_check_is_retained(self):
        status, calls, records, _ = self.run_workload(("lint", "types", "cli-invest-eval"))
        self.assertEqual(self.names(calls), self.expected_steps())
        self.assertEqual(status, 1)
        self.assertEqual(
            records["summary"]["test_failures_retained"], ["lint", "types", "cli-invest-eval"]
        )

    def test_the_records_describe_the_workflow_that_ran(self):
        """The benchmark rows, the summary, each sample's manifest file and
        environment.json are the evidence a reader gets: a row's parameters are the
        ones its workflow step was given, its hash is the hash of the whole manifest
        (the figure list included) written beside it, its byte count is the output's,
        and environment.json hashes the staged lock file."""
        _, calls, records, _ = self.run_workload(None, differ_in="synth-S-5")
        by_name = {call["name"]: call for call in calls}
        version = runner_workload.SEMANTIC_GATE_VERSION
        self.assertEqual(records["summary"]["semantic_gate_version"], version)
        self.assertEqual(len(records["raw"]), 6)
        for row in records["raw"]:
            with self.subTest(sample=row["name"]):
                env = by_name[row["name"]]["env"]
                self.assertEqual(
                    (env["INSTRUMENTS"], env["DAYS"], env["TRIALS"]),
                    (str(row["instruments"]), str(row["sessions"]), str(row["trials"])),
                )
                self.assertEqual(row["semantic_gate_version"], version)
                self.assertEqual(
                    (row["case"], row["repetition"]), ("synth-S", int(row["name"][8:]))
                )
                output = records["outputs"][row["name"]]
                self.assertEqual(row["semantic_hash"], output["hash"])
                self.assertEqual(row["output_bytes"], output["bytes"])
                written = records["manifests"][row["semantic_manifest"]]
                self.assertEqual(written, output["manifest"])
                self.assertEqual(
                    row["semantic_hash"],
                    hashlib.sha256(json.dumps(written, sort_keys=True).encode()).hexdigest(),
                )
        environment = records["environment"]
        self.assertEqual(environment["lock_sha256"], records["lock_sha256"])
        self.assertEqual(environment["hash_seed"], os.environ.get("PYTHONHASHSEED"))
        self.assertIs(environment["parallel_benchmarks"], False)

    def test_the_product_commands_are_pinned(self):
        """W6 names the product commands: one that checks less (a format step without
        --check, which would rewrite the source copy and pass; a lint step with
        --exit-zero; a type check of one component; a links step that runs nothing;
        guard tests without a module; a build without --no-build-isolation) must not
        pass these tests (round 15 noted the coverage report flag as unpinned)."""
        _, calls, _, work = self.run_workload(None)
        by_name = {call["name"]: call for call in calls}
        source, runtime = work / "source", str(work / "env/bin/python")
        parts = ["data-pipeline/data-preparation", "data-mining-framework", "strategy-evaluation"]
        expected = {
            "audit-guard-tests": [
                sys.executable,
                "-m",
                "unittest",
                "-v",
                "test_guards",
                "test_output_collection",
                "test_execution_logs",
            ],
            "build-workspace": [
                runner_workload.BUILD_PYTHON,
                "-m",
                "pip",
                "wheel",
                "--no-index",
                "--no-deps",
                "--no-build-isolation",
                "--wheel-dir",
                str(work / "built"),
                *[str(source / part) for part in parts],
            ],
            "create-environment": [
                sys.executable,
                "-m",
                "venv",
                "--system-site-packages",
                str(work / "env"),
            ],
            "format": [runtime, "-m", "ruff", "format", "--check", "."],
            "lint": [runtime, "-m", "ruff", "check", "."],
            "types": [runtime, "-m", "mypy", *[str(source / part / "src") for part in parts]],
            "tests": [
                runtime,
                "-m",
                "pytest",
                "--cov=invest_data",
                "--cov=invest_mining",
                "--cov=invest_evaluation",
                "--cov-branch",
                "--cov-report=term-missing",
                f"--cov-report=json:{work / 'results/coverage.json'}",
                "--durations=25",
            ],
            "links": [runtime, "scripts/check_markdown_links.py"],
        }
        for name, argv in expected.items():
            with self.subTest(step=name):
                self.assertEqual(by_name[name]["argv"], argv)
        self.assertEqual(by_name["audit-guard-tests"]["cwd"], runner_workload.AUDIT)
        self.assertEqual(by_name["audit-guard-tests"]["timeout"], 60)
        for name in ("format", "lint", "types", "tests", "links"):
            self.assertEqual(by_name[name]["env"]["COVERAGE_FILE"], str(work / "coverage-data"))

    def test_a_step_that_timed_out_is_a_retained_failure(self):
        """A product step that ``execute`` killed at its timeout records exit 124 with
        timeout true: the summary lists it with the other failed checks and the workload
        exits 1 (round 17 reviewer: no faked step ever timed out, so a summary that left
        timed-out steps out passed these tests)."""
        status, calls, records, _ = self.run_workload(None, timed_out="tests")
        self.assertEqual(self.names(calls), self.expected_steps())
        self.assertEqual(status, 1)
        self.assertEqual(records["summary"]["test_failures_retained"], ["tests"])
        self.assertEqual(records["summary"]["valid_measured_samples"], 7)

    def test_every_step_runs_in_its_documented_folder(self):
        """The guard tests run in the runner folder, the build, the environments, the
        product checks and the synthetic workflow in the source copy, and the CLIs and
        the independent installs in the work folder (round 17 reviewer: only the guard
        tests' and the product checks' folders were pinned)."""
        _, calls, _, work = self.run_workload(None)
        in_work = (
            "cli-",
            "data-preparation-",
            "data-mining-framework-",
            "strategy-evaluation-",
            "evaluation-independent-",
        )
        for call in calls[1:]:
            name = call["name"]
            with self.subTest(step=name):
                if name == "audit-guard-tests":
                    self.assertEqual(call["cwd"], runner_workload.AUDIT)
                elif name.startswith(in_work):
                    self.assertEqual(call["cwd"], work)
                else:
                    self.assertEqual(call["cwd"], work / "source")


class InstalledGraphTests(unittest.TestCase):
    def test_continuation_and_hashes_are_parsed(self):
        text = "# a lock\n\ndemo==1.2 \\\n    --hash=sha256:abcdef \\\n    --hash=sha256:fedcba\n"
        parsed = applicable_requirements(text)
        self.assertEqual([str(item) for item in parsed], ["demo==1.2"])

    def test_python_specific_versions_are_selected(self):
        text = "numpy==2.4.6 ; python_version < '3.12'\nnumpy==2.5.3 ; python_version >= '3.12'\n"
        old = applicable_requirements(text, {"python_version": "3.11"})
        new = applicable_requirements(text, {"python_version": "3.13"})
        self.assertEqual(str(old[0].specifier), "==2.4.6")
        self.assertEqual(str(new[0].specifier), "==2.5.3")

    def test_actual_version_drift_is_rejected(self):
        parsed = applicable_requirements("demo==1.2\n")
        with self.assertRaisesRegex(ValueError, "installed 1.3"):
            verify_versions(parsed, lambda name: "1.3")

    def test_matching_version_is_recorded(self):
        parsed = applicable_requirements("demo==1.2\n")
        self.assertEqual(
            verify_versions(parsed, {"demo": "1.2"}.__getitem__),
            [{"name": "demo", "version": "1.2"}],
        )

    def test_the_verifier_prints_every_version_it_proved(self):
        """Review round 19 (R19C-T2): the command-line test read only the keys of the
        printed record, so a verifier that printed "resolved": [] after checking every
        version (the installed-graph log is the evidence of what was proved) passed."""
        import importlib.metadata

        version = importlib.metadata.version("packaging")
        script = Path(__file__).resolve().parent / "verify_installed.py"
        with tempfile.TemporaryDirectory() as directory:
            listed = Path(directory) / "requirements.txt"
            listed.write_text(
                f"# exported\npackaging=={version} \\\n    --hash=sha256:0\n", encoding="ascii"
            )
            run = subprocess.run(
                [sys.executable, "-I", str(script), "--requirements", str(listed)],
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertEqual(run.returncode, 0, run.stderr)
        printed = json.loads(run.stdout)
        self.assertEqual(printed["resolved"], [{"name": "packaging", "version": version}])
        self.assertEqual((printed["origins"], printed["python"]), ({}, sys.version))

    def test_the_verifier_checks_workspace_origins_only_with_a_prefix(self):
        """Round 14 (W6): the build environment is verified with the same script, and it
        holds no workspace package, so the origin check runs only when a prefix is
        given; a prefix that no workspace package comes from still fails."""
        import importlib.metadata

        here = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as directory:
            listed = Path(directory) / "requirements.txt"
            listed.write_text(
                f"packaging=={importlib.metadata.version('packaging')} --hash=sha256:0\n",
                encoding="ascii",
            )
            argv = [sys.executable, "-I", str(here / "verify_installed.py"), "--requirements"]
            alone = subprocess.run([*argv, str(listed)], capture_output=True, text=True)
            self.assertEqual(alone.returncode, 0, alone.stderr)
            self.assertEqual(sorted(json.loads(alone.stdout)), ["origins", "python", "resolved"])
            self.assertEqual(json.loads(alone.stdout)["origins"], {})
            prefixed = subprocess.run(
                [*argv, str(listed), "--workspace-prefix", directory + os.sep],
                capture_output=True,
                text=True,
            )
            self.assertEqual(prefixed.returncode, 1)
            self.assertIn("Wrong installed workspace origin for invest_data", prefixed.stderr)
            listed.write_text("packaging==0.0.1\n", encoding="ascii")
            drifted = subprocess.run([*argv, str(listed)], capture_output=True, text=True)
            self.assertEqual(drifted.returncode, 1)
            self.assertIn("packaging: installed", drifted.stderr)
            # Planted workspace packages: every origin is checked by name against the prefix.
            listed.write_text(
                f"packaging=={importlib.metadata.version('packaging')}\n", encoding="ascii"
            )
            planted = Path(directory) / "planted"
            packages = ("invest_data", "invest_mining", "invest_evaluation")
            for name in packages:
                (planted / name).mkdir(parents=True)
                (planted / name / "__init__.py").write_text("", encoding="ascii")
            loader = [
                sys.executable,
                "-I",
                "-c",
                "import runpy, sys\nsys.path.insert(0, sys.argv[1])\nsys.argv = sys.argv[2:]\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')",
                str(planted),
                str(here / "verify_installed.py"),
                "--requirements",
                str(listed),
            ]
            run = lambda prefix: subprocess.run(  # noqa: E731
                [*loader, "--workspace-prefix", prefix], capture_output=True, text=True
            )
            accepted = run(str(planted) + os.sep)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            self.assertEqual(
                json.loads(accepted.stdout)["origins"],
                {name: str(planted / name / "__init__.py") for name in packages},
            )
            elsewhere = run(str(Path(directory) / "other") + os.sep)
            self.assertEqual(elsewhere.returncode, 1)
            self.assertIn("Wrong installed workspace origin for invest_data", elsewhere.stderr)
            shutil.rmtree(planted / "invest_evaluation")
            partial = run(str(planted) + os.sep)
            self.assertEqual(partial.returncode, 1)
            self.assertIn("Wrong installed workspace origin for invest_evaluation", partial.stderr)


if __name__ == "__main__":
    unittest.main()
