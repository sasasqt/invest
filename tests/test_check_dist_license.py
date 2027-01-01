"""The built-archive license check used by CI: good archives pass, and each way a tested
license entry or license field can go wrong or be shadowed fails. At the end, a drift check on
the CI_CD_GUIDELINES.md `wheels` row and on the build and license steps of the `wheels` job;
`_wheels_doc_problems` says what it reads."""

from __future__ import annotations

import bz2
import contextlib
import gzip
import importlib.util
import io
import os
import stat
import struct
import subprocess
import sys
import tarfile
import time
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Literal, assert_never, cast

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "dist_license", ROOT / "scripts/check_dist_license.py"
)
assert _spec and _spec.loader
dist_license = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = dist_license  # dataclasses look the module up by name
_spec.loader.exec_module(dist_license)

LICENSE_TEXT = b"GNU AFFERO GENERAL PUBLIC LICENSE\nVersion 3\n"
EXPRESSION = "AGPL-3.0-or-later"
MEMBERS = {"pkg-a": "pkg_a", "pkg-b": "pkg_b"}
VERSION = "0.1.0"
Builder = Callable[..., Path]


def _no_warning() -> contextlib.AbstractContextManager[None]:
    return contextlib.nullcontext()


def _metadata(project: str, **override: str | None) -> bytes:
    fields: dict[str, str | None] = {
        "Metadata-Version": "2.4",
        "Name": project,
        "Version": VERSION,
        "License-Expression": EXPRESSION,
        "License-File": "LICENSE",
    }
    fields.update(override)
    lines = [f"{key}: {value}" for key, value in fields.items() if value is not None]
    return ("\n".join(lines) + "\n\nLong description: License-File: LICENSE\n").encode()


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    members = ", ".join(f'"{folder}"' for folder in MEMBERS)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "root"\n\n[tool.uv.workspace]\nmembers = [{members}]\n',
        encoding="utf-8",
    )
    for project in MEMBERS:
        (root / project).mkdir()
        (root / project / "pyproject.toml").write_text(
            f'[project]\nname = "{project}"\nlicense = "{EXPRESSION}"\n'
            'license-files = ["LICENSE"]\n',
            encoding="utf-8",
        )
    (root / "LICENSE").write_bytes(LICENSE_TEXT)
    return root


def _wheel(
    dist: Path, name: str, metadata: bytes, license_bytes: bytes | None = LICENSE_TEXT
) -> Path:
    path = dist / f"{name}-{VERSION}-py3-none-any.whl"
    dist_info = f"{name}-{VERSION}.dist-info"
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr(f"{name}/__init__.py", "")
        wheel.writestr(f"{dist_info}/METADATA", metadata)
        if license_bytes is not None:
            wheel.writestr(f"{dist_info}/licenses/LICENSE", license_bytes)
    return path


def _add(archive: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


def _sdist(
    dist: Path, name: str, metadata: bytes, license_bytes: bytes | None = LICENSE_TEXT
) -> Path:
    path = dist / f"{name}-{VERSION}.tar.gz"
    prefix = f"{name}-{VERSION}"
    with tarfile.open(path, "w:gz") as sdist:
        _add(sdist, f"{prefix}/PKG-INFO", metadata)
        _add(sdist, f"{prefix}/pyproject.toml", b"[project]\n")
        if license_bytes is not None:
            _add(sdist, f"{prefix}/LICENSE", license_bytes)
    return path


def _good_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    dist.mkdir()
    for project, name in MEMBERS.items():
        _wheel(dist, name, _metadata(project))
        _sdist(dist, name, _metadata(project))
    (dist / ".gitignore").write_text("*\n", encoding="utf-8")
    return dist


def _run(dist: Path, root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    status = dist_license.main([str(dist), "--root", str(root)])
    return status, capsys.readouterr().out


def test_good_archives_pass_and_other_files_are_ignored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    status, out = _run(_good_dist(tmp_path), root, capsys)
    assert status == 0, out
    assert "4 archive(s) passed, 0 problem(s)" in out


@pytest.mark.parametrize("build", [_wheel, _sdist])
@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"License-Expression": None}, "License-Expression [] is not"),
        ({"License-Expression": "MIT"}, "License-Expression ['MIT'] is not"),
        ({"License-File": None}, "no License-File: LICENSE entry"),
        ({"License-File": "COPYING"}, "no License-File: LICENSE entry"),
        ({"Metadata-Version": "2.3"}, "older than 2.4"),
        ({"Metadata-Version": "2.x"}, "is not a metadata version"),
        ({"Name": "other"}, "Name 'other' is not 'pkg_a'"),
    ],
)
def test_wrong_metadata_fails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    build: Builder,
    override: dict[str, str | None],
    message: str,
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    build(dist, "pkg_a", _metadata("pkg-a", **override))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert message in out


def test_duplicate_license_expression_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    doubled = _metadata("pkg-a").replace(
        b"License-File", f"License-Expression: {EXPRESSION}\nLicense-File".encode(), 1
    )
    _wheel(dist, "pkg_a", doubled)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "License-Expression ['AGPL-3.0-or-later', 'AGPL-3.0-or-later'] is not" in out


@pytest.mark.parametrize("build", [_wheel, _sdist])
def test_missing_license_file_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Builder
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    build(dist, "pkg_b", _metadata("pkg-b"), license_bytes=None)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "/LICENSE" in out and ("no pkg_b" in out or "no regular file pkg_b" in out)


@pytest.mark.parametrize("build", [_wheel, _sdist])
def test_changed_license_text_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Builder
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    build(dist, "pkg_b", _metadata("pkg-b"), license_bytes=LICENSE_TEXT[:-1])
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "differs from the root LICENSE" in out


@pytest.mark.parametrize(
    ("kind", "message"),
    [
        (tarfile.SYMTYPE, "entries ['pkg_a-0.1.0/LICENSE'] are links or special files"),
        (tarfile.DIRTYPE, "no regular file pkg_a-0.1.0/LICENSE"),
    ],
    ids=["symlink", "folder"],
)
def test_license_entry_that_is_not_a_regular_file_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: bytes, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    path = _sdist(dist, "pkg_a", _metadata("pkg-a"), license_bytes=None)
    with tarfile.open(path, "w:gz") as sdist:
        _add(sdist, f"pkg_a-{VERSION}/PKG-INFO", _metadata("pkg-a"))
        link = tarfile.TarInfo(f"pkg_a-{VERSION}/LICENSE")
        link.type = kind
        link.linkname = "../../outside" if kind == tarfile.SYMTYPE else ""
        sdist.addfile(link)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert message in out


@pytest.mark.parametrize("suffix", [f"-{VERSION}-py3-none-any.whl", f"-{VERSION}.tar.gz"])
def test_missing_or_extra_archive_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], suffix: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    kind = "wheel" if suffix.endswith(".whl") else "sdist"
    (dist / f"pkg_a{suffix}").unlink()
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"pkg_a: expected one {kind}, found []" in out


def test_second_wheel_for_a_member_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    second = dist / "pkg_a-0.2.0-py3-none-any.whl"
    second.write_bytes((dist / f"pkg_a-{VERSION}-py3-none-any.whl").read_bytes())
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "pkg_a: expected one wheel, found" in out


def test_archive_of_no_member_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _wheel(dist, "stranger", _metadata("stranger"))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "belongs to no workspace member" in out


@pytest.mark.parametrize("name", [f"pkg_a-{VERSION}-py3-none-any.whl", f"pkg_a-{VERSION}.tar.gz"])
def test_corrupt_archive_fails_without_a_crash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    (dist / name).write_bytes(b"not an archive")
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "cannot read the" in out


def test_wheel_without_one_metadata_file_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with zipfile.ZipFile(dist / f"pkg_a-{VERSION}-py3-none-any.whl", "a") as wheel:
        wheel.writestr("other-1.0.dist-info/METADATA", _metadata("pkg-a"))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"expected only the pkg_a-{VERSION}.dist-info folder" in out


def test_unreadable_inputs_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path)
    assert dist_license.main([str(tmp_path / "missing"), "--root", str(root)]) == 2
    dist = _good_dist(tmp_path)
    (root / "LICENSE").unlink()
    assert dist_license.main([str(dist), "--root", str(root)]) == 2
    (root / "LICENSE").write_bytes(LICENSE_TEXT)
    (root / "pkg-b" / "pyproject.toml").write_text("[project]\nname = 3\n", encoding="utf-8")
    assert dist_license.main([str(dist), "--root", str(root)]) == 2
    (root / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers = []\n", encoding="utf-8")
    assert dist_license.main([str(dist), "--root", str(root)]) == 2
    assert "error:" in capsys.readouterr().err


def test_this_workspace_declares_a_license_for_every_member() -> None:
    members = dist_license.workspace_members(ROOT)
    assert len(members) == 3
    assert {member.license for member in members} == {EXPRESSION}
    assert {member.name for member in members} == {
        "invest_data",
        "invest_mining",
        "invest_evaluation",
    }


def test_wheel_whose_dist_info_folder_names_another_package_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    path = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    path.unlink()
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr("other-9.dist-info/METADATA", _metadata("pkg-a"))
        wheel.writestr("other-9.dist-info/licenses/LICENSE", LICENSE_TEXT)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"expected only the pkg_a-{VERSION}.dist-info folder" in out


@pytest.mark.parametrize("link_type", [tarfile.SYMTYPE, tarfile.LNKTYPE])
def test_sdist_license_that_links_to_the_right_text_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], link_type: bytes
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    prefix = f"pkg_a-{VERSION}"
    path = dist / f"{prefix}.tar.gz"
    with tarfile.open(path, "w:gz") as sdist:
        _add(sdist, f"{prefix}/PKG-INFO", _metadata("pkg-a"))
        _add(sdist, f"{prefix}/docs/LICENSE", LICENSE_TEXT)
        link = tarfile.TarInfo(f"{prefix}/LICENSE")
        link.type = link_type
        link.linkname = "docs/LICENSE" if link_type == tarfile.SYMTYPE else f"{prefix}/docs/LICENSE"
        sdist.addfile(link)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"entries ['{prefix}/LICENSE'] are links or special files" in out


def test_non_ascii_metadata_is_reported_on_a_legacy_code_page(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _wheel(dist, "pkg_a", _metadata("pkg-a", Name="pkg-aα"))
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/check_dist_license.py"),
            str(dist),
            "--root",
            str(root),
        ],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        check=False,
    )
    assert result.returncode == 1, result.stderr
    assert b"Traceback" not in result.stderr
    assert b"Name 'pkg-a" in result.stdout


@pytest.mark.parametrize(
    ("alias", "message"),
    [
        ("./{prefix}/LICENSE", "not plain relative paths"),
        ("{prefix}/./LICENSE", "not plain relative paths"),
        ("{prefix}/LICENSE", "write the same file on some systems"),
    ],
)
def test_sdist_with_a_second_license_entry_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], alias: str, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    prefix = f"pkg_a-{VERSION}"
    with tarfile.open(dist / f"{prefix}.tar.gz", "w:gz") as sdist:
        _add(sdist, f"{prefix}/PKG-INFO", _metadata("pkg-a"))
        _add(sdist, f"{prefix}/LICENSE", LICENSE_TEXT)
        _add(sdist, alias.format(prefix=prefix), b"other text\n")
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert message in out


def test_sdist_with_a_second_pkg_info_entry_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    prefix = f"pkg_a-{VERSION}"
    with tarfile.open(dist / f"{prefix}.tar.gz", "w:gz") as sdist:
        _add(sdist, f"{prefix}/PKG-INFO", _metadata("pkg-a"))
        _add(sdist, f"./{prefix}/PKG-INFO", _metadata("pkg-a", **{"License-Expression": "MIT"}))
        _add(sdist, f"{prefix}/LICENSE", LICENSE_TEXT)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"entries ['./{prefix}/PKG-INFO'] are not plain relative paths" in out


@pytest.mark.parametrize(
    ("alias", "message"),
    [
        ("./{dist_info}/licenses/LICENSE", "not plain relative paths"),
        ("{dist_info}/licenses/LICENSE", "write the same file on some systems"),
    ],
)
def test_wheel_with_a_second_license_entry_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], alias: str, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    dist_info = f"pkg_a-{VERSION}.dist-info"
    with (
        pytest.warns(UserWarning, match="Duplicate name")
        if alias.startswith("{")
        else _no_warning(),
        zipfile.ZipFile(dist / f"pkg_a-{VERSION}-py3-none-any.whl", "a") as wheel,
    ):
        wheel.writestr(alias.format(dist_info=dist_info), b"other text\n")
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert message in out


def test_wheel_with_a_second_dist_info_folder_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with zipfile.ZipFile(dist / f"pkg_a-{VERSION}-py3-none-any.whl", "a") as wheel:
        wheel.writestr("other-9.dist-info/RECORD", "")
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "other-9.dist-info" in out and "expected only" in out


@pytest.mark.parametrize("name", ["pkg_a-0.1.0-py3-none.whl", "pkg_a-0.1.0-1-x-py3-none-any.whl"])
def test_wheel_file_name_with_wrong_parts_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    good = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    good.rename(dist / name)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "not a wheel file name" in out


def test_wheel_with_a_build_tag_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    good = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    good.rename(dist / f"pkg_a-{VERSION}-1-py3-none-any.whl")
    status, out = _run(dist, root, capsys)
    assert status == 0, out


def test_wheel_without_metadata_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    path = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    path.unlink()
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr(f"pkg_a-{VERSION}.dist-info/licenses/LICENSE", LICENSE_TEXT)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"no regular file pkg_a-{VERSION}.dist-info/METADATA" in out


def test_wheel_with_a_license_folder_in_place_of_the_file_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    dist_info = f"pkg_a-{VERSION}.dist-info"
    _wheel_entries(
        dist,
        [(f"{dist_info}/METADATA", _metadata("pkg-a")), (f"{dist_info}/licenses/LICENSE/", b"")],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"no regular file {dist_info}/licenses/LICENSE" in out


def _sdist_entries(dist: Path, entries: list[tuple[str, bytes]]) -> None:
    with tarfile.open(dist / f"pkg_a-{VERSION}.tar.gz", "w:gz") as sdist:
        for name, data in entries:
            _add(sdist, name, data)


def _wheel_entries(dist: Path, entries: list[tuple[str, bytes]]) -> None:
    path = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    path.unlink()
    with zipfile.ZipFile(path, "w") as wheel:
        for name, data in entries:
            info = zipfile.ZipInfo(name)
            info.filename = name  # on Windows ZipInfo turns a backslash into a slash
            wheel.writestr(info, data)


def _not_plain_message(name: str) -> str:
    """What the check says about a wheel entry whose name is not a plain path. On Windows
    zipfile reads a backslash as a slash, and the check reports that difference instead."""
    if zipfile.ZipInfo(name).filename != name:
        return "are named differently by some readers"
    return "are not plain relative paths"


@pytest.mark.parametrize(
    "license_name",
    ["{p}\\LICENSE", "{p}/x/../LICENSE", "/{p}/LICENSE", "{p}//LICENSE", "./{p}/LICENSE"],
)
def test_sdist_entry_names_unpackers_place_elsewhere_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], license_name: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    prefix = f"pkg_a-{VERSION}"
    _sdist_entries(
        dist,
        [(f"{prefix}/PKG-INFO", _metadata("pkg-a")), (license_name.format(p=prefix), LICENSE_TEXT)],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "not plain relative paths" in out


@pytest.mark.parametrize(
    "license_name",
    ["{d}\\licenses\\LICENSE", "{d}/licenses/../licenses/LICENSE", "/{d}/licenses/LICENSE"],
)
def test_wheel_entry_names_unpackers_place_elsewhere_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], license_name: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    dist_info = f"pkg_a-{VERSION}.dist-info"
    _wheel_entries(
        dist,
        [
            (f"{dist_info}/METADATA", _metadata("pkg-a")),
            (license_name.format(d=dist_info), LICENSE_TEXT),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert _not_plain_message(license_name) in out


@pytest.mark.parametrize(
    "second",
    [
        "{d}/licenses/license",
        "{d}/licenses/LICENSE.",
        "{d}/licenses/LICENSE ",
        "pkg_a-0.1.0.data/purelib/{d}/licenses/LICENSE",
        "pkg_a-0.1.0.data/platlib/{d}/licenses/LICENSE",
    ],
)
def test_wheel_entries_that_write_the_same_file_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], second: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    dist_info = f"pkg_a-{VERSION}.dist-info"
    _wheel_entries(
        dist,
        [
            (f"{dist_info}/METADATA", _metadata("pkg-a")),
            (f"{dist_info}/licenses/LICENSE", LICENSE_TEXT),
            (second.format(d=dist_info), b"MIT License\n"),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "write the same file on some systems" in out


def test_wheel_data_scheme_files_do_not_clash_with_package_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    dist_info = f"pkg_a-{VERSION}.dist-info"
    _wheel_entries(
        dist,
        [
            (f"{dist_info}/METADATA", _metadata("pkg-a")),
            (f"{dist_info}/licenses/LICENSE", LICENSE_TEXT),
            ("pkg_a/run.py", b""),
            (f"pkg_a-{VERSION}.data/scripts/pkg_a/run.py", b""),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 0, out


def test_sdist_entries_that_differ_only_in_case_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    prefix = f"pkg_a-{VERSION}"
    _sdist_entries(
        dist,
        [
            (f"{prefix}/PKG-INFO", _metadata("pkg-a")),
            (f"{prefix}/LICENSE", LICENSE_TEXT),
            (f"PKG_A-{VERSION}/LICENSE", b"MIT License\n"),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "write the same file on some systems" in out


@pytest.mark.parametrize("build", [_wheel, _sdist])
@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("Classifier: License :: OSI Approved :: MIT License", "license classifier"),
        ("License: MIT", "legacy License field"),
        ("Name: pkg-a", "expected one Name"),
        ("Metadata-Version: 2.4", "expected one Metadata-Version"),
    ],
)
def test_second_license_statement_or_repeated_field_fails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    build: Builder,
    extra: str,
    message: str,
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    metadata = _metadata("pkg-a").replace(b"License-File", f"{extra}\nLicense-File".encode(), 1)
    build(dist, "pkg_a", metadata)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert message in out


@pytest.mark.parametrize(
    "version", ["\u0662.\u0664", "2." + "4" * 5000], ids=["arabic-digits", "5000-digits"]
)
def test_odd_metadata_versions_are_reported_without_a_crash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], version: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _wheel(dist, "pkg_a", _metadata("pkg-a", **{"Metadata-Version": version}))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "is not a metadata version" in out


def test_license_expression_case_follows_spdx(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    for project in MEMBERS:
        text = (root / project / "pyproject.toml").read_text(encoding="utf-8")
        (root / project / "pyproject.toml").write_text(
            text.replace(EXPRESSION, EXPRESSION.lower()), encoding="utf-8"
        )
    status, out = _run(_good_dist(tmp_path), root, capsys)
    assert status == 0, out


@pytest.mark.parametrize("cut", ["half", "flipped"])
@pytest.mark.parametrize("kind", ["wheel", "sdist"])
def test_damaged_archives_are_reported_without_a_crash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], cut: str, kind: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    name = f"pkg_a-{VERSION}-py3-none-any.whl" if kind == "wheel" else f"pkg_a-{VERSION}.tar.gz"
    if kind == "wheel":
        path = dist / name
        path.unlink()
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as wheel:
            wheel.writestr(f"pkg_a-{VERSION}.dist-info/METADATA", _metadata("pkg-a"))
            wheel.writestr(f"pkg_a-{VERSION}.dist-info/licenses/LICENSE", LICENSE_TEXT * 50)
    data = bytearray((dist / name).read_bytes())
    if cut == "half":
        data = data[: len(data) // 2]
    else:
        start = 40 if kind == "wheel" else 20
        for i in range(start, start + 8):
            data[i] ^= 0xFF
    (dist / name).write_bytes(bytes(data))
    status, out = _run(dist, root, capsys)
    assert status == 1
    # Flipped bytes in a wheel's first local header no longer match the central directory.
    damage = (
        "does not match the central directory"
        if (kind, cut) == ("wheel", "flipped")
        else "cannot read the"
    )
    assert f"FAIL {name}: " in out and damage in out
    assert "archive(s) passed" in out


def test_second_sdist_for_a_member_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    second = dist / "pkg_a-0.2.0.tar.gz"
    second.write_bytes((dist / f"pkg_a-{VERSION}.tar.gz").read_bytes())
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "pkg_a: expected one sdist, found" in out


def _link(sdist: tarfile.TarFile, name: str, kind: bytes, target: str = "") -> None:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = target
    sdist.addfile(info)


@pytest.mark.parametrize("case", ["symlink-folder-alias", "fifo"])
def test_sdist_links_and_special_entries_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    p = f"pkg_a-{VERSION}"
    with tarfile.open(dist / f"{p}.tar.gz", "w:gz") as sdist:
        _add(sdist, f"{p}/PKG-INFO", _metadata("pkg-a"))
        _add(sdist, f"{p}/LICENSE", LICENSE_TEXT)
        if case == "symlink-folder-alias":
            # Unpackers follow p/d to p, so p/d/LICENSE overwrites p/LICENSE.
            _link(sdist, f"{p}/d", tarfile.SYMTYPE, ".")
            _add(sdist, f"{p}/d/LICENSE", b"MIT License\n")
        else:
            _link(sdist, f"{p}/pipe", tarfile.FIFOTYPE)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "are links or special files" in out


@pytest.mark.parametrize(
    "entry",
    [
        "zzz-1.data/purelib/{dist_info}/licenses/LICENSE",
        "{stem}.data/data/lib/python3.13/site-packages/{dist_info}/licenses/LICENSE",
        "{stem}.data/scripts/PKG_A-0.1.0.DIST-INFO/METADATA",
    ],
)
def test_wheel_dist_info_folder_below_the_top_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], entry: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    stem = f"pkg_a-{VERSION}"
    dist_info = f"{stem}.dist-info"
    _wheel_entries(
        dist,
        [
            (f"{dist_info}/METADATA", _metadata("pkg-a")),
            (f"{dist_info}/licenses/LICENSE", LICENSE_TEXT),
            (entry.format(stem=stem, dist_info=dist_info), b"MIT License\n"),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "put a .dist-info folder below the top" in out


@pytest.mark.parametrize("renames_license", [True, False], ids=["hides-license", "becomes-license"])
def test_wheel_entry_with_a_unicode_path_field_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], renames_license: bool
) -> None:
    """Python 3.12 and later apply a zip Unicode Path field (0x7075), Python 3.11 ignores
    it, so the two see different entries under the license file's name: either a second
    license entry that only 3.11 sees, or a license entry that only 3.12 and later see."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    dist_info = f"pkg_a-{VERSION}.dist-info"
    license_name = f"{dist_info}/licenses/LICENSE"
    path = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    path.unlink()
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr(f"{dist_info}/METADATA", _metadata("pkg-a"))
        if renames_license:
            wheel.writestr(license_name, LICENSE_TEXT)
            raw, shown, data = license_name, "zzz/NOTICE", b"MIT License\n"
        else:
            raw, shown, data = "zzz/NOTICE", license_name, LICENSE_TEXT
        info = zipfile.ZipInfo(raw)
        payload = struct.pack("<BL", 1, zlib.crc32(raw.encode())) + shown.encode()
        info.extra = struct.pack("<HH", 0x7075, len(payload)) + payload
        with (
            pytest.warns(UserWarning, match="Duplicate name") if renames_license else _no_warning()
        ):
            wheel.writestr(info, data)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "carry a zip Unicode Path field" in out


def test_wheel_entry_name_that_readers_cut_at_a_nul_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    dist_info = f"pkg_a-{VERSION}.dist-info"
    path = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    _wheel_entries(
        dist,
        [
            (f"{dist_info}/METADATA", _metadata("pkg-a")),
            (f"{dist_info}/licenses/LICENSE#x", LICENSE_TEXT),
        ],
    )
    # Python's zipfile cuts a name at a NUL byte; other readers keep the whole name.
    data = path.read_bytes()
    assert data.count(b"LICENSE#x") == 2
    path.write_bytes(data.replace(b"LICENSE#x", b"LICENSE\0x"))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "are named differently by some readers" in out


@pytest.mark.parametrize(
    "name",
    ["{p}/LICENSE::$DATA", "{p}/LICENSE:x", "{p}/PKG-I~1", "{p}/LICENSE\u200c", "{p}/LIC\x01"],
    ids=["ntfs-stream", "colon", "short-name", "zero-width", "control"],
)
def test_sdist_entry_names_some_file_systems_alias_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    p = f"pkg_a-{VERSION}"
    _sdist_entries(
        dist,
        [
            (f"{p}/PKG-INFO", _metadata("pkg-a")),
            (f"{p}/LICENSE", LICENSE_TEXT),
            (name.format(p=p), b"MIT License\n"),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "not plain relative paths" in out


@pytest.mark.parametrize("build", [_wheel, _sdist])
def test_metadata_that_is_not_utf8_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Builder
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    build(dist, "pkg_a", _metadata("pkg-a") + "Summary: caf\u00e9\n".encode("latin-1"))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "is not UTF-8" in out


def _tar_member(name: str, data: bytes, kind: bytes = tarfile.REGTYPE) -> bytes:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.type = kind
    info.mode = 0o644
    return info.tobuf(tarfile.USTAR_FORMAT) + data + b"\0" * (-len(data) % tarfile.BLOCKSIZE)


def _with_checksum(header: bytearray) -> bytes:
    header[148:156] = b" " * 8
    header[148:156] = b"%06o\0 " % sum(header[: tarfile.BLOCKSIZE])
    return bytes(header)


def _retyped(
    member: bytes,
    *,
    kind: bytes | None = None,
    magic: bytes | None = None,
    checksum: bytes | None = None,
    size_end: bytes | None = None,
) -> bytes:
    """A raw tar member with its header's type or magic changed (checksum recomputed),
    or with the given checksum field in place of the right one."""
    header = bytearray(member[: tarfile.BLOCKSIZE])
    if kind is not None:
        header[156:157] = kind
    if magic is not None:
        header[257:265] = magic
    if size_end is not None:
        header[135:136] = size_end
    fixed = _with_checksum(header)
    if checksum is not None:
        fixed = fixed[:148] + checksum + fixed[156:]
    return fixed + member[tarfile.BLOCKSIZE :]


def _pax(name: str, records: dict[str, str] | list[tuple[str, str]]) -> bytes:
    body = b""
    for key, value in records.items() if isinstance(records, dict) else records:
        record = f" {key}={value}\n".encode()
        size = len(record) + len(str(len(record)))
        size = len(record) + len(str(size))
        body += str(size).encode() + record
    return _tar_member(name, body, tarfile.XHDTYPE)


def _raw_sdist(dist: Path, tail: bytes, *, with_license: bool = True) -> None:
    """Write pkg_a's source archive as raw tar blocks: PKG-INFO and (unless with_license is
    false) LICENSE, then tail."""
    p = f"pkg_a-{VERSION}"
    good = _tar_member(f"{p}/PKG-INFO", _metadata("pkg-a"))
    if with_license:
        good += _tar_member(f"{p}/LICENSE", LICENSE_TEXT)
    (dist / f"{p}.tar.gz").write_bytes(gzip.compress(good + tail))


def _gnu_header_with_prefix(name: str, prefix: str, data: bytes) -> bytes:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o644
    header = bytearray(info.tobuf(tarfile.GNU_FORMAT))
    header[345 : 345 + len(prefix)] = prefix.encode()
    return _with_checksum(header) + data + b"\0" * (-len(data) % tarfile.BLOCKSIZE)


MIT_TEXT = b"MIT License\n"
_P = f"pkg_a-{VERSION}"


@pytest.mark.parametrize(
    ("tail", "message"),
    [
        # Python's tarfile stops at the first zero block; GNU tar reads on after a lone one.
        (
            b"\0" * 512 + _tar_member(f"{_P}/LICENSE", MIT_TEXT) + b"\0" * 1024,
            "data after the end of the archive",
        ),
        # Python stops at a header with a bad checksum; GNU tar skips it and reads on.
        (
            _retyped(_tar_member(f"{_P}/junk", b""), checksum=b"0000000\0")
            + _tar_member(f"{_P}/LICENSE", MIT_TEXT)
            + b"\0" * 1024,
            "data after the end of the archive",
        ),
        # A GNU long name and a pax path for one member: Python and GNU tar pick different names.
        (
            _tar_member(
                "././@LongLink", f"{_P}/zzz-notice".encode() + b"\0", tarfile.GNUTYPE_LONGNAME
            )
            + _pax("PaxHeaders/x", {"path": f"{_P}/LICENSE"})
            + _tar_member(f"{_P}/other", MIT_TEXT)
            + b"\0" * 1024,
            "that unpackers read apart",
        ),
        # Only Python reads the name prefix of a GNU-format header (GNU tar keeps times there).
        (
            _gnu_header_with_prefix("README", _P, b"text\n") + b"\0" * 1024,
            "is not a POSIX ustar header",
        ),
        # Zero blocks beyond one record: more than Python's tarfile ever writes.
        (b"\0" * (tarfile.RECORDSIZE + 3 * tarfile.BLOCKSIZE), "data after the end of the archive"),
        # A contiguous file: a regular-file variant that unpackers need not treat alike.
        (
            _tar_member(f"{_P}/data", b"x", tarfile.CONTTYPE) + b"\0" * 1024,
            "are links or special files",
        ),
        # Only POSIX ustar headers are allowed, extension headers included.
        (
            _retyped(_pax("PaxHeaders/x", {"mtime": "1"}), magic=b"ustar  \0")
            + _tar_member(f"{_P}/data", b"x")
            + b"\0" * 1024,
            "is not a POSIX ustar header",
        ),
        # A pax global header sets the path of every later member.
        (
            _retyped(_pax("PaxHeaders/g", {"path": f"{_P}/LICENSE"}), kind=tarfile.XGLTYPE)
            + _tar_member(f"{_P}/zzz-notice", MIT_TEXT)
            + b"\0" * 1024,
            "some unpackers read",
        ),
    ],
    ids=[
        "lone-zero-block",
        "bad-checksum",
        "longname-and-pax-path",
        "gnu-prefix",
        "long-zero-tail",
        "contiguous-file",
        "pax-header-gnu-magic",
        "pax-global",
    ],
)
def test_sdist_that_gnu_tar_reads_differently_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tail: bytes, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, tail)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"FAIL pkg_a-{VERSION}.tar.gz: " in out and message in out


def _local(
    name: bytes, data: bytes, extra: bytes = b"", size: int | None = None, flags: int = 0
) -> bytes:
    size = len(data) if size is None else size
    head = struct.pack(
        "<IHHHHHIIIHH",
        0x04034B50,
        20,
        flags,
        0,
        0,
        0x21,
        zlib.crc32(data),
        size,
        size,
        len(name),
        len(extra),
    )
    return head + name + extra + data


def _central(name: bytes, data: bytes, offset: int) -> bytes:
    return (
        struct.pack(
            "<IHHHHHHIIIHHHHHII",
            0x02014B50, 20, 20, 0, 0, 0, 0x21, zlib.crc32(data), len(data), len(data),
            len(name), 0, 0, 0, 0, 0o644 << 16, offset,
        )
        + name
    )  # fmt: skip


def _raw_wheel(
    dist: Path,
    entries: list[tuple[bytes, bytes | None, bytes]],
    *,
    head: bytes = b"",
    comment: bytes = b"",
    count: int | None = None,
) -> None:
    """Write pkg_a's wheel from raw zip records. Each entry is (local header bytes, the
    name the central directory lists or None to leave it out, data)."""
    body = head
    directory = b""
    listed = 0
    for local, name, data in entries:
        offset = len(body)
        body += local
        if name is not None:
            directory += _central(name, data, offset)
            listed += 1
    listed = listed if count is None else count
    end = struct.pack(
        "<IHHHHIIH", 0x06054B50, 0, 0, listed, listed, len(directory), len(body), len(comment)
    )
    (dist / f"pkg_a-{VERSION}-py3-none-any.whl").write_bytes(body + directory + end + comment)


_DIST_INFO = f"pkg_a-{VERSION}.dist-info".encode()
_METADATA_NAME = _DIST_INFO + b"/METADATA"
_LICENSE_NAME = _DIST_INFO + b"/licenses/LICENSE"


def _unicode_path(name: bytes, shown: bytes) -> bytes:
    payload = struct.pack("<BL", 1, zlib.crc32(name)) + shown
    return struct.pack("<HH", 0x7075, len(payload)) + payload


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("unlisted-local-entry", "that only a streaming zip reader reads"),
        ("local-name-differs", "does not match the central directory"),
        ("local-size-differs", "does not match the central directory"),
        ("local-unicode-path", "is not marked as a plain file or folder"),
        ("data-descriptor", "does not match the central directory"),
        ("duplicate-local-copy", "that only a streaming zip reader reads"),
        ("entry-count-differs", "does not end with one plain end-of-central-directory record"),
        ("dangling-comment-length", "does not end with one plain end-of-central-directory record"),
        ("spanned-disk-numbers", "does not end with one plain end-of-central-directory record"),
        ("archive-comment", "does not end with one plain end-of-central-directory record"),
        ("prepended-bytes", "bytes at 0 that only a streaming zip reader reads"),
        ("encrypted-entry", "is encrypted"),
    ],
)
def test_wheel_that_a_streaming_zip_reader_reads_differently_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    metadata = _metadata("pkg-a")
    entries: list[tuple[bytes, bytes | None, bytes]] = [
        (_local(_METADATA_NAME, metadata), _METADATA_NAME, metadata),
        (_local(_LICENSE_NAME, LICENSE_TEXT), _LICENSE_NAME, LICENSE_TEXT),
    ]
    head = comment = b""
    count = None
    if case == "unlisted-local-entry":
        entries.append((_local(_LICENSE_NAME, MIT_TEXT), None, MIT_TEXT))
    elif case == "local-name-differs":
        entries.append((_local(_LICENSE_NAME, MIT_TEXT), b"zzz/NOTICE", MIT_TEXT))
    elif case == "local-size-differs":
        entries[1] = (_local(_LICENSE_NAME, LICENSE_TEXT, size=7), _LICENSE_NAME, LICENSE_TEXT)
    elif case == "local-unicode-path":
        extra = _unicode_path(b"zzz/NOTICE", _LICENSE_NAME)
        entries.append((_local(b"zzz/NOTICE", MIT_TEXT, extra), b"zzz/NOTICE", MIT_TEXT))
    elif case == "data-descriptor":
        # A streaming reader takes the sizes from a descriptor after the data instead.
        entries[1] = (_local(_LICENSE_NAME, LICENSE_TEXT, flags=0x08), _LICENSE_NAME, LICENSE_TEXT)
    elif case == "duplicate-local-copy":
        # A byte-identical local copy of the license entry that no central entry points to.
        entries.insert(1, (_local(_LICENSE_NAME, LICENSE_TEXT), None, LICENSE_TEXT))
    elif case == "entry-count-differs":
        # A reader that trusts the end record's count lists METADATA only, not the license.
        count = 1
    elif case == "archive-comment":
        comment = b"PK\x05\x06" + b"\0" * 18
    elif case == "prepended-bytes":
        head = b"#!/bin/sh\n"
    _raw_wheel(dist, entries, head=head, comment=comment, count=count)
    wheel = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    if case == "dangling-comment-length":
        # Python's zipfile opens an end record that announces a comment the file lacks.
        wheel.write_bytes(wheel.read_bytes()[:-2] + struct.pack("<H", 5))
    elif case == "encrypted-entry":
        # Python's zipfile refuses to read an entry flagged as encrypted (a RuntimeError).
        flagged = bytearray(wheel.read_bytes())
        local_at = len(entries[0][0])
        central_at = flagged.index(b"PK\x01\x02", flagged.index(b"PK\x01\x02") + 4)
        flagged[local_at + 6] |= 0x01
        flagged[central_at + 8] |= 0x01
        wheel.write_bytes(bytes(flagged))
    elif case == "spanned-disk-numbers":
        # Python's zipfile ignores the disk numbers; a reader of split archives does not.
        data = wheel.read_bytes()
        wheel.write_bytes(data[:-18] + struct.pack("<HH", 1, 1) + data[-14:])
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"FAIL pkg_a-{VERSION}-py3-none-any.whl: " in out and message in out


def test_raw_archive_builders_make_archives_that_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The raw tar and zip builders above write archives the check accepts, so each failure
    above comes from the crafted part alone."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, b"\0" * 1024)
    metadata = _metadata("pkg-a")
    _raw_wheel(
        dist,
        [
            (_local(_METADATA_NAME, metadata), _METADATA_NAME, metadata),
            (_local(_LICENSE_NAME, LICENSE_TEXT), _LICENSE_NAME, LICENSE_TEXT),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 0, out


def _ustar_header(name: str, size_field: bytes, kind: bytes = tarfile.REGTYPE) -> bytes:
    """A POSIX ustar header with the given raw 12-byte size field."""
    header = bytearray(tarfile.BLOCKSIZE)
    header[0 : len(name)] = name.encode()
    header[100:108] = b"0000644\0"
    header[108:116] = header[116:124] = b"0000000\0"
    header[124:136] = size_field
    header[136:148] = b"00000000000\0"
    header[156:157] = kind
    header[257:265] = b"ustar\x0000"
    return _with_checksum(header)


def _octal_size(size: int) -> bytes:
    return b"%011o\0" % size


def _hiding(header: bytes, hidden: bytes) -> bytes:
    """A member header (whose size field some readers read as len(hidden) and Python's
    tarfile as 0, or which Python skips no data for), the hidden region, then a member
    holding the MIT text under the license file's name. Python reads the hidden region as
    headers: the AGPL license member, then a header whose data is the MIT member."""
    mit_member = _tar_member(f"{_P}/LICENSE", MIT_TEXT)
    return header + hidden + mit_member + b"\0" * 1024


_HIDDEN = _tar_member(f"{_P}/LICENSE", LICENSE_TEXT) + _ustar_header(
    f"{_P}/www", _octal_size(len(_tar_member(f"{_P}/LICENSE", MIT_TEXT)))
)


def _base_64_case() -> bytes:
    """A size field "+00": Python reads octal 0, GNU tar base-64 "00" = 3380 bytes."""
    region = -(-3380 // tarfile.BLOCKSIZE) * tarfile.BLOCKSIZE
    license_member = _tar_member(f"{_P}/LICENSE", LICENSE_TEXT)
    filler_size = region - len(license_member) - 2 * tarfile.BLOCKSIZE
    filler = _ustar_header(f"{_P}/pad", _octal_size(filler_size)) + b"\0" * filler_size
    hidden = license_member + filler + _HIDDEN[len(license_member) :]
    assert len(hidden) == region
    return _hiding(_ustar_header(f"{_P}/zzz", b"+00" + b"\0" * 9), hidden)


@pytest.mark.parametrize(
    ("tail", "message"),
    [
        # uv's tar reader skips a folder's size; Python's tarfile and GNU tar read no data.
        (
            _hiding(_ustar_header(f"{_P}/d/", _octal_size(len(_HIDDEN)), tarfile.DIRTYPE), _HIDDEN),
            "does not give its size as Python's tarfile writes it",
        ),
        (
            _hiding(
                _ustar_header(f"{_P}/d/", _octal_size(len(_HIDDEN)), tarfile.AREGTYPE), _HIDDEN
            ),
            "does not give its size as Python's tarfile writes it",
        ),
        # Python reads "\0" + digits as size 0; GNU tar skips the NUL and reads the digits.
        (
            _hiding(_ustar_header(f"{_P}/zzz", b"\0" + b"%010o" % len(_HIDDEN) + b"\0"), _HIDDEN),
            "does not give its size as Python's tarfile writes it",
        ),
        (_base_64_case(), "does not give its size as Python's tarfile writes it"),
    ],
    ids=["folder-with-size", "old-style-folder-with-size", "size-after-a-nul", "size-in-base-64"],
)
def test_sdist_member_size_that_readers_take_differently_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tail: bytes, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, tail, with_license=False)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"FAIL pkg_a-{VERSION}.tar.gz: " in out and message in out


@pytest.mark.parametrize(
    ("tail", "message"),
    [
        # A regular file whose name ends in "/": unpackers that go by the name make a folder.
        (_tar_member(f"{_P}/x/", b"data\n") + b"\0" * 1024, "are files whose names end in /"),
        # A pax record Python's tarfile never writes, here one that renames the member.
        (
            _pax("PaxHeaders/x", {"GNU.sparse.name": f"{_P}/notice"})
            + _tar_member(f"{_P}/LICENSE", MIT_TEXT)
            + b"\0" * 1024,
            "has pax records",
        ),
        # The same record twice: readers may take the first or the last.
        (
            _pax("PaxHeaders/x", [("path", f"{_P}/LICENSE"), ("path", f"{_P}/notice")])
            + _tar_member(f"{_P}/zzz", MIT_TEXT)
            + b"\0" * 1024,
            "has pax records",
        ),
        # A size field ended by a space: Python and GNU tar accept it, but Python never writes it.
        (
            _retyped(_pax("PaxHeaders/x", {"path": f"{_P}/zzz"}), size_end=b" ")
            + _tar_member(f"{_P}/zzz", b"data\n")
            + b"\0" * 1024,
            "is not a POSIX ustar header",
        ),
        # Python writes a link target only for links, which are refused.
        (
            _pax("PaxHeaders/x", {"linkpath": f"{_P}/zzz"})
            + _tar_member(f"{_P}/yyy", b"data\n")
            + b"\0" * 1024,
            "has pax records",
        ),
        # Python reads a record length with a leading zero; Python never writes one.
        (
            _tar_member("PaxHeaders/x", b"012 mtime=1\n", tarfile.XHDTYPE)
            + _tar_member(f"{_P}/zzz", b"data\n")
            + b"\0" * 1024,
            "has pax records",
        ),
    ],
    ids=[
        "file-named-like-a-folder",
        "pax-key-python-does-not-write",
        "pax-record-twice",
        "pax-size-field-ended-by-a-space",
        "pax-link-target-on-a-file",
        "pax-length-with-a-leading-zero",
    ],
)
def test_sdist_member_kinds_python_does_not_write_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tail: bytes, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, tail)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"FAIL pkg_a-{VERSION}.tar.gz: " in out and message in out


@pytest.mark.parametrize("build", ["raw", "tarfile"])
def test_sdist_pax_paths_as_python_writes_them_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: str
) -> None:
    """Python's tarfile writes a pax path record for a long name, ending in "/" for a
    folder; such archives pass."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    if build == "raw":
        _raw_sdist(
            dist,
            _pax("PaxHeaders/x", {"path": f"{_P}/zzz"})
            + _tar_member(f"{_P}/zzz", b"data\n")
            + b"\0" * 1024,
        )
    else:
        folder = tarfile.TarInfo(f"{_P}/" + "d" * 110)
        folder.type = tarfile.DIRTYPE
        with tarfile.open(dist / f"{_P}.tar.gz", "w:gz", format=tarfile.PAX_FORMAT) as sdist:
            _add(sdist, f"{_P}/PKG-INFO", _metadata("pkg-a"))
            sdist.addfile(folder)
            _add(sdist, f"{folder.name}/{'f' * 110}.txt", b"data\n")
            _add(sdist, f"{_P}/LICENSE", LICENSE_TEXT)
        with tarfile.open(dist / f"{_P}.tar.gz") as sdist:
            assert all(info.pax_headers.get("path") for info in sdist.getmembers()[1:3])
    status, out = _run(dist, root, capsys)
    assert status == 0, out


def test_sdist_split_into_two_gzip_members_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Python's gzip reads every member of a gzip stream; uv's reader stops after the first,
    so it would unpack this archive without its license file."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    first = _tar_member(f"{_P}/PKG-INFO", _metadata("pkg-a"))
    second = _tar_member(f"{_P}/LICENSE", LICENSE_TEXT) + b"\0" * 1024
    (dist / f"{_P}.tar.gz").write_bytes(gzip.compress(first) + gzip.compress(second))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "the gzip stream is not exactly one gzip member" in out


def _forged_crc(data: bytes, target: int) -> bytes:
    """Four bytes x with zlib.crc32(data + x) == target (CRC-32 is affine in x over GF(2))."""
    base = zlib.crc32(data + b"\0\0\0\0")
    columns = [zlib.crc32(data + (1 << i).to_bytes(4, "little")) ^ base for i in range(32)]
    basis: dict[int, tuple[int, int]] = {}
    for i, column in enumerate(columns):
        value, mask = column, 1 << i
        for bit in range(31, -1, -1):
            if (value >> bit) & 1:
                if bit not in basis:
                    basis[bit] = (value, mask)
                    break
                value ^= basis[bit][0]
                mask ^= basis[bit][1]
    want, solution = target ^ base, 0
    for bit in range(31, -1, -1):
        if (want >> bit) & 1:
            want ^= basis[bit][0]
            solution ^= basis[bit][1]
    suffix = solution.to_bytes(4, "little")
    assert zlib.crc32(data + suffix) == target
    return suffix


def _zip_records(
    records: list[tuple[bytes, bytes, int, int, int]],
) -> tuple[bytes, bytes, list[int]]:
    """Local entries and a central directory for (name, stored bytes, method, CRC, file
    size) records, whose headers agree with each other."""
    body = directory = b""
    offsets: list[int] = []
    for name, stored, method, crc, size in records:
        offsets.append(len(body))
        body += struct.pack(
            "<IHHHHHIIIHH", 0x04034B50, 20, 0, method, 0, 0x21, crc, len(stored), size, len(name), 0
        ) + name + stored  # fmt: skip
    for (name, stored, method, crc, size), offset in zip(records, offsets, strict=True):
        directory += struct.pack(
            "<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, method, 0, 0x21, crc, len(stored), size,
            len(name), 0, 0, 0, 0, 0o644 << 16, offset,
        ) + name  # fmt: skip
    return body, directory, offsets


def _end_record(count: int, size: int, start: int) -> bytes:
    return struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, count, count, size, start, 0)


def _record(name: bytes, data: bytes) -> tuple[bytes, bytes, int, int, int]:
    return (name, data, 0, zlib.crc32(data), len(data))


@pytest.mark.parametrize(
    "case", ["stored", "deflated", "metadata", "bytes-after-the-stream", "bzip2"]
)
def test_wheel_entry_data_past_its_listed_size_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """Python's zipfile stops at the listed file size and checks the CRC of what it read;
    unzip writes all the data. Four forged bytes make the CRC of all the data match."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    metadata = _metadata("pkg-a")
    records = [_record(_METADATA_NAME, metadata), _record(_LICENSE_NAME, LICENSE_TEXT)]
    if case == "bytes-after-the-stream":
        # Python's zipfile ignores bytes after the end of a deflate stream.
        deflater = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
        stored = deflater.compress(LICENSE_TEXT) + deflater.flush() + MIT_TEXT
        records[1] = (_LICENSE_NAME, stored, 8, zlib.crc32(LICENSE_TEXT), len(LICENSE_TEXT))
    elif case == "bzip2":
        # Only stored and deflated entries, as hatchling writes them, are allowed.
        packed = bz2.compress(LICENSE_TEXT)
        records[1] = (_LICENSE_NAME, packed, 12, zlib.crc32(LICENSE_TEXT), len(LICENSE_TEXT))
    elif case == "metadata":
        head = metadata.rstrip(b"\n").split(b"\n\n")[0] + b"\n"
        longer = head + b"Classifier: License :: OSI Approved :: MIT License\n\n"
        stored = longer + _forged_crc(longer, zlib.crc32(head))
        records[0] = (_METADATA_NAME, stored, 0, zlib.crc32(head), len(head))
    else:
        longer = LICENSE_TEXT + b"\nAlso available under the MIT License:\n" + MIT_TEXT
        forged = longer + _forged_crc(longer, zlib.crc32(LICENSE_TEXT))
        if case == "deflated":
            deflater = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
            stored, method = deflater.compress(forged) + deflater.flush(), zipfile.ZIP_DEFLATED
        else:
            stored, method = forged, zipfile.ZIP_STORED
        records[1] = (_LICENSE_NAME, stored, method, zlib.crc32(LICENSE_TEXT), len(LICENSE_TEXT))
    body, directory, _ = _zip_records(records)
    wheel = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    wheel.write_bytes(body + directory + _end_record(len(records), len(directory), len(body)))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "does not hold exactly its listed size and checksum" in out


def test_wheel_with_a_zip64_end_record_and_a_second_central_directory_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Python's zipfile reads central directory B through the zip64 end record; unzip and
    Go read central directory A through the plain end record, and A names the MIT entry
    as the license file."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    metadata = _metadata("pkg-a")
    records = [
        _record(_METADATA_NAME, metadata),
        _record(_LICENSE_NAME, LICENSE_TEXT),
        _record(b"pkg_a/notice.txt", MIT_TEXT),
    ]
    body, directory_b, offsets = _zip_records(records)
    renamed = [_METADATA_NAME, b"pkg_a/old.txt", _LICENSE_NAME]
    directory_a = b"".join(
        struct.pack(
            "<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, 0, 0, 0x21, crc, len(stored), size,
            len(name), 0, 0, 0, 0, 0o644 << 16, offset,
        ) + name
        for name, (_, stored, _, crc, size), offset in zip(renamed, records, offsets, strict=True)
    )  # fmt: skip
    start_b = len(body) + len(directory_a) + 4
    count = len(records)
    zip64_end = struct.pack(
        "<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, count, count, len(directory_b), start_b
    )
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, start_b + len(directory_b), 1)
    a_size = start_b + len(directory_b) + len(zip64_end) + len(locator) - len(body)
    data = body + directory_a + b"JUNK" + directory_b + zip64_end + locator
    (dist / f"pkg_a-{VERSION}-py3-none-any.whl").write_bytes(
        data + _end_record(count, a_size, len(body))
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "does not end with one plain end-of-central-directory record" in out


_LICENSE_MEMBER = _tar_member(f"{_P}/LICENSE", LICENSE_TEXT)


@pytest.mark.parametrize(
    ("tail", "message"),
    [
        # Python strips "/" from the end of a pax path and reads a file named LICENSE;
        # GNU tar makes an empty folder of that name instead.
        (
            _pax("PaxHeaders/x", {"path": f"{_P}/LICENSE/"}) + _LICENSE_MEMBER + b"\0" * 1024,
            "the pax path of",
        ),
        (
            _pax("PaxHeaders/x", {"path": f"{_P}/LICENSE/"})
            + _tar_member(f"{_P}/zzz", LICENSE_TEXT)
            + b"\0" * 1024,
            "the pax path of",
        ),
        # Python skips no data for a folder; GNU tar and uv skip a pax size's bytes, here
        # the license member.
        (
            _pax("PaxHeaders/x", {"size": str(len(_LICENSE_MEMBER))})
            + _ustar_header(f"{_P}/d/", _octal_size(0), tarfile.DIRTYPE)
            + _LICENSE_MEMBER
            + b"\0" * 1024,
            "has pax records",
        ),
        # Python reads "<n>\0" as no number (size 0); GNU tar reads the digits before the NUL.
        (
            _pax("PaxHeaders/x", {"size": f"{len(_LICENSE_MEMBER)}\0"})
            + _ustar_header(f"{_P}/aaa", _octal_size(0))
            + _LICENSE_MEMBER
            + b"\0" * 1024,
            "has pax records",
        ),
    ],
    ids=[
        "pax-path-ending-in-a-slash",
        "pax-path-ending-in-a-slash-renames",
        "pax-size-on-a-folder",
        "pax-size-with-a-nul",
    ],
)
def test_sdist_pax_record_values_that_readers_take_differently_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tail: bytes, message: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, tail, with_license=False)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"FAIL pkg_a-{VERSION}.tar.gz: " in out and message in out


_MIT_METADATA = _metadata("pkg-a").replace(
    b"License-File: LICENSE\n\n",
    b"License-File: LICENSE\nLicense: MIT\nClassifier: License :: OSI Approved :: MIT License\n\n",
    1,
)


@pytest.mark.parametrize(
    ("name", "data"),
    [
        (_LICENSE_NAME.decode() + ";1", MIT_TEXT),
        (_LICENSE_NAME.decode() + ";", MIT_TEXT),
        (_METADATA_NAME.decode() + ";1", _MIT_METADATA),
    ],
    ids=["license-version-1", "license-empty-version", "metadata-version-1"],
)
def test_wheel_entry_name_with_a_version_suffix_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, data: bytes
) -> None:
    """Info-ZIP unzip drops a VMS version suffix (";" and any digits after it) from entry
    names, so this entry overwrites the file named before the ";"."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _wheel_entries(
        dist,
        [
            (_METADATA_NAME.decode(), _metadata("pkg-a")),
            (_LICENSE_NAME.decode(), LICENSE_TEXT),
            (name, data),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "not plain relative paths" in out


def _unix_extra_field(mode: int) -> bytes:
    """An Info-ZIP Unix extra field (0x756e) that gives the entry this file mode."""
    body = struct.pack("<HIHH", mode, 0, 0, 0)
    payload = struct.pack("<L", zlib.crc32(body)) + body
    return struct.pack("<HH", 0x756E, len(payload)) + payload


@pytest.mark.parametrize(
    "case",
    [
        "link-mode",
        "link-mode-in-an-extra-field",
        "volume-label",
        "folder-mode",
        "folder-attribute",
        "timestamp",
        "extra-field-in-the-central-directory-only",
    ],
)
def test_wheel_license_entry_not_marked_as_a_plain_file_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """unzip makes a link from a Unix link mode, also from one in an extra field, and skips
    an entry marked as an MS-DOS volume label, so it writes no license text. Only the
    attributes Python's zipfile writes, and no extra fields, are allowed."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    info = zipfile.ZipInfo(_LICENSE_NAME.decode())
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    if case == "link-mode":
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
    elif case == "link-mode-in-an-extra-field":
        info.external_attr = 0
        info.extra = _unix_extra_field(stat.S_IFLNK | 0o777)
    elif case == "volume-label":
        info.create_system = 0
        info.external_attr = 0x08
    elif case == "folder-mode":
        info.external_attr = ((stat.S_IFDIR | 0o755) << 16) | 0x10
    elif case == "folder-attribute":
        info.create_system = 0
        info.external_attr = 0x10
    elif case == "timestamp":
        info.extra = struct.pack("<HHBL", 0x5455, 5, 1, 0)
    wheel = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    wheel.unlink()
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(_METADATA_NAME.decode(), _metadata("pkg-a"))
        archive.writestr(info, LICENSE_TEXT)
    if case == "extra-field-in-the-central-directory-only":
        # The local headers stay as Python wrote them; only the central entry of the
        # license file gains a Unix extra field that makes it a link.
        extra = _unix_extra_field(stat.S_IFLNK | 0o777)
        data = wheel.read_bytes()
        at = data.rindex(b"PK\x01\x02")
        name_size = struct.unpack_from("<H", data, at + 28)[0]
        entry = bytearray(data[at : at + 46 + name_size])
        struct.pack_into("<H", entry, 30, len(extra))
        end = bytearray(data[-22:])
        struct.pack_into("<I", end, 12, struct.unpack_from("<I", end, 12)[0] + len(extra))
        wheel.write_bytes(data[:at] + bytes(entry) + extra + data[at + len(entry) : -22] + end)
        with zipfile.ZipFile(wheel) as archive:
            assert archive.getinfo(_LICENSE_NAME.decode()).extra == extra
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "is not marked as a plain file or folder" in out


def test_wheel_entry_attributes_python_writes_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Folder entries and the file modes Python's zipfile writes (as hatchling uses it)
    pass."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    wheel = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    wheel.unlink()
    info = zipfile.ZipInfo(_LICENSE_NAME.decode())
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("pkg_a/", b"")
        archive.writestr(_METADATA_NAME.decode(), _metadata("pkg-a"))
        archive.writestr(info, LICENSE_TEXT)
    with zipfile.ZipFile(wheel) as archive:
        assert archive.getinfo("pkg_a/").external_attr & 0x10
    status, out = _run(dist, root, capsys)
    assert status == 0, out


@pytest.mark.parametrize("build", [_wheel, _sdist])
@pytest.mark.parametrize(
    "lines",
    [b"Summary: x\r\r\n", b"this line is no header\n", b"\n"],
    ids=["bare-cr", "line-that-is-no-header", "continued-first-line"],
)
def test_metadata_header_block_that_readers_split_differently_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Builder, lines: bytes
) -> None:
    """Python's email parser also ends a line at a bare CR and ends the header block at
    the first line that is no header; uv reads on and takes the license lines after it."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    head, body = _MIT_METADATA.split(b"License: MIT\n", 1)
    metadata = head + lines + b"License: MIT\n" + body
    if lines == b"\n":
        metadata = b" continued\n" + _metadata("pkg-a")
    build(dist, "pkg_a", metadata)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has header lines that not every reader takes the same way" in out


@pytest.mark.parametrize("build", [_wheel, _sdist])
@pytest.mark.parametrize(
    "line",
    [
        b"Classifier: License\n :: OSI Approved :: MIT License\n",
        b"Classifier: License\n\t:: OSI Approved :: MIT License\n",
        b"Classifier: =?utf-8?q?License_=3A=3A_OSI_Approved_=3A=3A_MIT_License?=\n",
        b"Classifier: =?us-ascii?q?License?= :: OSI Approved :: MIT License\n",
    ],
    ids=["folded", "folded-with-a-tab", "encoded-word", "encoded-word-in-text"],
)
def test_metadata_value_that_uv_unfolds_or_decodes_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Builder, line: bytes
) -> None:
    """Python's email parser keeps a folded value and an RFC 2047 encoded word as written;
    uv's metadata reader joins the lines and decodes the word, so it reads an MIT license
    classifier that the check would not see."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    metadata = _metadata("pkg-a").replace(
        b"License-File: LICENSE\n", b"License-File: LICENSE\n" + line, 1
    )
    build(dist, "pkg_a", metadata)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has header lines that not every reader takes the same way" in out


def _pax_hiding(path: str) -> bytes:
    """A pax header whose size covers one mtime record, with a path record after it in the
    padding of its last block: Python's tarfile parses records up to a NUL in the whole
    block, GNU tar and uv only the size the header gives."""
    member = _pax("PaxHeaders/x", {"mtime": "1"})
    header, data = member[: tarfile.BLOCKSIZE], member[tarfile.BLOCKSIZE :]
    listed = data.rstrip(b"\0")
    hidden = _pax("PaxHeaders/y", {"path": path})[tarfile.BLOCKSIZE :].rstrip(b"\0")
    body = listed + hidden
    return header + body + b"\0" * (-len(body) % tarfile.BLOCKSIZE)


@pytest.mark.parametrize("swap", [False, True], ids=["renames-license", "swaps-license"])
def test_sdist_pax_record_in_the_padding_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], swap: bool
) -> None:
    """Python reads the hidden path records, so it names the AGPL member LICENSE (and the
    MIT member yyy); GNU tar and uv unpack no LICENSE, or the MIT text as LICENSE."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    tail = _pax_hiding(f"{_P}/LICENSE") + _tar_member(f"{_P}/zzz", LICENSE_TEXT)
    if swap:
        tail += _pax_hiding(f"{_P}/yyy") + _tar_member(f"{_P}/LICENSE", MIT_TEXT)
    _raw_sdist(dist, tail + b"\0" * 1024, with_license=False)
    with tarfile.open(dist / f"{_P}.tar.gz") as sdist:
        python_reads = {info.name: info.size for info in sdist.getmembers()}
    assert python_reads[f"{_P}/LICENSE"] == len(LICENSE_TEXT)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has pax records" in out


def _checksum_spelled(member: bytes, form: str) -> bytes:
    """A raw tar member whose header checksum is right but written in a form Python's
    tarfile reads and GNU tar does not: with a sign, with an underscore, or base-256."""
    header = bytearray(member[: tarfile.BLOCKSIZE])
    total = 256 + sum(header[:148]) + sum(header[156:])
    if form == "sign":
        header[148:156] = b"+%06o\0" % total
    elif form == "underscore":
        digits = b"%07o" % total
        header[148:156] = digits[:3] + b"_" + digits[3:]
    else:
        header[148:156] = b"\x80" + total.to_bytes(7, "big")
    return bytes(header) + member[tarfile.BLOCKSIZE :]


@pytest.mark.parametrize("form", ["sign", "underscore", "base-256"])
@pytest.mark.parametrize("where", ["own-header", "pax-header"])
def test_sdist_header_checksum_only_python_reads_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: str, where: str
) -> None:
    """GNU tar skips a header whose checksum it cannot read and reads on in the data after
    it, where an MIT member hides; Python's tarfile reads the checksum and the data as
    the data of zzz (or applies the pax header that renames the MIT member)."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    mit_member = _tar_member(f"{_P}/LICENSE", MIT_TEXT)
    if where == "own-header":
        tail = _checksum_spelled(_tar_member(f"{_P}/zzz", mit_member), form)
    else:
        pax = _checksum_spelled(_pax("PaxHeaders/x", {"path": f"{_P}/zzz"}), form)
        tail = pax + mit_member
    _raw_sdist(dist, tail + b"\0" * 1024)
    with tarfile.open(dist / f"{_P}.tar.gz") as sdist:
        python_reads = {info.name: info.size for info in sdist.getmembers()}
    assert python_reads[f"{_P}/LICENSE"] == len(LICENSE_TEXT)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "is not a POSIX ustar header" in out


def test_pax_records_are_parsed_in_linear_time() -> None:
    """Parsing must not copy the rest of the pax data once per record: 640,000 records
    (3.2 MB, about 84 KB as a .tar.gz) once took over a minute."""
    data = b"5 x=\n" * 640_000
    start = time.perf_counter()
    records = dist_license._pax_records(data)
    elapsed = time.perf_counter() - start
    assert records is not None and len(records) == 640_000
    assert elapsed < 15, f"{elapsed:.1f} s"


def test_sdist_with_many_pax_records_gives_a_short_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    many = _tar_member("PaxHeaders/x", b"5 x=\n" * 40_000, tarfile.XHDTYPE)
    _raw_sdist(dist, many + _tar_member(f"{_P}/zzz", b"data\n") + b"\0" * 1024)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has pax records" in out and len(out) < 2000


@pytest.mark.parametrize(
    ("kind", "blocking"),
    [
        ("wheel", f"{_DIST_INFO.decode()}/licenses"),
        ("wheel", f"{_DIST_INFO.decode()}/Licenses."),
        ("sdist", _P),
        ("sdist", f"{_P}/LICENSE/x"),
        ("wheel", f"pkg_a-{VERSION}.data/purelib/pkg_a"),
    ],
    ids=[
        "wheel-licenses-file",
        "wheel-licenses-file-other-case",
        "sdist-prefix-file",
        "sdist-below-the-license",
        "wheel-data-file-onto-a-package-folder",
    ],
)
def test_file_where_another_entry_needs_a_folder_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, blocking: str
) -> None:
    """unzip and GNU tar cannot make a folder where a file of that name already stands, so
    they leave out the entries below it (here the license file); pip and uv refuse the
    wheel."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    if kind == "wheel":
        _wheel_entries(
            dist,
            [
                (blocking, b"x\n"),
                ("pkg_a/__init__.py", b""),
                (_METADATA_NAME.decode(), _metadata("pkg-a")),
                (_LICENSE_NAME.decode(), LICENSE_TEXT),
            ],
        )
    else:
        entries = [(f"{_P}/PKG-INFO", _metadata("pkg-a")), (f"{_P}/LICENSE", LICENSE_TEXT)]
        _sdist_entries(dist, [(blocking, b"x\n"), *entries])
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "stand where other entries need a folder" in out


def test_folder_entries_with_files_below_them_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _wheel_entries(
        dist,
        [
            ("pkg_a/", b""),
            ("pkg_a/__init__.py", b""),
            (_METADATA_NAME.decode(), _metadata("pkg-a")),
            (_LICENSE_NAME.decode(), LICENSE_TEXT),
        ],
    )
    folder = tarfile.TarInfo(f"{_P}/src")
    folder.type = tarfile.DIRTYPE
    with tarfile.open(dist / f"{_P}.tar.gz", "w:gz") as sdist:
        sdist.addfile(folder)
        _add(sdist, f"{_P}/src/x.py", b"")
        _add(sdist, f"{_P}/PKG-INFO", _metadata("pkg-a"))
        _add(sdist, f"{_P}/LICENSE", LICENSE_TEXT)
    status, out = _run(dist, root, capsys)
    assert status == 0, out


@pytest.mark.parametrize(
    "field",
    ["version-needed-4.7", "version-needed-host-byte", "disk-start", "local-version-needed-4.7"],
)
def test_wheel_entry_version_and_disk_fields_python_does_not_write_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], field: str
) -> None:
    """unzip skips an entry that needs a later version than it handles (exit 81) while
    Python's zipfile and installers read it; Python writes version 2.0 and disk 0."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    info = zipfile.ZipInfo(_LICENSE_NAME.decode())
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    if field == "version-needed-4.7":
        info.extract_version = 47
    elif field == "version-needed-host-byte":
        info.reserved = 2
    wheel = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    wheel.unlink()
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(_METADATA_NAME.decode(), _metadata("pkg-a"))
        archive.writestr(info, LICENSE_TEXT)
    if field == "disk-start":
        # Python's zipfile always writes disk 0; set the license entry's to 1.
        data = bytearray(wheel.read_bytes())
        struct.pack_into("<H", data, data.rindex(b"PK\x01\x02") + 34, 1)
        wheel.write_bytes(bytes(data))
        with zipfile.ZipFile(wheel) as archive:
            assert archive.getinfo(_LICENSE_NAME.decode()).volume == 1
    elif field == "local-version-needed-4.7":
        # Only the local header, which streaming readers go by, asks for version 4.7.
        data = bytearray(wheel.read_bytes())
        with zipfile.ZipFile(wheel) as archive:
            offset = archive.getinfo(_LICENSE_NAME.decode()).header_offset
        struct.pack_into("<H", data, offset + 4, 47)
        wheel.write_bytes(bytes(data))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "version and disk fields" in out


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("wheel", f"{_DIST_INFO.decode()}/licenses/.../LICENSE"),
        ("wheel", f"{_DIST_INFO.decode()}/licenses/ /LICENSE"),
        ("wheel", f"{_DIST_INFO.decode()}/licenses/. ./LICENSE"),
        ("sdist", f"{_P}/.../LICENSE"),
    ],
    ids=["wheel-dots-part", "wheel-space-part", "wheel-dots-and-spaces-part", "sdist-dots-part"],
)
def test_entry_with_a_part_of_only_dots_or_spaces_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, name: str
) -> None:
    """Windows drops trailing dots and spaces from each part of a path, so such a part
    vanishes: Python's zipfile on Windows writes ``licenses/.../LICENSE`` (here the MIT
    text) over ``licenses/LICENSE``."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    if kind == "wheel":
        _wheel_entries(
            dist,
            [
                ("pkg_a/__init__.py", b""),
                (_METADATA_NAME.decode(), _metadata("pkg-a")),
                (_LICENSE_NAME.decode(), LICENSE_TEXT),
                (name, MIT_TEXT),
            ],
        )
    else:
        entries = [(f"{_P}/PKG-INFO", _metadata("pkg-a")), (f"{_P}/LICENSE", LICENSE_TEXT)]
        _sdist_entries(dist, [*entries, (name, MIT_TEXT)])
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "are not plain relative paths" in out


def test_parts_that_only_start_with_dots_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _wheel_entries(
        dist,
        [
            ("pkg_a/__init__.py", b""),
            ("pkg_a/.x", b""),
            ("pkg_a/..data/a.b", b""),
            (_METADATA_NAME.decode(), _metadata("pkg-a")),
            (_LICENSE_NAME.decode(), LICENSE_TEXT),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 0, out


@pytest.mark.parametrize("build", [_wheel, _sdist])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("License-File", "LICENSE "),
        ("License-File", "LICENSE\t"),
        ("License-File", "LICENSE\xa0"),
        ("License-File", "LICENSE\x85"),
        ("License-File", "LICENSE "),
        ("License-Expression", f"{EXPRESSION}\xa0"),
        ("Name", "pkg-a\xa0"),
        ("Metadata-Version", "2.4 "),
    ],
    ids=[
        "license-file-space",
        "license-file-tab",
        "license-file-no-break-space",
        "license-file-next-line",
        "license-file-line-separator",
        "expression-no-break-space",
        "name-no-break-space",
        "metadata-version-space",
    ],
)
def test_metadata_value_with_white_space_at_an_end_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Builder, field: str, value: str
) -> None:
    """Python's email parser drops only the spaces and tabs after the colon; pip, uv,
    packaging and importlib.metadata keep the rest, so an installed wheel names
    ``licenses/LICENSE `` (or with a no-break space), a file it does not hold."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    build(dist, "pkg_a", _metadata("pkg-a", **{field: value}))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "begin or end with white space" in out


@pytest.mark.parametrize("build", [_wheel, _sdist])
def test_license_classifier_after_a_no_break_space_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Builder
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    classifier = "\xa0License :: OSI Approved :: MIT License"
    build(dist, "pkg_a", _metadata("pkg-a", Classifier=classifier))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "begin or end with white space" in out


@pytest.mark.parametrize(
    "case",
    [
        "pax-key",
        "file-where-a-folder-is-needed",
        "same-file",
        "license-file-value",
        "not-a-plain-path",
        "dist-info-below-the-top",
        "sdist-link",
        "tar-member-name",
        "zip-entry-name",
        "expression-value",
        "classifier-value",
        "name-value",
        "legacy-license-value",
        "second-dist-info-folder",
        "unicode-path-field",
        "nul-in-zip-name",
        "two-name-values",
    ],
)
def test_long_names_and_values_give_a_short_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    long = "x" * 30_000
    part = "x" * 200
    wanted = [(_METADATA_NAME.decode(), _metadata("pkg-a")), (_LICENSE_NAME.decode(), LICENSE_TEXT)]
    if case == "pax-key":
        tail = _pax("PaxHeaders/x", {long: "1"}) + _tar_member(f"{_P}/zzz", b"data\n")
        _raw_sdist(dist, tail + b"\0" * 1024)
        expected = "has pax records"
    elif case == "file-where-a-folder-is-needed":
        _wheel_entries(dist, [(f"pkg_a/{part}", b""), (f"pkg_a/{part}/y", b""), *wanted])
        expected = "stand where other entries need a folder"
    elif case == "same-file":
        _wheel_entries(dist, [(f"pkg_a/{part}", b""), (f"pkg_a/{part.upper()}", b""), *wanted])
        expected = "write the same file"
    elif case == "license-file-value":
        _wheel(dist, "pkg_a", _metadata("pkg-a", **{"License-File": long}))
        expected = "no License-File: LICENSE entry"
    elif case == "not-a-plain-path":
        name = f"pkg_a/{long}\\y"
        _wheel_entries(dist, [(name, b""), *wanted])
        expected = _not_plain_message(name)
    elif case == "dist-info-below-the-top":
        _wheel_entries(dist, [(f"pkg_a/{part}.dist-info/METADATA", b""), *wanted])
        expected = "put a .dist-info folder below the top"
    elif case == "sdist-link":
        with tarfile.open(dist / f"{_P}.tar.gz", "w:gz") as sdist:
            _add(sdist, f"{_P}/PKG-INFO", _metadata("pkg-a"))
            _add(sdist, f"{_P}/LICENSE", LICENSE_TEXT)
            _link(sdist, f"{_P}/{long}", tarfile.SYMTYPE, "LICENSE")
        expected = "are links or special files"
    elif case == "tar-member-name":
        member = tarfile.TarInfo(f"{_P}/{long}")
        member.pax_headers = {"comment": "x"}
        with tarfile.open(dist / f"{_P}.tar.gz", "w:gz") as sdist:
            _add(sdist, f"{_P}/PKG-INFO", _metadata("pkg-a"))
            _add(sdist, f"{_P}/LICENSE", LICENSE_TEXT)
            sdist.addfile(member, io.BytesIO(b""))
        expected = "has pax records"
    elif case in ("expression-value", "classifier-value", "name-value", "legacy-license-value"):
        field, expected = {
            "expression-value": ("License-Expression", "is not ['AGPL-3.0-or-later']"),
            "classifier-value": ("Classifier", "license classifier"),
            "name-value": ("Name", "is not 'pkg_a'"),
            "legacy-license-value": ("License", "legacy License field"),
        }[case]
        value = f"License :: {long}" if field == "Classifier" else long
        _wheel(dist, "pkg_a", _metadata("pkg-a", **{field: value}))
    elif case == "second-dist-info-folder":
        _wheel_entries(dist, [(f"{part}.dist-info/METADATA", b""), *wanted])
        expected = "folder, found"
    elif case == "unicode-path-field":
        entry = zipfile.ZipInfo(f"pkg_a/{long}")
        entry.extra = _unicode_path(entry.filename.encode(), b"pkg_a/x")
        _wheel_entries(dist, wanted)
        with zipfile.ZipFile(dist / f"pkg_a-{VERSION}-py3-none-any.whl", "a") as wheel:
            wheel.writestr(entry, b"")
        expected = "carry a zip Unicode Path field"
    elif case == "two-name-values":
        twice = f"Name: {long}\nName: {long}\n".encode()
        _wheel(dist, "pkg_a", _metadata("pkg-a").replace(b"Name: pkg-a\n", twice))
        expected = "expected one Name"
    elif case == "nul-in-zip-name":
        _wheel_entries(dist, [(f"pkg_a/{long}@", b""), *wanted])
        path = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
        path.write_bytes(path.read_bytes().replace(f"{long}@".encode(), f"{long}\0".encode()))
        expected = "are named differently by some readers"
    else:
        entry = zipfile.ZipInfo(f"pkg_a/{part}")
        entry.extra = b"\xfe\xca\x00\x00"
        path = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
        path.unlink()
        with zipfile.ZipFile(path, "w") as wheel:
            wheel.writestr(entry, b"")
            for name, data in wanted:
                wheel.writestr(name, data)
        expected = "has extra fields"
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert expected in out
    assert len(out) < 2000, len(out)


@pytest.mark.parametrize(
    ("offset", "more"),
    [(28, 1), (30, 4), (32, 4), (32, 22)],
    ids=[
        "name-one-byte-longer",
        "extra-field-into-the-end",
        "comment-into-the-end",
        "comment-is-the-end",
    ],
)
def test_wheel_last_central_record_running_past_the_directory_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], offset: int, more: int
) -> None:
    """Python's zipfile reads the central directory from a buffer of its listed size and
    takes a short last name, extra field or comment silently; Go and unzip read on into
    the end record, so the license entry becomes ``licenses/LICENSEP`` for them."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    wheel = dist / f"pkg_a-{VERSION}-py3-none-any.whl"
    data = bytearray(wheel.read_bytes())
    at = data.rindex(b"PK\x01\x02") + offset
    (length,) = struct.unpack_from("<H", data, at)
    struct.pack_into("<H", data, at, length + more)
    wheel.write_bytes(bytes(data))
    with zipfile.ZipFile(wheel) as archive:
        assert archive.infolist()[-1].orig_filename.startswith(_LICENSE_NAME.decode())
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "central directory" in out


@pytest.mark.parametrize("name", [f"{_P}/", f"{_P}/src/"], ids=["top-folder", "sub-folder"])
def test_sdist_folder_with_type_flag_nul_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """Python's tarfile and GNU tar read type flag NUL with a name ending in "/" as a
    folder; uv reads an empty file, and refuses the archive when it is the top folder."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, _ustar_header(name, _octal_size(0), b"\0") + b"\0" * 1024)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has a type flag that Python's tarfile does not write" in out


@pytest.mark.parametrize(
    "tail",
    [
        _pax("PaxHeaders/x", {"path": f"{_P}/f"}) * 400 + _tar_member(f"{_P}/f", b""),
        _pax("PaxHeaders/x", {"GNU.sparse.map": "a,b"}) + _tar_member(f"{_P}/f", b"x"),
        _pax("PaxHeaders/x", {"GNU.sparse.size": "x"}) + _tar_member(f"{_P}/f", b"x"),
        _pax("PaxHeaders/x", {"size": "9" * 40}) + _tar_member(f"{_P}/f", b"x"),
        _ustar_header(f"{_P}/big", b"\x80\x01" + b"\0" * 10),
        _ustar_header("PaxHeaders/x", b"\x80" + (2**63).to_bytes(11, "big"), tarfile.XHDTYPE),
        _ustar_header("PaxHeaders/g", b"\x80" + (2**63).to_bytes(11, "big"), tarfile.XGLTYPE),
    ],
    ids=[
        "400-pax-headers",
        "sparse-map",
        "sparse-size",
        "huge-pax-size",
        "huge-base-256-size",
        "huge-base-256-pax-header-size",
        "huge-base-256-global-header-size",
    ],
)
def test_hostile_sdist_gives_a_fail_line_not_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tail: bytes
) -> None:
    """Python's tarfile raises RecursionError, ValueError or (on Python 3.11, for an
    extension header with a huge base-256 size) OverflowError on these; the check must
    report the archive, not stop with a traceback before printing any line."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, tail + b"\0" * 1024)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"FAIL pkg_a-{VERSION}.tar.gz: cannot read the source archive" in out
    assert "ok   pkg_b-0.1.0.tar.gz" in out


def _with_field(member: bytes, start: int, field: bytes) -> bytes:
    """A raw tar member with one header field replaced and the checksum recomputed."""
    header = bytearray(member[: tarfile.BLOCKSIZE])
    header[start : start + len(field)] = field
    return _with_checksum(header) + member[tarfile.BLOCKSIZE :]


_LICENSE_MEMBER = _tar_member(f"{_P}/LICENSE", LICENSE_TEXT)


@pytest.mark.parametrize(
    "license_members",
    [
        _pax("PaxHeaders/x", {"uid": "abc"}) + _LICENSE_MEMBER,
        _pax("PaxHeaders/x", {"gid": "-1"}) + _LICENSE_MEMBER,
        _pax("PaxHeaders/x", {"mtime": "abc"}) + _LICENSE_MEMBER,
        _pax("PaxHeaders/x", {"uname": "a\0b"}) + _LICENSE_MEMBER,
        _pax("PaxHeaders/x", {"gname": "a\x01b"}) + _LICENSE_MEMBER,
        _with_field(_pax("PaxHeaders/x", {"mtime": "1"}), 100, b"+000644\0") + _LICENSE_MEMBER,
        _with_field(_LICENSE_MEMBER, 100, b"+000644\0"),
        _with_field(_LICENSE_MEMBER, 108, b"0_0_0_0\0"),
        _with_field(_LICENSE_MEMBER, 136, b"+0000000000\0"),
        _with_field(_LICENSE_MEMBER, 329, b"+000000\0"),
    ],
    ids=[
        "pax-uid-letters",
        "pax-gid-sign",
        "pax-mtime-letters",
        "pax-uname-nul",
        "pax-gname-control-character",
        "pax-header-mode-sign",
        "header-mode-sign",
        "header-uid-underscores",
        "header-mtime-sign",
        "header-device-sign",
    ],
)
def test_sdist_number_or_name_field_only_python_reads_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], license_members: bytes
) -> None:
    """Python's tarfile reads these spellings; Go's reader and uv refuse the archive for
    some of them, and GNU tar reports an error."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, license_members + b"\0" * 1024, with_license=False)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has pax records" in out or "is not a POSIX ustar header" in out


def test_sdist_pax_numbers_and_names_python_writes_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Python's tarfile moves a large uid, a fractional mtime and a non-ASCII user name into
    pax records; those must still pass."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with tarfile.open(dist / f"{_P}.tar.gz", "w:gz") as sdist:
        _add(sdist, f"{_P}/PKG-INFO", _metadata("pkg-a"))
        info = tarfile.TarInfo(f"{_P}/LICENSE")
        info.size = len(LICENSE_TEXT)
        info.uid = info.gid = 4_294_967_295
        info.mtime = 1_700_000_000.123456
        info.uname = info.gname = "bäcker"
        sdist.addfile(info, io.BytesIO(LICENSE_TEXT))
    with tarfile.open(dist / f"{_P}.tar.gz") as sdist:
        assert set(sdist.getmember(f"{_P}/LICENSE").pax_headers) == {
            "uid",
            "gid",
            "mtime",
            "uname",
            "gname",
        }
    status, out = _run(dist, root, capsys)
    assert status == 0, out


def test_long_extension_header_list_and_slashed_name_give_short_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    chain = _pax("PaxHeaders/x", {"path": f"{_P}/f"}) * 200 + _tar_member(f"{_P}/f", b"")
    _raw_sdist(dist, chain + b"\0" * 1024)
    status, out = _run(dist, root, capsys)
    assert status == 1
    [line] = [line for line in out.splitlines() if "has extension headers" in line]
    assert len(line) < 400, len(line)
    slashed = f"{_P}/{'d' * 120}/{'e' * 90}/"
    _raw_sdist(dist, _tar_member(slashed, b"x") + b"\0" * 1024)
    status, out = _run(dist, root, capsys)
    assert status == 1
    [line] = [line for line in out.splitlines() if "names end in /" in line]
    assert len(line) < 250, len(line)


_OTHER_MIT_METADATA = (
    b"Metadata-Version: 2.4\nName: pkg-a\nVersion: 0.2.0\nLicense-Expression: MIT\n"
    b"Classifier: License :: OSI Approved :: MIT License\n\n"
)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ("pkg_a-0.2.0.DIST-INFO/METADATA", "expected only the"),
        ("pkg_a-0.2.0.Dist-Info/METADATA", "expected only the"),
        ("pkg_a-0.2.0.dist-info./METADATA", "expected only the"),
        ("pkg_a-0.2.0.dist-info /METADATA", "expected only the"),
        ("pkg_a-0.2.0.egg-info/PKG-INFO", "egg-info folder or file"),
        ("pkg_a-0.2.0.egg-info", "egg-info folder or file"),
        ("pkg_a-0.2.0.EGG-INFO/PKG-INFO", "egg-info folder or file"),
        (f"{_P}.data/purelib/pkg_a-0.2.0.egg-info/PKG-INFO", "egg-info folder or file"),
        ("zzz-1.data/purelib/pkg_a-0.2.0.egg-info/PKG-INFO", "egg-info folder or file"),
        (
            f"{_P}.data/data/lib/python3.11/site-packages/pkg_a-0.2.0.egg-info/PKG-INFO",
            "egg-info folder or file",
        ),
    ],
    ids=[
        "upper-case-dist-info",
        "mixed-case-dist-info",
        "dist-info-trailing-dot",
        "dist-info-trailing-space",
        "egg-info-folder",
        "egg-info-file",
        "upper-case-egg-info",
        "egg-info-in-purelib",
        "egg-info-in-another-data-folder",
        "egg-info-through-the-data-scheme",
    ],
)
def test_wheel_second_metadata_folder_that_readers_find_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], entry: str, message: str
) -> None:
    """importlib.metadata, and with it pip, takes every folder or file in site-packages
    whose name ends in .dist-info or .egg-info, in any letter case, as an installed
    distribution, and Windows drops a trailing dot or space; such a second folder makes
    readers report its license (here MIT) for the package."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with zipfile.ZipFile(dist / f"{_P}-py3-none-any.whl", "a") as wheel:
        wheel.writestr(entry, _OTHER_MIT_METADATA)
    status, out = _run(dist, root, capsys)
    assert status == 1
    [line] = [line for line in out.splitlines() if line.startswith(f"FAIL {_P}-py3")]
    assert message in line, line


def test_wheel_names_that_only_look_like_metadata_folders_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with zipfile.ZipFile(dist / f"{_P}-py3-none-any.whl", "a") as wheel:
        for name in ("pkg_a/dist-info/x.py", "pkg_a/egg-info.txt", "pkg_a/x.dist-info.py"):
            wheel.writestr(name, b"")
    status, out = _run(dist, root, capsys)
    assert status == 0, out


@pytest.mark.parametrize(
    "entries",
    [
        [
            ("pyproject.toml", b'[project]\nname = "pkg-a"\nlicense = "MIT"\n'),
            ("LICENSE", MIT_TEXT),
            ("PKG-INFO", _OTHER_MIT_METADATA),
        ],
        [("LICENSE", MIT_TEXT)],
        [("zzz-1.0/LICENSE", MIT_TEXT)],
        [(f"{_P}x/LICENSE", MIT_TEXT)],
    ],
    ids=["second-tree-at-the-top", "license-at-the-top", "second-folder", "folder-name-prefix"],
)
def test_sdist_entries_outside_its_folder_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], entries: list[tuple[str, bytes]]
) -> None:
    """pip keeps the archive's root as the build root when the entries do not share one top
    folder, and builds from the pyproject.toml there; uv does the same or refuses the
    archive."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _sdist_entries(
        dist,
        [
            (f"{_P}/PKG-INFO", _metadata("pkg-a")),
            (f"{_P}/pyproject.toml", b"[project]\n"),
            (f"{_P}/LICENSE", LICENSE_TEXT),
            *entries,
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert f"are outside the {_P} folder" in out


def _nested_zip(entries: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as inner:
        for name, data in entries:
            inner.writestr(name, data)
    return buffer.getvalue()


_EGG = "pkg_a-0.2.0-py3.11.egg"
_BUNDLE = _nested_zip([("other_thing-0.2.0.dist-info/METADATA", _OTHER_MIT_METADATA)])


@pytest.mark.parametrize(
    "entries",
    [
        [(f"{_EGG}/EGG-INFO/PKG-INFO", _OTHER_MIT_METADATA)],
        [(_EGG, _nested_zip([("EGG-INFO/PKG-INFO", _OTHER_MIT_METADATA)]))],
        [("pkg_a-0.2.0.EGG/EGG-INFO/PKG-INFO", _OTHER_MIT_METADATA)],
        [(f"{_P}.data/purelib/{_EGG}/EGG-INFO/PKG-INFO", _OTHER_MIT_METADATA)],
        [("pkg_a/bundle.zip", _BUNDLE), ("other-thing.egg-link", b"pkg_a/bundle.zip\n")],
        [("pkg_a/bundle.zip", _BUNDLE), ("zz.pth", b"./pkg_a/bundle.zip\n")],
    ],
    ids=[
        "egg-folder",
        "egg-zip-file",
        "upper-case-egg-folder",
        "egg-folder-in-purelib",
        "egg-link-to-a-zip",
        "pth-file-to-a-zip",
    ],
)
def test_wheel_egg_or_link_to_another_distribution_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], entries: list[tuple[str, bytes]]
) -> None:
    """pip 24 lists an .egg folder or zip file in site-packages by its EGG-INFO/PKG-INFO, and
    follows an .egg-link file; site follows a .pth file, and importlib.metadata then reads
    the folder or zip file it names, here one shipped in the wheel with an MIT license."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with zipfile.ZipFile(dist / f"{_P}-py3-none-any.whl", "a") as wheel:
        for name, data in entries:
            wheel.writestr(name, data)
    status, out = _run(dist, root, capsys)
    assert status == 1
    [line] = [line for line in out.splitlines() if line.startswith(f"FAIL {_P}-py3")]
    assert "take as, or follow to, another distribution" in line, line


def test_wheel_names_that_only_look_like_eggs_or_path_files_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with zipfile.ZipFile(dist / f"{_P}-py3-none-any.whl", "a") as wheel:
        for name in (
            "pkg_a/egg.py",
            "pkg_a/x.egg.txt",
            "pkg_a/pth/notes.txt",
            "pkg_a/egg-link/x.py",
        ):
            wheel.writestr(name, b"")
    status, out = _run(dist, root, capsys)
    assert status == 0, out


def _star_prefix_license() -> bytes:
    """A member that Go's reader takes as star format (a 131-byte name prefix and "tar\\0"
    at the end of the header), so it names it <top>/XXX.../../LICENSE and writes the MIT
    text over the license; Python, GNU tar and uv name it <top>/XXX.../..0/LICENSE."""
    prefix = f"{_P}/" + "X" * (131 - len(_P) - 4) + "/..0"
    assert len(prefix) == 132 and prefix[:131].endswith("/..")
    header = bytearray(_tar_member("LICENSE", MIT_TEXT)[: tarfile.BLOCKSIZE])
    header[345 : 345 + len(prefix)] = prefix.encode()
    header[508:512] = b"tar\0"
    return _with_checksum(header) + MIT_TEXT + b"\0" * (-len(MIT_TEXT) % tarfile.BLOCKSIZE)


_LONG_PAX_NAME = f"{_P}/" + "n" * 150


@pytest.mark.parametrize(
    "license_members",
    [
        _LICENSE_MEMBER + _star_prefix_license(),
        _with_field(_LICENSE_MEMBER, 476, b"zzzzzzzzzzz\0" + b"\0" * 20 + b"tar\0"),
        _with_field(_LICENSE_MEMBER, 476, b"0zzzzzzzzzz 0zzzzzzzzzz "),
        _LICENSE_MEMBER
        + _with_field(_pax("PaxHeaders/x", {"mtime": "1"}), 508, b"tar\0")
        + _tar_member(f"{_P}/f", b"x"),
        _with_field(_LICENSE_MEMBER, 0, f"{_P}/LICENSE\0junk".encode()),
        _with_field(_LICENSE_MEMBER, 157, b"x"),
        _with_field(_LICENSE_MEMBER, 265, b"root\0junk"),
        _with_field(_LICENSE_MEMBER, 297, b"root\0junk"),
    ],
    ids=[
        "star-prefix-names-the-mit-text-license-in-go",
        "star-trailer-on-the-license",
        "star-times-for-gnu-tar",
        "star-trailer-on-a-pax-header",
        "bytes-after-the-name",
        "link-name-on-a-file",
        "bytes-after-the-user-name",
        "bytes-after-the-group-name",
    ],
)
def test_sdist_header_text_or_unused_bytes_python_ignores_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], license_members: bytes
) -> None:
    """Python's tarfile ignores what follows a NUL in a text field and the last 12 bytes of
    a header; Go's reader takes "tar\\0" there as the star format (another name prefix, or
    an error for other bytes), and GNU tar takes digits as star time stamps."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _raw_sdist(dist, license_members + b"\0" * 1024, with_license=False)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "is not a POSIX ustar header" in out


def _sdist_with(dist: Path, extra: list[tarfile.TarInfo], *, first: bool = False) -> None:
    """pkg_a's source archive as Python's tarfile writes it (pax format), with the extra
    members (data "x" * size) before or after PKG-INFO, pyproject.toml and LICENSE."""
    base = []
    for name, data in (
        (f"{_P}/PKG-INFO", _metadata("pkg-a")),
        (f"{_P}/pyproject.toml", b"[project]\n"),
        (f"{_P}/LICENSE", LICENSE_TEXT),
    ):
        info = tarfile.TarInfo(name)
        info.size = len(data)
        base.append((info, data))
    more = [(info, b"x" * info.size) for info in extra]
    with tarfile.open(dist / f"{_P}.tar.gz", "w:gz", format=tarfile.PAX_FORMAT) as sdist:
        for info, data in (more + base) if first else (base + more):
            sdist.addfile(info, io.BytesIO(data))


def _member(name: str, *, uname: str = "", gname: str = "") -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size = 2
    info.uname, info.gname = uname, gname
    return info


@pytest.mark.parametrize(
    "extra",
    [
        _member(f"{_P}/zz", uname="u" * (1100 * 1024)),
        _member(f"{_P}/zz", uname="u" * 256),
        _member(f"{_P}/zz", gname="g" * 256),
    ],
    ids=["user-name-over-1-MiB", "user-name-of-256-bytes", "group-name-of-256-bytes"],
)
def test_sdist_pax_user_or_group_name_too_long_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: tarfile.TarInfo
) -> None:
    """Go's reader refuses a pax header over 1 MiB ("header field too long") and writes no
    LICENSE; the check allows names of at most 255 bytes, which no real build exceeds."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _sdist_with(dist, [extra], first=True)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has pax records" in out


def test_sdist_pax_long_name_and_255_byte_names_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _sdist_with(
        dist,
        [_member(_LONG_PAX_NAME), _member(f"{_P}/" + "p" * 255, uname="u" * 255, gname="g" * 255)],
    )
    status, out = _run(dist, root, capsys)
    assert status == 0, out


@pytest.mark.parametrize(
    "name",
    [f"{_P}/" + "a" * 256, f"{_P}/" + "/".join(["d" * 200] * 25) + "/f", f"{_P}/" + "e" * 300],
    ids=["256-character-part", "path-over-4096", "300-character-part"],
)
def test_sdist_entry_name_no_file_system_takes_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """No common file system takes a name part over 255 bytes; Python's tarfile and pip stop
    there ("File name too long") before they write the license."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _sdist_with(dist, [_member(name)], first=True)
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "are not plain relative paths" in out


@pytest.mark.parametrize(
    "name",
    ["pkg_a/" + "a" * 300 + ".py", "pkg_a/" + "/".join(["d" * 200] * 3) + "/f.py"],
    ids=["300-character-part", "613-character-path"],
)
def test_wheel_entry_name_no_file_system_takes_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """Python's zipfile, pip and uv stop at such an entry before they write the license; the
    check allows paths of at most 512 characters, which no real build comes near."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    _wheel_entries(
        dist,
        [
            (name, b""),
            (_METADATA_NAME.decode(), _metadata("pkg-a")),
            (_LICENSE_NAME.decode(), LICENSE_TEXT),
        ],
    )
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "are not plain relative paths" in out


def test_wheel_names_of_255_character_parts_and_412_characters_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    with zipfile.ZipFile(dist / f"{_P}-py3-none-any.whl", "a") as wheel:
        wheel.writestr("pkg_a/" + "a" * 255, b"")
        wheel.writestr("pkg_a/" + "/".join(["d" * 200] * 2) + "/f.py", b"")
    status, out = _run(dist, root, capsys)
    assert status == 0, out


@pytest.mark.parametrize(
    ("local", "central"),
    [(0x20, 0x20), (0x800, 0), (0, 0x800), (0x8000, 0x8000)],
    ids=[
        "compressed-patched-data-bit-5",
        "utf8-bit-in-the-local-header-only",
        "utf8-bit-in-the-central-directory-only",
        "reserved-bit-15",
    ],
)
def test_wheel_flag_bits_python_does_not_write_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], local: int, central: int
) -> None:
    """Python's zipfile, pip and uv refuse an entry marked as compressed patched data, and
    unzip warns when the local and central flags differ; Python writes no flag bits for an
    entry with an ASCII name."""
    root = _repo(tmp_path)
    dist = _good_dist(tmp_path)
    path = dist / f"{_P}-py3-none-any.whl"
    data = bytearray(path.read_bytes())
    start = struct.unpack_from("<L", data, len(data) - 22 + 16)[0]
    for position, bits in ((6, local), (start + 8, central)):
        struct.pack_into("<H", data, position, struct.unpack_from("<H", data, position)[0] | bits)
    path.write_bytes(bytes(data))
    status, out = _run(dist, root, capsys)
    assert status == 1
    assert "has flag bits that Python's zipfile does not write" in out


_WHEELS_ROW_WORDS = (
    "source archive",
    "scripts/check_dist_license.py",
    "installs the wheels",
    "clean venv",
    "--help",
    "component tests",
    "end-to-end test",
)


def _wheels_doc_problems(workflow: str, guidelines: str) -> list[str]:
    """Problems with the `wheels` row of the CI_CD_GUIDELINES.md jobs table and the build
    and license steps of the `wheels` job in ci.yml: the job must build every wheel and
    source archive (`uv build --all-packages`) and run scripts/check_dist_license.py in a step
    without an `if` or `continue-on-error` key, and the row must name that and the other
    steps it lists. Only those words are looked for; an empty list means none is missing.

    It is a drift check on ci.yml as written, not a YAML parser: it reads the file line by
    line and expects a step's command on its `run:` line and the build command on one line.
    The same workflow written another way (the license command in a `run: |` block, the build
    folded over lines) can make it report a problem, and a workflow rewritten around it can
    pass."""
    problems = []
    lines = workflow.splitlines()
    if lines.count("  wheels:") != 1:
        return ["expected one wheels job in ci.yml"]
    job = []
    for line in lines[lines.index("  wheels:") + 1 :]:
        if line.startswith("  ") and line[2:3].isalnum():
            break  # the next job
        if not line.lstrip().startswith("#"):
            job.append(line)
    starts = [i for i, line in enumerate(job) if line.lstrip().startswith("- ")]
    found = [
        i
        for i, line in enumerate(job)
        if any(s <= i for s in starts)  # inside a step, not a job-level key
        and line.lstrip().removeprefix("- ").startswith("run:")
        and "scripts/check_dist_license.py" in line
    ]
    if not found:
        problems.append("the wheels job does not run scripts/check_dist_license.py")
    else:
        # The license step runs from its "- " line to the next step's; it may not carry
        # either step key that skips it or lets the job pass when it fails, quoted or not.
        start = max(s for s in starts if s <= found[0])
        end = min((s for s in starts if s > found[0]), default=len(job))
        keys = {
            line.lstrip().removeprefix("- ").split(":", 1)[0].strip().strip("'\"")
            for line in job[start:end]
        }
        if keys & {"if", "continue-on-error"}:
            problems.append("the wheels job can skip or ignore the license check")
    builds = [line for line in job if "uv build" in line]
    if (
        not builds
        or any("--all-packages" not in line for line in builds)
        or any("--wheel" in line or "--sdist" in line for line in builds)
    ):
        problems.append(f"the wheels job builds {builds}, not every wheel and source archive")
    rows = [line for line in guidelines.splitlines() if line.startswith("| `wheels` |")]
    if len(rows) != 1:
        return [*problems, f"expected one wheels row, found {len(rows)}"]
    for words in _WHEELS_ROW_WORDS:
        if words not in rows[0]:
            problems.append(f"the wheels row does not name {words!r}")
    return problems


def _ci_text() -> tuple[str, str]:
    return (
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"),
        (ROOT / "CI_CD_GUIDELINES.md").read_text(encoding="utf-8"),
    )


def test_ci_guidelines_wheels_row_names_the_license_check() -> None:
    """The `wheels` row of the CI_CD_GUIDELINES.md jobs table names the source archives and
    the license check as well as the wheel install and tests (INV-PR81-DOC-01)."""
    assert _wheels_doc_problems(*_ci_text()) == []


_LICENSE_STEP = "run: uv run --no-project python scripts/check_dist_license.py"
WheelsChange = Literal[
    "comment out the license step",
    "move the license step to another job",
    "build wheels only",
    "build one package",
    "skip the license step",
    "let the license step fail",
]


def _broken_workflow(workflow: str, change: WheelsChange) -> str:
    """ci.yml with one change that the doc check must catch."""
    assert workflow.count(_LICENSE_STEP) == 1
    assert workflow.count("uv build --all-packages") == 1
    if change == "comment out the license step":
        return workflow.replace(_LICENSE_STEP, "# " + _LICENSE_STEP)
    if change == "move the license step to another job":
        return workflow.replace(_LICENSE_STEP, "run: true") + f"      - {_LICENSE_STEP}\n"
    if change == "build wheels only":
        return workflow.replace("uv build --all-packages", "uv build --all-packages --wheel")
    if change == "build one package":
        return workflow.replace("uv build --all-packages", "uv build --package invest-data")
    if change == "skip the license step" or change == "let the license step fail":
        key = "if: false" if change == "skip the license step" else "continue-on-error: true"
        return workflow.replace(
            f"        {_LICENSE_STEP}", f"        {key}\n        {_LICENSE_STEP}"
        )
    assert_never(change)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ("comment out the license step", "does not run scripts/check_dist_license.py"),
        ("move the license step to another job", "does not run scripts/check_dist_license.py"),
        ("build wheels only", "builds"),
        ("build one package", "builds"),
        ("skip the license step", "can skip or ignore"),
        ("let the license step fail", "can skip or ignore"),
    ],
)
def test_wheels_doc_check_sees_only_live_steps_of_the_wheels_job(
    change: WheelsChange, expected: str
) -> None:
    """The doc check reads the `wheels` job's own live steps, so a license step that is
    commented out, moved to another job, or carries a step-level `if:` or
    `continue-on-error:`, or a build line with `--wheel` or without `--all-packages`, makes
    it fail (PR #82 rounds 1, 2 and 4)."""
    workflow, guidelines = _ci_text()
    broken = _broken_workflow(workflow, change)
    assert broken != workflow
    assert any(expected in problem for problem in _wheels_doc_problems(broken, guidelines))


def test_broken_workflow_refuses_an_unknown_change() -> None:
    """A change name without its own branch fails instead of running another change
    (PR #82 round 3). The cast passes a value outside WheelsChange on purpose."""
    with pytest.raises(AssertionError):
        _broken_workflow(_ci_text()[0], cast(WheelsChange, "no such change"))


_OLD_WHEELS_ROW = (
    "| `wheels` | Builds all three wheels, installs them into a clean venv, runs each CLI's"
    " `--help`, then runs the component tests and the end-to-end test against the installed"
    " wheels |"
)


def test_wheels_doc_check_catches_the_row_before_pr_82() -> None:
    """The row half of the doc check fails on the row #82 replaced (PR #82 round 3)."""
    workflow, guidelines = _ci_text()
    (row,) = [line for line in guidelines.splitlines() if line.startswith("| `wheels` |")]
    problems = _wheels_doc_problems(workflow, guidelines.replace(row, _OLD_WHEELS_ROW))
    assert "the wheels row does not name 'source archive'" in problems
    assert "the wheels row does not name 'scripts/check_dist_license.py'" in problems


_EXPECTED_ROW_WORDS = (
    "source archive",
    "scripts/check_dist_license.py",
    "installs the wheels",
    "clean venv",
    "--help",
    "component tests",
    "end-to-end test",
)


def test_wheels_doc_check_requires_exactly_the_expected_row_words() -> None:
    """The check's word list is the list the next test drops word by word, so no word is
    dropped from the check or added to it without a case (PR #82 rounds 5 and 6)."""
    assert _WHEELS_ROW_WORDS == _EXPECTED_ROW_WORDS


@pytest.mark.parametrize("words", _EXPECTED_ROW_WORDS)
def test_wheels_doc_check_catches_a_row_without_one_of_its_words(words: str) -> None:
    """Each word the row must name has a case that drops it. The list is written out apart
    from the check's own, so a change to either fails a test (PR #82 round 5)."""
    workflow, guidelines = _ci_text()
    (row,) = [line for line in guidelines.splitlines() if line.startswith("| `wheels` |")]
    assert words in row
    stale = guidelines.replace(row, row.replace(words, ""))
    assert _wheels_doc_problems(workflow, stale) == [f"the wheels row does not name {words!r}"]


def test_other_wheels_job_summaries_name_the_source_archives() -> None:
    """README's CI sentence and the `wheels` job's own comment also name the source archives
    and the license check (PR #82 round 3)."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    (sentence,) = [line for line in readme if line.startswith("CI additionally builds")]
    assert "source archives" in sentence
    assert "scripts/check_dist_license.py" in sentence
    assert "component and end-to-end tests against the installed wheels" in sentence
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8").splitlines()
    comment = workflow[workflow.index("  wheels:") + 1]
    assert comment.lstrip().startswith("#")
    assert "source archives" in comment
    assert "license" in comment


def test_wheels_doc_check_finds_the_license_step_after_an_earlier_mention() -> None:
    """A job name that names the script before the steps neither crashes the doc check nor
    counts as the license step (ChatGPT INV-PR82-O3, 2026-12-15; PR #82 round 5)."""
    workflow, guidelines = _ci_text()
    header = "  wheels:\n"
    assert workflow.count(header) == 1
    valid = workflow.replace(
        header, header + "    name: wheels (scripts/check_dist_license.py)\n", 1
    )
    assert _wheels_doc_problems(valid, guidelines) == []
    without_step = _broken_workflow(valid, "comment out the license step")
    assert "the wheels job does not run scripts/check_dist_license.py" in _wheels_doc_problems(
        without_step, guidelines
    )


KeysChange = Literal["quote the skip key", "name the script but run nothing"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ("quote the skip key", "can skip or ignore"),
        ("name the script but run nothing", "does not run scripts/check_dist_license.py"),
    ],
)
def test_wheels_doc_check_reads_keys_and_commands(change: KeysChange, expected: str) -> None:
    """A quoted `if` key still counts, and a step that only names the script without running
    it does not (ChatGPT INV-PR82-O1, 2026-12-15)."""
    workflow, guidelines = _ci_text()
    step = f"        {_LICENSE_STEP}"
    assert workflow.count(step) == 1
    if change == "quote the skip key":
        broken = workflow.replace(step, f'        "if": false\n{step}')
    elif change == "name the script but run nothing":
        broken = workflow.replace(step, "        run: true")
        assert "Check the license in the built wheels and source archives" in broken
        broken = broken.replace(
            "Check the license in the built wheels and source archives",
            "Check the license (scripts/check_dist_license.py)",
        )
    else:
        assert_never(change)
    assert any(expected in problem for problem in _wheels_doc_problems(broken, guidelines))
