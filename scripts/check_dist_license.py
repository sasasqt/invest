"""Check that every built wheel and source archive carries invest's license.

CI's ``wheels`` job runs it on the build output::

    uv build --all-packages --out-dir dist
    uv run --no-project python scripts/check_dist_license.py dist

Hatchling writes the license metadata from ``license`` and ``license-files`` in each
package's ``pyproject.toml``, but it does not fail when a listed license file is
missing, so this check reads the built archives themselves. For every workspace member
named in the root ``pyproject.toml`` it expects exactly one wheel and one source archive
in the folder, and checks in each: core metadata version 2.4 or later (the first that
has ``License-Expression``), the member's ``Name``, ``License-Expression`` equal to the
member's declared ``license``, a ``License-File: LICENSE`` entry, and a ``LICENSE`` file
(``<name>-<version>.dist-info/licenses/LICENSE`` in the wheel, where the ``.dist-info``
folder must be the one the wheel's file name names and the only one, and
``<name>-<version>/LICENSE`` in the source archive, where it must be a regular file,
not a link) whose bytes equal the root ``LICENSE``. Each of these entries must appear
exactly once, counting every spelling an unpacker writes to the same file (``./a``,
``a/./b``). Other files in the folder, such as
the ``.gitignore`` that uv writes there, are ignored; a wheel or source archive that
belongs to no member is reported. The archives are read, never extracted.

The exit status is 1 when any check fails, 2 when the folder, the root ``LICENSE`` or
the workspace configuration cannot be read, and 0 otherwise.
"""

from __future__ import annotations

import argparse
import io
import posixpath
import re
import sys
import tarfile
import tomllib
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from email.message import Message
from email.parser import HeaderParser
from pathlib import Path
from typing import Literal, TypeVar

ROOT = Path(__file__).resolve().parents[1]
LICENSE_FILE = "LICENSE"
MIN_METADATA_VERSION = (2, 4)
WHEEL_SUFFIX = ".whl"
SDIST_SUFFIX = ".tar.gz"

ArchiveKind = Literal["wheel", "sdist"]
ARCHIVE_KINDS: tuple[ArchiveKind, ...] = ("wheel", "sdist")

Entry = TypeVar("Entry", zipfile.ZipInfo, tarfile.TarInfo)


class ConfigError(Exception):
    """The dist folder, the root LICENSE or the workspace configuration cannot be read."""


@dataclass(frozen=True)
class Member:
    """A workspace member: its normalized project name and its declared license."""

    name: str
    license: str


def normalize(name: str) -> str:
    """Return a distribution name as wheel and source archive file names spell it."""
    return re.sub(r"[-_.]+", "_", name).lower()


def _table(value: object, what: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ConfigError(f"{what} is missing or not a table")
    return value


def _read_toml(path: Path) -> dict[str, object]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot read {path}: {error}") from error


def workspace_members(root: Path) -> list[Member]:
    """Read the members of the uv workspace at ``root`` and their declared licenses."""
    tool = _table(_read_toml(root / "pyproject.toml").get("tool"), "[tool]")
    uv = _table(tool.get("uv"), "[tool.uv]")
    workspace = _table(uv.get("workspace"), "[tool.uv.workspace]")
    folders = workspace.get("members")
    if not isinstance(folders, list) or not folders:
        raise ConfigError("[tool.uv.workspace] members is missing or empty")
    members: list[Member] = []
    for folder in folders:
        if not isinstance(folder, str):
            raise ConfigError(f"workspace member {folder!r} is not a string")
        project = _table(
            _read_toml(root / folder / "pyproject.toml").get("project"), f"[project] of {folder}"
        )
        name = project.get("name")
        declared = project.get("license")
        if not isinstance(name, str) or not isinstance(declared, str):
            raise ConfigError(f"[project] of {folder} has no string name and license")
        members.append(Member(normalize(name), declared))
    if len({member.name for member in members}) != len(members):
        raise ConfigError("two workspace members have the same name")
    return members


def _headers(data: bytes) -> Message:
    return HeaderParser().parsestr(data.decode("utf-8"))


def _version_tuple(text: str) -> tuple[int, ...] | None:
    if not re.fullmatch(r"\d+(\.\d+)*", text):
        return None
    return tuple(int(part) for part in text.split("."))


def check_metadata(label: str, metadata: Message, member: Member) -> list[str]:
    """Check one archive's core metadata against the member's declaration."""
    problems: list[str] = []
    version_text = str(metadata.get("Metadata-Version", "")).strip()
    version = _version_tuple(version_text)
    if version is None or version < MIN_METADATA_VERSION:
        problems.append(
            f"{label}: Metadata-Version {version_text!r} is older than 2.4,"
            " the first version with License-Expression"
        )
    name = str(metadata.get("Name", "")).strip()
    if normalize(name) != member.name:
        problems.append(f"{label}: Name {name!r} is not {member.name!r}")
    expressions = [str(value).strip() for value in metadata.get_all("License-Expression") or []]
    if expressions != [member.license]:
        problems.append(f"{label}: License-Expression {expressions} is not [{member.license!r}]")
    files = [str(value).strip() for value in metadata.get_all("License-File") or []]
    if LICENSE_FILE not in files:
        problems.append(f"{label}: no License-File: {LICENSE_FILE} entry (found {files})")
    return problems


def normalize_entry(name: str) -> str:
    """Return the path an unpacker writes an archive entry to, relative to its target.

    Unpackers treat ``./a``, ``a/./b``, ``/a`` and, on Windows, ``a\\b`` like ``a``,
    ``a/b``, ``a`` and ``a/b``, so two entries with the same normalized name end up in
    the same file, and whichever comes last wins.
    """
    path = posixpath.normpath(name.replace("\\", "/").lstrip("/"))
    return "" if path == "." else path


def _index(entries: Iterable[tuple[str, Entry]]) -> dict[str, list[Entry]]:
    index: dict[str, list[Entry]] = {}
    for name, entry in entries:
        index.setdefault(normalize_entry(name), []).append(entry)
    return index


def _sole(index: dict[str, list[Entry]], name: str, label: str) -> Entry | str:
    """Return the one entry for ``name``, or the problem when there is none or several."""
    entries = index.get(name, [])
    if len(entries) > 1:
        return f"{label}: {len(entries)} entries for {name}, an unpacker keeps only the last"
    if not entries:
        return f"{label}: no regular file {name}"
    return entries[0]


def check_wheel(path: Path, member: Member, license_bytes: bytes) -> list[str]:
    """Check a wheel's metadata and its bundled license file."""
    label = path.name
    parts = path.name[: -len(WHEEL_SUFFIX)].split("-")
    if len(parts) not in (5, 6):
        return [f"{label}: not a wheel file name (name-version[-build]-python-abi-platform)"]
    dist_info = f"{parts[0]}-{parts[1]}.dist-info"
    try:
        with zipfile.ZipFile(path) as wheel:
            index = _index((info.filename, info) for info in wheel.infolist())
            folders = sorted(
                {n.split("/", 1)[0] for n in index if n.split("/", 1)[0].endswith(".dist-info")}
            )
            if folders != [dist_info]:
                return [f"{label}: expected only the {dist_info} folder, found {folders}"]
            problems: list[str] = []
            contents: dict[str, bytes] = {}
            for name in (f"{dist_info}/METADATA", f"{dist_info}/licenses/{LICENSE_FILE}"):
                entry = _sole(index, name, label)
                if isinstance(entry, str):
                    problems.append(entry)
                elif entry.is_dir():
                    problems.append(f"{label}: no regular file {name}")
                else:
                    contents[name] = wheel.read(entry)
            metadata = contents.get(f"{dist_info}/METADATA")
            if metadata is None:
                return problems
            problems[:0] = check_metadata(label, _headers(metadata), member)
            bundled = contents.get(f"{dist_info}/licenses/{LICENSE_FILE}")
            if bundled is not None and bundled != license_bytes:
                where = f"{dist_info}/licenses/{LICENSE_FILE}"
                problems.append(f"{label}: {where} differs from the root {LICENSE_FILE}")
            return problems
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as error:
        return [f"{label}: cannot read the wheel: {error}"]


def check_sdist(path: Path, member: Member, license_bytes: bytes) -> list[str]:
    """Check a source archive's metadata and its license file."""
    label = path.name
    prefix = path.name[: -len(SDIST_SUFFIX)]
    try:
        with tarfile.open(path, "r:gz") as sdist:
            index = _index((info.name, info) for info in sdist.getmembers())
            problems: list[str] = []
            contents: dict[str, bytes] = {}
            for name in (f"{prefix}/PKG-INFO", f"{prefix}/{LICENSE_FILE}"):
                entry = _sole(index, name, label)
                if isinstance(entry, str):
                    problems.append(entry)
                    continue
                handle = sdist.extractfile(entry) if entry.isfile() else None
                if handle is None:
                    problems.append(f"{label}: no regular file {name}")
                    continue
                with handle:
                    contents[name] = handle.read()
            pkg_info = contents.get(f"{prefix}/PKG-INFO")
            if pkg_info is None:
                return problems
            problems[:0] = check_metadata(label, _headers(pkg_info), member)
            license_text = contents.get(f"{prefix}/{LICENSE_FILE}")
            if license_text is not None and license_text != license_bytes:
                problems.append(
                    f"{label}: {prefix}/{LICENSE_FILE} differs from the root {LICENSE_FILE}"
                )
            return problems
    except (OSError, tarfile.TarError, UnicodeDecodeError) as error:
        return [f"{label}: cannot read the source archive: {error}"]


def check(dist: Path, root: Path) -> tuple[list[str], list[str]]:
    """Return the archives that passed and the problems found, in file name order."""
    members = {member.name: member for member in workspace_members(root)}
    try:
        license_bytes = (root / LICENSE_FILE).read_bytes()
        files = sorted(p for p in dist.iterdir() if p.is_file())
    except OSError as error:
        raise ConfigError(str(error)) from error
    passed: list[str] = []
    problems: list[str] = []
    found: dict[tuple[str, ArchiveKind], list[Path]] = {
        (name, kind): [] for name in members for kind in ARCHIVE_KINDS
    }
    for path in files:
        kind: ArchiveKind
        if path.name.endswith(WHEEL_SUFFIX):
            kind = "wheel"
        elif path.name.endswith(SDIST_SUFFIX):
            kind = "sdist"
        else:
            continue
        name = normalize(path.name.split("-", 1)[0])
        if name not in members:
            problems.append(f"{path.name}: belongs to no workspace member ({sorted(members)})")
            continue
        found[(name, kind)].append(path)
        checker = check_wheel if kind == "wheel" else check_sdist
        archive_problems = checker(path, members[name], license_bytes)
        problems.extend(archive_problems)
        if not archive_problems:
            passed.append(path.name)
    for (name, kind), paths in found.items():
        if len(paths) != 1:
            problems.append(f"{name}: expected one {kind}, found {[p.name for p in paths]}")
    return passed, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("dist", type=Path, help="folder with the built wheels and source archives")
    parser.add_argument(
        "--root", type=Path, default=ROOT, help="repository root (default: this checkout)"
    )
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        # Metadata values may hold characters a legacy code page cannot print.
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        passed, problems = check(args.dist, args.root)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for name in passed:
        print(f"ok   {name}")
    for problem in problems:
        print(f"FAIL {problem}")
    print(f"{len(passed)} archive(s) passed, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
