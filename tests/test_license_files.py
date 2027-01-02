# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
"""Every package carries the unmodified AGPL text and declares the same SPDX license.

PEP 639 forbids ``license-files`` outside a package folder, so each workspace member
keeps a copy of the root ``LICENSE`` for its wheel and source archive (README, License).
Hatchling does not fail when a listed license file is missing, so these tests guard the
source tree against a missing or drifting copy, and ``scripts/check_dist_license.py``
checks the built wheels and source archives in CI's ``wheels`` job. Every tracked Python file
also starts with the license header, so a file copied on its own still shows its terms.
"""

import hashlib
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LICENSE_EXPRESSION = "AGPL-3.0-only"
# The tag name is split so that license scanners do not read this template as a tag.
FILE_HEADER = f"""\
# {"SPDX-License"}-Identifier: {LICENSE_EXPRESSION}
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
"""
# sha256 of https://www.gnu.org/licenses/agpl-3.0.txt (LF line endings), fetched 2026-11-20.
AGPL_3_SHA256 = "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"
# hatchling 1.27 is the first release whose default core metadata (2.4) writes
# License-Expression and License-File; 1.26 writes them only when asked to.
HATCHLING_FLOOR = "hatchling>=1.27"


def _pyproject(folder: Path) -> dict[str, object]:
    return tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))


def _workspace_members() -> list[str]:
    tool = _pyproject(ROOT)["tool"]
    assert isinstance(tool, dict)
    members = tool["uv"]["workspace"]["members"]
    assert isinstance(members, list) and members
    assert all(isinstance(member, str) for member in members)
    return members


MEMBERS = _workspace_members()


def _project_table(folder: Path) -> dict[str, object]:
    project = _pyproject(folder)["project"]
    assert isinstance(project, dict)
    return project


def test_root_license_is_the_unmodified_agpl_v3() -> None:
    # read_text normalizes CRLF, so a Windows checkout with autocrlf passes too.
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == AGPL_3_SHA256


@pytest.mark.parametrize("member", MEMBERS)
def test_member_license_copy_matches_root(member: str) -> None:
    assert (ROOT / member / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()


@pytest.mark.parametrize("folder", [".", *MEMBERS])
def test_pyproject_declares_the_license(folder: str) -> None:
    project = _project_table(ROOT / folder)
    assert project["license"] == LICENSE_EXPRESSION
    assert project["license-files"] == ["LICENSE"]


@pytest.mark.parametrize("member", MEMBERS)
def test_member_build_backend_supports_license_expressions(member: str) -> None:
    build_system = _pyproject(ROOT / member)["build-system"]
    assert isinstance(build_system, dict)
    assert build_system["requires"] == [HATCHLING_FLOOR]


# The README is the only place that states the proxy and the section 7(b) term, and an accepted
# later version cannot be taken back, so a change to one of these texts must be made here on
# purpose too.
LATER_VERSIONS = (
    "- **Later versions.** sasasqt, the person who owned the GitHub account of that name "
    "when this rule was added ([#88](https://github.com/sasasqt/invest/pull/88)), is the "
    "proxy who decides which future versions of the GNU Affero General Public License can be "
    "used for invest (section 14 of the license). A later version may be used once sasasqt "
    "has publicly accepted it in this section on the `main` branch of "
    "<https://github.com/sasasqt/invest>; an acceptance is permanent. None has been accepted "
    'yet. Copies whose own notice says "version 3 of the License, or (at your option) any '
    'later version", such as those from `main` between 2026-12-11 '
    "([#72](https://github.com/sasasqt/invest/pull/72)) and this rule, keep that choice for "
    "whoever uses them."
)
VERSION_HISTORY = (
    " Added in [#72](https://github.com/sasasqt/invest/pull/72) as version 3 "
    '"or any later version"; the archive check and the section 6 summary came from '
    "[#81](https://github.com/sasasqt/invest/pull/81); version 3 with a proxy for later "
    "versions, the file headers and the section 7(b) term came from "
    "[#88](https://github.com/sasasqt/invest/pull/88).\n"
)
README_TERMS = (
    "under the terms of the GNU Affero General Public License as published by the Free Software "
    f"Foundation, version 3 of the License (SPDX: `{LICENSE_EXPRESSION}`). It is distributed",
    "Additional term under section 7(b) of the license: whoever conveys a file that carries the "
    '"AI-assisted work" line, changed or not, must keep that line in it.',
)


def _readme_license_section() -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    return readme.split("\n## License\n", 1)[1].split("\n## ", 1)[0]


@pytest.mark.parametrize("term", README_TERMS)
def test_readme_license_section_states_the_term(term: str) -> None:
    assert term in _readme_license_section()


def test_readme_says_nothing_else_about_later_versions() -> None:
    rest = _readme_license_section() + "\n"
    for text in (f"{LATER_VERSIONS}\n", VERSION_HISTORY):
        assert rest.count(text) == 1
        rest = rest.replace(text, "")
    assert re.findall("accept|(?:later|future|any) version", rest, re.IGNORECASE) == []


def test_file_header_carries_the_line_the_readme_term_protects() -> None:
    assert "\n# AI-assisted work; " in FILE_HEADER


@pytest.mark.parametrize(
    "doc", ["README.md", "PYTHON_GUIDELINES.md", *(f"{member}/README.md" for member in MEMBERS)]
)
def test_docs_name_only_the_declared_license_expression(doc: str) -> None:
    named = re.findall(r"AGPL-3\.0[\w.+-]*", (ROOT / doc).read_text(encoding="utf-8"))
    assert set(named) == {LICENSE_EXPRESSION}


def _files_without_header(root: Path) -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "*.py", "*.pyi"], cwd=root, capture_output=True, check=True
    )
    names = [name for name in listed.stdout.decode("utf-8").split("\0") if name]
    assert names, "git lists no Python file"
    return [
        name
        for name in names
        if not (root / name).read_text(encoding="utf-8").startswith(FILE_HEADER)
    ]


def test_every_python_file_starts_with_the_license_header() -> None:
    missing = _files_without_header(ROOT)
    assert not missing, f"start these files with\n{FILE_HEADER}\n{missing}"


def test_header_check_finds_untagged_files(tmp_path: Path) -> None:
    files = {
        "good.py": FILE_HEADER + "x = 1\n",
        "sub/good.pyi": FILE_HEADER,
        "sub/bare.py": "x = 1\n",
        "late.py": "x = 1\n" + FILE_HEADER,
        "old.py": FILE_HEADER.replace("-only", "-or-later"),
        "no_note.py": "".join(FILE_HEADER.splitlines(keepends=True)[:2]),
        "empty.pyi": "",
        "notes.txt": "no header needed\n",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    assert sorted(_files_without_header(tmp_path)) == [
        "empty.pyi",
        "late.py",
        "no_note.py",
        "old.py",
        "sub/bare.py",
    ]
