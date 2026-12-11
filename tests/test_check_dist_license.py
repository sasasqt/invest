"""The built-archive license check used by CI: good archives pass, and each way a tested
license entry or license field can go wrong or be shadowed fails."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import struct
import subprocess
import sys
import tarfile
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path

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
            wheel.writestr(name, data)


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
    assert "not plain relative paths" in out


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
    assert f"FAIL {name}: cannot read the" in out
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
