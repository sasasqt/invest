"""Check that every built wheel and source archive carries invest's license.

CI's ``wheels`` job runs it on the build output::

    uv build --all-packages --out-dir dist
    uv run --no-project python scripts/check_dist_license.py dist

Hatchling writes the license metadata from ``license`` and ``license-files`` in each
package's ``pyproject.toml``, but it does not fail when a listed license file is
missing, so this check reads the built archives themselves. For every workspace member
named in the root ``pyproject.toml`` it expects exactly one wheel and one source archive
in the folder, and checks in each: one core metadata version, 2.4 or later (the first
that has ``License-Expression``), one ``Name`` naming the member, ``License-Expression``
equal to the member's declared ``license`` (case ignored, as in SPDX) and no other
license statement (no legacy ``License`` field, no ``License ::`` classifier), a
``License-File: LICENSE`` entry, and a ``LICENSE`` file
(``<name>-<version>.dist-info/licenses/LICENSE`` in the wheel, where the ``.dist-info``
folder must be the one the wheel's file name names and the only one, and
``<name>-<version>/LICENSE`` in the source archive, where it must be a regular file,
not a link) whose bytes equal the root ``LICENSE``. Every entry name must be a plain
relative path in printable ASCII (no leading ``/``, no empty, ``.`` or ``..`` part, no
backslash, no character Windows forbids in names, no ``~`` before a digit as in 8.3
short names), and no two entries may write the same file on a common file system (case
and trailing dots or spaces ignored, a wheel's ``.data/purelib`` and ``.data/platlib``
files mapped to where they install). A source archive may hold only regular files and
folders, no links or special files. A wheel may hold no ``.dist-info`` folder below the
top level (pip installs every top-level ``*.data`` folder, and its ``data`` scheme can
point into site-packages), and no entry whose name zip readers take differently (a zip
Unicode Path field, or a name Python's reader changes, such as one cut at a NUL byte).
With all that, the entry found by its exact name is the one an unpacker or installer
writes to that file.
Other files in the folder, such as the ``.gitignore`` that uv writes there, are
ignored; a wheel or source archive that belongs to no member is reported. The archives
are read, never extracted.

The exit status is 1 when any check fails, 2 when the folder, the root ``LICENSE`` or
the workspace configuration cannot be read, and 0 otherwise.
"""

from __future__ import annotations

import argparse
import io
import re
import struct
import sys
import tarfile
import tomllib
import zipfile
import zlib
from dataclasses import dataclass
from email.message import Message
from email.parser import HeaderParser
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
LICENSE_FILE = "LICENSE"
MIN_METADATA_VERSION = (2, 4)
WHEEL_SUFFIX = ".whl"
SDIST_SUFFIX = ".tar.gz"

ArchiveKind = Literal["wheel", "sdist"]
ARCHIVE_KINDS: tuple[ArchiveKind, ...] = ("wheel", "sdist")

READABLE_ERRORS = (
    OSError,
    EOFError,
    zlib.error,
    NotImplementedError,
    zipfile.BadZipFile,
    tarfile.TarError,
    UnicodeDecodeError,
)
LIB_SCHEMES = ("purelib", "platlib")
UNICODE_PATH_FIELD = 0x7075
# A character that some file system or unpacker drops, maps or treats specially: anything
# outside printable ASCII (control, zero-width and other non-ASCII characters), the
# characters Windows forbids in names (":" also opens an NTFS stream), and "~" followed by a
# digit, the pattern of Windows 8.3 short names.
UNSAFE_NAME = re.compile(r'[^\x20-\x7e]|[\\:*?"<>|]|~[0-9]')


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
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){0,3}", text):
        return None
    return tuple(int(part) for part in text.split("."))


def _values(metadata: Message, field: str) -> list[str]:
    return [str(value).strip() for value in metadata.get_all(field) or []]


def check_metadata(label: str, metadata: Message, member: Member) -> list[str]:
    """Check one archive's core metadata against the member's declaration.

    The expression must be the only license statement: PEP 639 deprecates license
    classifiers and the ``License`` field once ``License-Expression`` is used.
    """
    problems: list[str] = []
    for field in ("Metadata-Version", "Name"):
        if len(_values(metadata, field)) != 1:
            problems.append(f"{label}: expected one {field}, found {_values(metadata, field)}")
    version_text = (_values(metadata, "Metadata-Version") or [""])[0]
    version = _version_tuple(version_text)
    if version is None:
        problems.append(f"{label}: {version_text[:40]!r} is not a metadata version")
    elif version < MIN_METADATA_VERSION:
        problems.append(
            f"{label}: Metadata-Version {version_text!r} is older than 2.4,"
            " the first version with License-Expression"
        )
    name = (_values(metadata, "Name") or [""])[0]
    if normalize(name) != member.name:
        problems.append(f"{label}: Name {name!r} is not {member.name!r}")
    expressions = _values(metadata, "License-Expression")
    if [e.casefold() for e in expressions] != [member.license.casefold()]:
        problems.append(f"{label}: License-Expression {expressions} is not [{member.license!r}]")
    legacy = _values(metadata, "License")
    if legacy:
        problems.append(f"{label}: legacy License field {legacy} beside the expression")
    classifiers = [c for c in _values(metadata, "Classifier") if c.startswith("License ::")]
    if classifiers:
        problems.append(f"{label}: license classifier {classifiers} beside the expression")
    files = _values(metadata, "License-File")
    if LICENSE_FILE not in files:
        problems.append(f"{label}: no License-File: {LICENSE_FILE} entry (found {files})")
    return problems


def plain_entry(name: str) -> bool:
    """Whether an archive entry name is a plain relative path that every unpacker places
    the same way: ``/``-separated printable ASCII, with no leading ``/``, no empty, ``.``
    or ``..`` part (a directory entry may end with one ``/``) and no character that
    ``UNSAFE_NAME`` matches, such as a backslash or a colon."""
    path = name[:-1] if name.endswith("/") else name
    parts = path.split("/")
    return (
        bool(path)
        and not UNSAFE_NAME.search(path)
        and all(part not in ("", ".", "..") for part in parts)
    )


def _extra_field_ids(extra: bytes) -> list[int]:
    """The header ids of a zip entry's extra fields (each: id, size, then size bytes)."""
    ids: list[int] = []
    offset = 0
    while offset + 4 <= len(extra):
        field_id, size = struct.unpack_from("<HH", extra, offset)
        ids.append(field_id)
        offset += 4 + size
    return ids


def zip_name_problems(label: str, infos: list[zipfile.ZipInfo]) -> list[str]:
    """Report entries whose name not every zip reader takes the same way: a Unicode Path
    field (0x7075), which Python 3.12 and later apply and Python 3.11 ignores, and a name
    that this reader changed (cut at a NUL byte, or a Windows separator replaced)."""
    unicode_path = [
        info.orig_filename for info in infos if UNICODE_PATH_FIELD in _extra_field_ids(info.extra)
    ]
    if unicode_path:
        return [
            f"{label}: entries {unicode_path[:5]} carry a zip Unicode Path field (0x7075),"
            " which some readers apply and others ignore"
        ]
    renamed = [info.orig_filename for info in infos if info.orig_filename != info.filename]
    if renamed:
        return [f"{label}: entries {renamed[:5]!r} are named differently by some readers"]
    return []


def _fold(path: str) -> str:
    """The key under which case-insensitive file systems (Windows, macOS) store a path;
    Windows also drops trailing dots and spaces from each part."""
    return "/".join(part.casefold().rstrip(". ") for part in path.split("/"))


def _target(name: str, data_dir: str | None) -> str:
    """Where an entry ends up: a wheel's ``<data_dir>/purelib/x`` and ``platlib/x``
    install to ``x``; its other data schemes install elsewhere."""
    path = name.rstrip("/")
    if data_dir is not None:
        head, _, rest = path.partition("/")
        if head == data_dir:
            scheme, _, inner = rest.partition("/")
            return inner if scheme in LIB_SCHEMES else f"<{scheme}>/{inner}"
    return path


def entry_problems(label: str, names: list[str], data_dir: str | None) -> list[str]:
    """Report entry names that are not plain, and entries that write the same file.

    Together with the link check for source archives and the zip-name and nested
    ``.dist-info`` checks for wheels, this makes a lookup by exact name find the only
    entry an unpacker or installer writes to that file.
    """
    odd = [name for name in names if not plain_entry(name)]
    if odd:
        return [f"{label}: entries {odd[:5]} are not plain relative paths"]
    groups: dict[str, list[str]] = {}
    for name in names:
        target = _target(name, data_dir)
        if target:
            groups.setdefault(_fold(target), []).append(name)
    return [
        f"{label}: entries {same} write the same file on some systems"
        for same in groups.values()
        if len(same) > 1
    ]


def check_wheel(path: Path, member: Member, license_bytes: bytes) -> list[str]:
    """Check a wheel's metadata and its bundled license file."""
    label = path.name
    parts = path.name[: -len(WHEEL_SUFFIX)].split("-")
    if len(parts) not in (5, 6):
        return [f"{label}: not a wheel file name (name-version[-build]-python-abi-platform)"]
    stem = f"{parts[0]}-{parts[1]}"
    dist_info = f"{stem}.dist-info"
    metadata_name = f"{dist_info}/METADATA"
    license_name = f"{dist_info}/licenses/{LICENSE_FILE}"
    contents: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(path) as wheel:
            infos = wheel.infolist()
            names = [info.filename for info in infos]
            problems = zip_name_problems(label, infos) or entry_problems(
                label, names, f"{stem}.data"
            )
            if problems:
                return problems
            # pip installs every top-level "*.data" folder, and its "data" scheme can point
            # into site-packages, so only a top-level .dist-info folder is allowed.
            nested = [
                name
                for name in names
                if any(
                    _fold(part).endswith(".dist-info") for part in name.rstrip("/").split("/")[1:]
                )
            ]
            if nested:
                return [f"{label}: entries {nested[:5]} put a .dist-info folder below the top"]
            tops = {_target(name, f"{stem}.data").split("/", 1)[0] for name in names}
            folders = sorted(top for top in tops if top.endswith(".dist-info"))
            if folders != [dist_info]:
                return [f"{label}: expected only the {dist_info} folder, found {folders}"]
            # A folder entry ends with "/", so a lookup by exact name never finds one.
            by_name = {info.filename: info for info in infos}
            for name in (metadata_name, license_name):
                info = by_name.get(name)
                if info is None:
                    problems.append(f"{label}: no regular file {name}")
                else:
                    contents[name] = wheel.read(info)
    except READABLE_ERRORS as error:
        return [f"{label}: cannot read the wheel: {error}"]
    return problems + _content_problems(
        label, contents, metadata_name, license_name, member, license_bytes
    )


def check_sdist(path: Path, member: Member, license_bytes: bytes) -> list[str]:
    """Check a source archive's metadata and its license file."""
    label = path.name
    prefix = path.name[: -len(SDIST_SUFFIX)]
    metadata_name = f"{prefix}/PKG-INFO"
    license_name = f"{prefix}/{LICENSE_FILE}"
    contents: dict[str, bytes] = {}
    try:
        with tarfile.open(path, "r:gz") as sdist:
            members = sdist.getmembers()
            # A link can make another entry write to the license file (a link to a folder,
            # then a file below it), so only regular files and folders are allowed.
            special = [info.name for info in members if not (info.isfile() or info.isdir())]
            if special:
                return [f"{label}: entries {special[:5]} are links or special files"]
            problems = entry_problems(label, [info.name for info in members], None)
            if problems:
                return problems
            by_name = {info.name: info for info in members}
            for name in (metadata_name, license_name):
                info = by_name.get(name)
                handle = sdist.extractfile(info) if info is not None and info.isfile() else None
                if handle is None:
                    problems.append(f"{label}: no regular file {name}")
                    continue
                with handle:
                    contents[name] = handle.read()
    except READABLE_ERRORS as error:
        return [f"{label}: cannot read the source archive: {error}"]
    return problems + _content_problems(
        label, contents, metadata_name, license_name, member, license_bytes
    )


def _content_problems(
    label: str,
    contents: dict[str, bytes],
    metadata_name: str,
    license_name: str,
    member: Member,
    license_bytes: bytes,
) -> list[str]:
    problems: list[str] = []
    metadata = contents.get(metadata_name)
    if metadata is not None:
        try:
            problems.extend(check_metadata(label, _headers(metadata), member))
        except UnicodeDecodeError as error:
            problems.append(f"{label}: {metadata_name} is not UTF-8: {error}")
    bundled = contents.get(license_name)
    if bundled is not None and bundled != license_bytes:
        problems.append(f"{label}: {license_name} differs from the root {LICENSE_FILE}")
    return problems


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
