# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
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
``License-File: LICENSE`` entry, no white space at either end of these values beyond the
spaces and tabs after the colon, which every reader drops (readers keep the rest), a
header block that every reader reads the same way (one line per header, no continuation
lines, no ``=?`` as RFC 2047 encoded words start, no control character but tab), and a
``LICENSE`` file (``<name>-<version>.dist-info/licenses/LICENSE`` in the wheel, where
the ``.dist-info`` folder must be the one the wheel's file name names and the only one,
case and trailing dots or spaces ignored, and ``<name>-<version>/LICENSE`` in the source
archive, where it must be a regular file, not a link) whose bytes equal the root
``LICENSE``. Every entry name must be a plain relative path in printable ASCII, at most
512 characters long with no part over 255 (no common file system takes a longer part),
with no leading ``/``, no part that is empty or made only of dots and spaces, which
Windows drops, no backslash, no character Windows forbids in names, no ``;``, which
unzip takes as the start of a VMS version suffix, no ``~`` before a digit as in 8.3
short names; no file may stand where another entry needs a folder, and no two entries
may write the same file on a common file system (case and trailing dots or spaces
ignored, a wheel's ``.data/purelib`` and ``.data/platlib`` files mapped to where they
install). A source archive may hold only regular files and folders, no links or special
files, and every entry must lie below its ``<name>-<version>/`` folder (pip and uv build
from the archive's root otherwise). A wheel may hold no ``.dist-info`` folder below the
top level (pip installs every top-level ``*.data`` folder, and its ``data`` scheme can
point into site-packages), no ``.egg-info`` or ``.egg`` folder or file and no
``.egg-link`` or ``.pth`` file at any level (importlib.metadata and pip take a
``.dist-info``, ``.egg-info`` or ``.egg`` entry, in any letter case, as an installed
distribution, and follow an ``.egg-link`` or ``.pth`` file to one), and no entry whose
name zip readers take differently (a zip Unicode Path field, or a name Python's reader
changes, such as one cut at a NUL byte). Both kinds of archive must also be laid out
exactly as Python's zipfile and tarfile write them (hatchling uses both), so that
readers which parse them another way see the same entries: a wheel holds only its
entries, none encrypted, each with no extra fields and no flag bits, marked as a plain
file or folder, with the version (2.0) and disk (0) fields Python writes, its local
header matching the central directory and its data holding exactly its listed size and
checksum, then the central directory, each record with the entry's name and no extra
field or comment, and one end record with no comment and no zip64 records; a source
archive is one gzip member holding only POSIX ustar members that follow each other, each
a regular file or folder with the type flag Python writes, with at most one pax header
that holds only records Python writes for files and folders (a path only as the member's
name, numbers and names spelled as Python writes them, user and group names of at most
255 bytes) and only NUL bytes after them in its last block, each header giving its size
(zero for folders), checksum, mode, owner, time and device fields as Python writes them,
its name, user name, group name and name prefix with nothing after the first NUL byte,
no link name, and only NUL bytes in its last 12 bytes, no file named with a trailing
``/``, then only zero blocks, at most one record and two blocks of them. With all that,
the entry found by its exact name is the one an unpacker or installer writes to that
file. Other files in the folder, such as the ``.gitignore`` that uv writes there, are
ignored; a wheel or source archive that belongs to no member is reported. The archives
are read, never extracted.

The exit status is 1 when any check fails, 2 when the folder, the root ``LICENSE`` or
the workspace configuration cannot be read, and 0 otherwise.
"""

from __future__ import annotations

import argparse
import bisect
import gzip
import io
import re
import stat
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
# The metadata fields the check reads (any legacy License field is refused outright).
READ_FIELDS = ("Metadata-Version", "Name", "License-Expression", "Classifier", "License-File")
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
    struct.error,
    # Python's tarfile raises these on hostile pax records, sizes and long header chains
    # (OverflowError on Python 3.11 for an extension header with a huge base-256 size).
    ValueError,
    RecursionError,
    OverflowError,
)
LIB_SCHEMES = ("purelib", "platlib")
# importlib.metadata, and with it pip, takes every folder or file in site-packages whose
# name ends in .dist-info or .egg-info, in any letter case, as an installed distribution;
# uv lists .egg-info ones too. pip and uv install such an entry of a wheel like any other
# file.
DIST_INFO_SUFFIX = ".dist-info"
# pip up to 24.x (through pkg_resources) also lists every "*.egg" folder or zip file in
# site-packages by the EGG-INFO/PKG-INFO inside it, and importlib.metadata reads one that
# is on sys.path; an .egg-link file (pip) or a .pth file (site, then importlib.metadata)
# makes them read another folder or zip file, also one shipped in the wheel.
OTHER_DIST_SUFFIXES = (".egg-info", ".egg", ".egg-link", ".pth")
# No file system in common use takes a longer name part (NAME_MAX), and macOS takes no
# longer path than 1024 bytes, the unpack folder included; pip, uv and Python's own
# unpacking stop at such an entry. Real names are far shorter.
MAX_PART = 255
MAX_NAME = 512
UNICODE_PATH_FIELD = 0x7075
DATA_DESCRIPTOR_FLAG = 0x08
ENCRYPTED_FLAGS = 0x41  # traditional (bit 0) and strong (bit 6) encryption
END_OF_CENTRAL_DIRECTORY = struct.Struct("<4s4H2LH")
LOCAL_HEADER = struct.Struct("<4s5H3L2H")
CENTRAL_HEADER = struct.Struct("<4s6H3L5H2L")
POSIX_MAGIC = b"ustar\x0000"
# Python's tarfile writes two zero blocks and pads to a full record; allow no more.
TAR_TAIL_LIMIT = tarfile.RECORDSIZE + 2 * tarfile.BLOCKSIZE
TAR_ENTRY_TYPES = (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE)
# The pax records Python's tarfile writes for regular files and folders (long or non-ASCII
# names, large or fractional numbers). It also writes "size" past 8 GiB, which the size
# rule refuses, and "linkpath" for links, which are refused; GNU tar and uv read a pax size
# where Python does not (on a folder, or with a NUL after the digits).
PAX_KEYS = ("path", "mtime", "uid", "gid", "uname", "gname")
PAX_RECORD = re.compile(rb"([1-9][0-9]{0,8}) ([^=\n]+)=")
# The values Python's tarfile writes for them: decimal numbers (a fraction only for mtime)
# and names without control characters. Go's reader and uv refuse the archive for other
# spellings (uid=abc, a NUL in uname), and GNU tar reports an error.
PAX_VALUES = {
    "uid": re.compile(rb"[0-9]{1,10}"),
    "gid": re.compile(rb"[0-9]{1,10}"),
    "mtime": re.compile(rb"[0-9]{1,11}(\.[0-9]{1,9})?"),
    "uname": re.compile(rb"[^\x00-\x1f\x7f]{0,255}"),
    "gname": re.compile(rb"[^\x00-\x1f\x7f]{0,255}"),
}
ZIP64_LOCATOR = b"PK\x06\x07"
ZIP64_LOCATOR_SIZE = 20
# A character that some file system or unpacker drops, maps or treats specially: anything
# outside printable ASCII (control, zero-width and other non-ASCII characters), the
# characters Windows forbids in names (":" also opens an NTFS stream), ";" (Info-ZIP unzip
# drops it and any digits after it as a VMS version suffix), and "~" followed by a digit,
# the pattern of Windows 8.3 short names.
UNSAFE_NAME = re.compile(r'[^\x20-\x7e]|[\\:;*?"<>|]|~[0-9]')
# A metadata header line as every reader takes it: a field name of printable ASCII other
# than ":", then ":". No continuation lines: uv's reader joins a folded value with a space
# where Python's parser keeps the line break.
HEADER_LINE = re.compile(r"[!-9;-~]+:")
# The MS-DOS folder attribute, which Python's zipfile sets on folder entries.
MSDOS_FOLDER = 0x10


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


def header_block_problem(data: bytes) -> bool:
    """Whether some reader could read the metadata's header block differently from
    Python's email parser, which also ends a line at a bare CR and ends the block at the
    first line that is no header, where uv reads on, and which keeps folded values and RFC
    2047 encoded words as written, where uv joins and decodes them. The block up to the
    first empty line must hold no control character other than tab and no "=?" (the start
    of an encoded word), and every line must be a header of its own."""
    head = data.decode("utf-8").split("\n\n", 1)[0].removesuffix("\n")
    return (
        re.search(r"[\x00-\x08\x0b-\x1f\x7f]", head) is not None
        or "=?" in head
        or any(HEADER_LINE.match(line) is None for line in head.split("\n"))
    )


def _version_tuple(text: str) -> tuple[int, ...] | None:
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){0,3}", text):
        return None
    return tuple(int(part) for part in text.split("."))


def _values(metadata: Message, field: str) -> list[str]:
    return [str(value).strip() for value in metadata.get_all(field) or []]


def _cut(text: str) -> str:
    """A name or value as a FAIL line shows it: at most 80 characters."""
    return text if len(text) <= 80 else text[:77] + "..."


def _shown(texts: list[str]) -> list[str]:
    """At most five names or values for a FAIL line, each cut to 80 characters."""
    return [_cut(text) for text in texts[:5]]


def check_metadata(label: str, metadata: Message, member: Member) -> list[str]:
    """Check one archive's core metadata against the member's declaration.

    The expression must be the only license statement: PEP 639 deprecates license
    classifiers and the ``License`` field once ``License-Expression`` is used.
    """
    problems: list[str] = []
    # Python's email parser drops only the spaces and tabs after the colon; pip, uv,
    # packaging and importlib.metadata keep the rest, so "LICENSE " names another file.
    padded = [
        f"{field}: {value}"
        for field in READ_FIELDS
        for value in map(str, metadata.get_all(field) or [])
        if value != value.strip()
    ]
    if padded:
        problems.append(
            f"{label}: values {_shown(padded)} begin or end with white space,"
            " which readers keep or drop differently"
        )
    for field in ("Metadata-Version", "Name"):
        if len(_values(metadata, field)) != 1:
            problems.append(
                f"{label}: expected one {field}, found {_shown(_values(metadata, field))}"
            )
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
        problems.append(f"{label}: Name {_cut(name)!r} is not {member.name!r}")
    expressions = _values(metadata, "License-Expression")
    if [e.casefold() for e in expressions] != [member.license.casefold()]:
        problems.append(
            f"{label}: License-Expression {_shown(expressions)} is not [{member.license!r}]"
        )
    legacy = _values(metadata, "License")
    if legacy:
        problems.append(f"{label}: legacy License field {_shown(legacy)} beside the expression")
    classifiers = [c for c in _values(metadata, "Classifier") if c.startswith("License ::")]
    if classifiers:
        problems.append(f"{label}: license classifier {_shown(classifiers)} beside the expression")
    files = _values(metadata, "License-File")
    if LICENSE_FILE not in files:
        problems.append(f"{label}: no License-File: {LICENSE_FILE} entry (found {_shown(files)})")
    return problems


def plain_entry(name: str) -> bool:
    """Whether an archive entry name is a plain relative path that every unpacker places
    the same way: ``/``-separated printable ASCII, with no leading ``/``, no part that
    is empty or made only of dots and spaces (a directory entry may end with one ``/``),
    no part over 255 characters and no path over 512, and no character that
    ``UNSAFE_NAME`` matches, such as a backslash or a colon."""
    path = name[:-1] if name.endswith("/") else name
    parts = path.split("/")
    return (
        bool(path)
        and len(path) <= MAX_NAME
        and all(len(part) <= MAX_PART for part in parts)
        and not UNSAFE_NAME.search(path)
        # Windows drops trailing dots and spaces, so a part made only of them vanishes.
        and all(part.rstrip(". ") for part in parts)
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
            f"{label}: entries {_shown(unicode_path)} carry a zip Unicode Path field (0x7075),"
            " which some readers apply and others ignore"
        ]
    renamed = [info.orig_filename for info in infos if info.orig_filename != info.filename]
    if renamed:
        return [f"{label}: entries {_shown(renamed)!r} are named differently by some readers"]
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
    """Report entry names that are not plain, files that stand where another entry needs
    a folder, and entries that write the same file.

    Together with the link check for source archives and the zip-name and nested
    ``.dist-info`` checks for wheels, this makes a lookup by exact name find the only
    entry an unpacker or installer writes to that file.
    """
    odd = [name for name in names if not plain_entry(name)]
    if odd:
        return [f"{label}: entries {_shown(odd)} are not plain relative paths"]
    # unzip and GNU tar cannot make a folder where a file of that name stands, so they
    # leave out the entries below it; pip and uv refuse the archive. Folder entries end
    # in "/".
    paths = sorted(
        {_fold(path) for name in names for path in (name.rstrip("/"), _target(name, data_dir))}
    )
    blocking = [
        name
        for name in names
        if not name.endswith("/")
        and any(
            (at := bisect.bisect_left(paths, path + "/")) < len(paths)
            and paths[at].startswith(path + "/")
            for path in {_fold(name), _fold(_target(name, data_dir))}
        )
    ]
    if blocking:
        return [f"{label}: files {_shown(blocking)} stand where other entries need a folder"]
    groups: dict[str, list[str]] = {}
    for name in names:
        target = _target(name, data_dir)
        if target:
            groups.setdefault(_fold(target), []).append(name)
    return [
        f"{label}: entries {_shown(same)} write the same file on some systems"
        for same in groups.values()
        if len(same) > 1
    ]


def zip_layout_problems(label: str, path: Path, infos: list[zipfile.ZipInfo]) -> list[str]:
    """Report anything a streaming zip reader, which reads the local headers in order
    and not the central directory, could see differently: bytes before, between or after
    the entries (such as a local entry the central directory leaves out, or an archive
    comment that could hide a second end record), a local header whose name, sizes,
    checksum or method differ from the central directory, an extra field (such as a
    Unicode Path field, or a Unix field that makes the entry a link), an entry marked as
    a link, a volume label or anything but a plain file or folder, a version or disk
    field Python does not write (unzip skips an entry that needs a later version), a
    data descriptor, an encrypted entry (which Python's zipfile refuses to read), entry
    data longer than its listed size (Python stops at that size, unzip does not), a
    central directory record whose name, extra field or comment runs past the directory
    (Python takes it short, unzip and Go read on), or a zip64 end record (which Python
    prefers and other readers skip). The archive must be exactly the entries, the
    central directory and one end record, as Python's zipfile writes it."""
    with path.open("rb") as handle:
        end = handle.seek(0, io.SEEK_END) - END_OF_CENTRAL_DIRECTORY.size
        handle.seek(max(end, 0))
        record = END_OF_CENTRAL_DIRECTORY.unpack(handle.read(END_OF_CENTRAL_DIRECTORY.size))
        signature, disk, start_disk, disk_entries, entries, size, start, comment = record
        # Python's zipfile prefers a zip64 end record whenever its locator is there; unzip
        # and Go's reader use the plain end record while its fields are not full.
        handle.seek(max(end - ZIP64_LOCATOR_SIZE, 0))
        locator = handle.read(len(ZIP64_LOCATOR))
        if (
            signature != b"PK\x05\x06"
            or locator == ZIP64_LOCATOR
            or comment
            or (disk, start_disk) != (0, 0)
            or disk_entries != entries
            or entries != len(infos)
            or start + size != end
        ):
            return [f"{label}: the zip does not end with one plain end-of-central-directory record"]
        position = 0
        for info in sorted(infos, key=lambda info: info.header_offset):
            if info.header_offset != position:
                return [f"{label}: bytes at {position} that only a streaming zip reader reads"]
            handle.seek(position)
            fields = LOCAL_HEADER.unpack(handle.read(LOCAL_HEADER.size))
            (
                signature,
                version,
                flags,
                method,
                _,
                _,
                crc,
                compressed,
                plain,
                name_size,
                extra_size,
            ) = fields
            name = handle.read(name_size)
            extra = handle.read(extra_size)
            if (flags | info.flag_bits) & ENCRYPTED_FLAGS:
                return [f"{label}: entry {_cut(info.orig_filename)!r} is encrypted"]
            if (
                signature != b"PK\x03\x04"
                or (flags | info.flag_bits) & DATA_DESCRIPTOR_FLAG
                or name != info.orig_filename.encode("ascii")
                or (method, crc, compressed, plain)
                != (info.compress_type, info.CRC, info.compress_size, info.file_size)
            ):
                return [
                    f"{label}: the local header of {_cut(info.orig_filename)!r} does not match"
                    " the central directory"
                ]
            # Python's zipfile writes no flag bits for an entry with an ASCII name, and
            # refuses to read one marked as compressed patched data (bit 5), as pip and
            # uv do; unzip warns when the local and central flags differ.
            if flags or info.flag_bits:
                return [
                    f"{label}: entry {_cut(info.orig_filename)!r} has flag bits that"
                    " Python's zipfile does not write"
                ]
            # unzip makes a link from a Unix link mode, also from one in an extra field,
            # and skips an entry marked as an MS-DOS volume label; Python's zipfile writes
            # no extra fields, and no file type or a regular file (a folder for a folder).
            folder = info.orig_filename.endswith("/")
            if (
                extra
                or info.extra
                or stat.S_IFMT(info.external_attr >> 16)
                not in (0, stat.S_IFDIR if folder else stat.S_IFREG)
                or info.external_attr & 0xFFFF & ~(MSDOS_FOLDER if folder else 0)
            ):
                return [
                    f"{label}: entry {_cut(info.orig_filename)!r} has extra fields or is not"
                    " marked as a plain file or folder"
                ]
            # unzip skips an entry that needs a later version than it handles (exit 81);
            # Python's zipfile writes version 2.0 and disk 0.
            if (version, info.extract_version, info.reserved, info.volume) != (20, 20, 0, 0):
                return [
                    f"{label}: entry {_cut(info.orig_filename)!r} has version and disk fields"
                    " that Python's zipfile does not write"
                ]
            position += LOCAL_HEADER.size + name_size + extra_size + info.compress_size
            # Python's zipfile stops at file_size bytes; unzip and others write all the data.
            if not _zip_data_matches(handle.read(info.compress_size), info):
                return [
                    f"{label}: the data of {_cut(info.orig_filename)!r} does not hold exactly"
                    " its listed size and checksum"
                ]
        if position != start:
            return [f"{label}: bytes at {position} that only a streaming zip reader reads"]
        # Python's zipfile reads the directory from a buffer of its listed size and takes
        # a short last name, extra field or comment silently; unzip and Go read on into
        # the end record and so name the last entry differently.
        # Every other record must fit, or Python's own walk of the directory fails. Names
        # are printable ASCII by now, so characters and bytes count alike.
        handle.seek(start)
        directory = handle.read(size)
        at = 0
        for info in infos:
            lengths = CENTRAL_HEADER.unpack_from(directory, at)[10:13]
            if lengths != (len(info.orig_filename), 0, 0):
                return [
                    f"{label}: the central directory record of {_cut(info.orig_filename)!r}"
                    " has a name, extra field or comment length that Python's zipfile"
                    " does not write"
                ]
            at += CENTRAL_HEADER.size + lengths[0]
    return []


def _zip_data_matches(data: bytes, info: zipfile.ZipInfo) -> bool:
    """Whether an entry's stored bytes are exactly one stored or deflated stream of
    file_size bytes with the listed checksum, as Python's zipfile writes them."""
    if info.compress_type == zipfile.ZIP_STORED:
        plain = data
    elif info.compress_type == zipfile.ZIP_DEFLATED:
        inflater = zlib.decompressobj(-zlib.MAX_WBITS)
        plain = inflater.decompress(data, info.file_size + 1)
        if not inflater.eof or inflater.unconsumed_tail or inflater.unused_data:
            return False
    else:
        return False
    return len(plain) == info.file_size and zlib.crc32(plain) == info.CRC


def _tar_block(raw: gzip.GzipFile, offset: int) -> bytes:
    raw.seek(offset)
    block = raw.read(tarfile.BLOCKSIZE)
    if len(block) != tarfile.BLOCKSIZE:
        raise EOFError(f"no tar header at {offset}")
    return block


def _python_checksum(header: bytes) -> bool:
    """Whether a tar header's checksum field is written as Python's tarfile writes it: six
    octal digits of the unsigned sum, a NUL and a space. Python also reads a sign, an
    underscore or base-256 there, where GNU tar skips the header and reads on in the data
    after it, which can hold another header."""
    total = 256 + sum(header[:148]) + sum(header[156:])
    return header[148:156] == b"%06o\0 " % total


def _python_numbers(header: bytes) -> bool:
    """Whether a tar header's mode, uid, gid, mtime and device fields are written as
    Python's tarfile writes them: octal digits and a NUL (the device fields may also be
    all NUL). Python also reads a sign, an underscore or spaces there, where Go's reader
    refuses the archive and GNU tar reports an error."""
    return (
        re.fullmatch(rb"([0-7]{7}\0){3}", header[100:124]) is not None
        and re.fullmatch(rb"[0-7]{11}\0", header[136:148]) is not None
        and re.fullmatch(rb"(\0{8}|[0-7]{7}\0){2}", header[329:345]) is not None
    )


def _python_text(header: bytes) -> bool:
    """Whether a tar header's text fields and unused bytes are written as Python's tarfile
    writes them: name, user name, group name and name prefix as text padded with NUL bytes
    (nothing after the first NUL), no link name, and NUL bytes in the last 12 bytes. Python
    ignores what follows a NUL, where Go's reader takes "tar\\0" at the end as the star
    format and GNU tar digits at the end of the prefix area as star time stamps, and both
    then refuse or report other bytes there."""
    return (
        all(
            b"\0" not in field.rstrip(b"\0")
            for field in (header[0:100], header[265:297], header[297:329], header[345:500])
        )
        and not header[157:257].strip(b"\0")
        and not header[500:512].strip(b"\0")
    )


def _single_gzip_member(path: Path) -> bool:
    """Whether the file is exactly one gzip member, with nothing after it. Python's gzip
    reads every member of a stream; uv's reader stops after the first."""
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    with path.open("rb") as handle:
        while not inflater.eof and (chunk := handle.read(1 << 16)):
            while chunk and not inflater.eof:
                inflater.decompress(chunk, 1 << 20)
                chunk = inflater.unconsumed_tail
        return inflater.eof and not inflater.unused_data and not handle.read(1)


def _pax_records(data: bytes) -> list[tuple[str, bytes]] | None:
    """The keys and values of a pax header's records ("<length> <key>=<value>\\n"), or None
    when the records do not parse."""
    records: list[tuple[str, bytes]] = []
    position = 0
    while position < len(data):
        match = PAX_RECORD.match(data, position)
        end = position + int(match.group(1)) if match else 0
        if match is None or end > len(data) or data[end - 1 : end] != b"\n":
            return None
        key = match.group(2).decode("ascii", "replace")
        records.append((key, data[match.end() : end - 1]))
        position = end
    return records


def tar_layout_problems(label: str, path: Path, members: list[tarfile.TarInfo]) -> list[str]:
    """Report anything GNU tar or uv could read differently from Python's tarfile. The
    archive must be one gzip member holding members that follow each other from the
    start, each a POSIX ustar header of a regular file or folder (type flag "0" or "5")
    whose size, checksum, mode, owner, time and device fields read the same in every
    reader (11 octal digits and a NUL, 0 for a folder; six octal digits, a NUL and a
    space; octal digits and a NUL), whose text fields hold nothing after the first NUL
    byte and no link name, and whose last 12 bytes are NUL, with at most one pax header
    before it that holds only records Python's tarfile writes for files and folders,
    each once, a path only as the member's name (a folder's may end in "/"), numbers in
    decimal and names of at most 255 bytes without control characters, and only NUL
    bytes after them in the header's last block, where Python reads on; then only zero
    blocks, at most one record and two blocks of them. Python stops at a damaged header
    or a zero block where GNU tar can read on, the two take different names when a GNU
    long name and a pax path name one member, only Python reads a name prefix in a
    GNU-format header, readers parse odd size and checksum fields differently (Go and uv
    also refuse odd number fields and pax values), uv reads type flag NUL with a name
    ending in "/" as a file, GNU tar and uv skip a folder's size (also a pax size) where
    Python does not, and Python strips the "/" from the end of a pax path that makes GNU
    tar write a folder."""
    if not _single_gzip_member(path):
        return [f"{label}: the gzip stream is not exactly one gzip member"]
    block = tarfile.BLOCKSIZE
    with gzip.open(path, "rb") as raw:
        position = 0
        for info in members:
            if info.offset != position:
                return [
                    f"{label}: bytes at {position} before {_cut(info.name)!r}"
                    " that some unpackers read"
                ]
            kinds: list[bytes] = []
            paths: list[bytes] = []
            chain = info.offset
            while chain < info.offset_data - block:
                header = _tar_block(raw, chain)
                size = header[124:136]
                if (
                    header[257:265] != POSIX_MAGIC
                    or not re.fullmatch(rb"[0-7]{11}\0", size)
                    or not _python_checksum(header)
                    or not _python_numbers(header)
                    or not _python_text(header)
                ):
                    return [f"{label}: a header of {_cut(info.name)!r} is not a POSIX ustar header"]
                kinds.append(header[156:157])
                if header[156:157] == tarfile.XHDTYPE:
                    # Python's tarfile parses records up to a NUL in the whole last block;
                    # GNU tar and uv read only the size the header gives.
                    length = int(size[:11], 8)
                    padded = raw.read(-(-length // block) * block)
                    records = _pax_records(padded[:length])
                    keys = [key for key, _ in records or []]
                    if (
                        records is None
                        or padded[length:].strip(b"\0")
                        or len(set(keys)) != len(keys)
                        or set(keys) - set(PAX_KEYS)
                        or any(
                            key in PAX_VALUES and not PAX_VALUES[key].fullmatch(value)
                            for key, value in records
                        )
                    ):
                        return [
                            f"{label}: {_cut(info.name)!r} has pax records {_shown(keys)}"
                            " that Python's tarfile does not write"
                        ]
                    paths += [value for key, value in records if key == "path"]
                chain += block + -(-int(size[:11], 8) // block) * block
            if chain != info.offset_data - block:
                return [f"{label}: a header of {_cut(info.name)!r} is not a POSIX ustar header"]
            own = _tar_block(raw, chain)
            if (
                own[257:265] != POSIX_MAGIC
                or not _python_checksum(own)
                or not _python_numbers(own)
                or not _python_text(own)
            ):
                return [f"{label}: a header of {_cut(info.name)!r} is not a POSIX ustar header"]
            if kinds not in ([], [tarfile.XHDTYPE]):
                return [
                    f"{label}: {_cut(info.name)!r} has extension headers {kinds[:5]}"
                    " that unpackers read apart"
                ]
            # Python strips "/" from the end of a pax path, where GNU tar makes a folder.
            name = info.name.encode("utf-8", "surrogateescape")
            if any(path not in (name, name + b"/" * info.isdir()) for path in paths):
                return [
                    f"{label}: the pax path of {_cut(info.name)!r} is not its name"
                    " as Python's tarfile writes it"
                ]
            data_size = info.size if info.isfile() else 0
            if own[124:136] != b"%011o\0" % data_size:
                return [
                    f"{label}: the header of {_cut(info.name)!r} does not give its size"
                    " as Python's tarfile writes it"
                ]
            # Python and GNU tar read type flag NUL with a name ending in "/" as a folder,
            # uv as a file.
            if own[156:157] not in (tarfile.REGTYPE, tarfile.DIRTYPE):
                return [
                    f"{label}: the header of {_cut(info.name)!r} has a type flag"
                    " that Python's tarfile does not write"
                ]
            position = info.offset_data + -(-data_size // block) * block
        raw.seek(position)
        tail = raw.read(TAR_TAIL_LIMIT + 1)
        if len(tail) > TAR_TAIL_LIMIT or tail.strip(b"\0"):
            return [
                f"{label}: data after the end of the archive at {position} that some unpackers read"
            ]
    return []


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
                    _fold(part).endswith(DIST_INFO_SUFFIX)
                    for part in name.rstrip("/").split("/")[1:]
                )
            ]
            if nested:
                return [f"{label}: entries {_shown(nested)} put a .dist-info folder below the top"]
            eggs = [
                name
                for name in names
                if any(
                    _fold(part).endswith(OTHER_DIST_SUFFIXES)
                    for part in name.rstrip("/").split("/")
                )
            ]
            if eggs:
                return [
                    f"{label}: entries {_shown(eggs)} are or sit in an .egg-info folder or file,"
                    " an .egg folder or file, or are .egg-link or .pth files, which readers of"
                    " installed metadata take as, or follow to, another distribution"
                ]
            problems = zip_layout_problems(label, path, infos)
            if problems:
                return problems
            tops = {_target(name, f"{stem}.data").split("/", 1)[0] for name in names}
            # Case and trailing dots or spaces are ignored, as by those readers and Windows.
            folders = sorted(top for top in tops if _fold(top).endswith(DIST_INFO_SUFFIX))
            if folders != [dist_info]:
                return [f"{label}: expected only the {dist_info} folder, found {_shown(folders)}"]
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
            special = [info.name for info in members if info.type not in TAR_ENTRY_TYPES]
            if special:
                return [f"{label}: entries {_shown(special)} are links or special files"]
            slashed = [info.name for info in members if info.isfile() and info.name.endswith("/")]
            if slashed:
                return [f"{label}: entries {_shown(slashed)} are files whose names end in /"]
            problems = tar_layout_problems(label, path, members)
            if problems:
                return problems
            # tarfile strips the "/" from folder names; entry_problems tells folders by it.
            names = [info.name + "/" * info.isdir() for info in members]
            problems = entry_problems(label, names, None)
            if problems:
                return problems
            # pip keeps the archive's root as the build root when the entries do not share
            # one top folder, and builds from a pyproject.toml there; uv does the same or
            # refuses the archive.
            outside = [name for name in names if not name.startswith(f"{prefix}/")]
            if outside:
                return [f"{label}: entries {_shown(outside)} are outside the {prefix} folder"]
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
            if header_block_problem(metadata):
                problems.append(
                    f"{label}: {metadata_name} has header lines that not every reader"
                    " takes the same way"
                )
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
