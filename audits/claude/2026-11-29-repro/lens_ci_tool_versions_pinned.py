"""Configuration lens (repo audit 2026-11-29): are the tool versions a workflow installs pinned?

CI_CD_GUIDELINES.md:46 pins third-party actions by commit SHA. The uv the `astral-sh/setup-uv`
action installs is pinned only when its `with:` block has `version:`; without it the action
installs the latest uv at run time, so the toolchain of a CI run is not reproducible from the
repository and a uv release can change a green main to red (or hide a breakage) without a commit.
audit-runtime.yml pins `version: 0.13.6` in all three setup-uv steps; this lens reports every
setup-uv step of the given workflows and whether it pins.

usage: python -I lens_ci_tool_versions_pinned.py <workflow.yml> [<workflow.yml> ...]
exit 1 = at least one setup-uv step without `version:`; 0 = all pinned."""

import re
import sys
from pathlib import Path

unpinned = 0
for arg in sys.argv[1:]:
    lines = Path(arg).read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if "astral-sh/setup-uv@" not in line:
            continue
        indent = len(line) - len(line.lstrip())
        block, j = [], i + 1
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > indent):
            block.append(lines[j]); j += 1
        pinned = any(re.match(r"\s*version:\s*\S", b) for b in block)
        pyv = next((b.strip() for b in block if b.strip().startswith("python-version:")), "")
        print(f"{arg}:{i + 1} setup-uv {'pinned ' + next(b.strip() for b in block if b.strip().startswith('version:')) if pinned else 'UNPINNED (latest uv at run time)'} {pyv}")
        unpinned += not pinned
print("unpinned setup-uv steps:", unpinned)
sys.exit(1 if unpinned else 0)
