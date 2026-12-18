"""Audit-only parser for tracked source text and package manifests. Imports stdlib only."""

import ast
import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

source, tree_file = map(Path, sys.argv[1:])
tree = {entry["path"]: entry["sha"] for entry in json.loads(tree_file.read_bytes())["tree"]
        if entry["type"] == "blob"}
components = {
    "invest_mining": "data-mining-framework",
    "invest_evaluation": "strategy-evaluation",
}
policy_path = "PYTHON_GUIDELINES.md"
policy = next(line for line in (source / policy_path).read_text().splitlines()
              if "explicitly versioned public module" in line)
documented_modules = sorted(set(re.findall(r"invest_data\.[a-z_]+", policy)))
assert documented_modules == ["invest_data.bundle", "invest_data.schemas"]


def verified_bytes(path: str) -> bytes:
    data = (source / path).read_bytes()
    blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
    assert blob == tree[path], path
    return data


def absolute_imports(text: bytes):
    for stmt in ast.walk(ast.parse(text)):
        if isinstance(stmt, ast.ImportFrom) and stmt.level == 0:
            yield stmt.lineno, stmt.module
        elif isinstance(stmt, ast.Import):
            for name in stmt.names:
                yield stmt.lineno, name.name


assert list(absolute_imports(b"from invest_data.bundle import Manifest\nfrom . import sibling\n")) == [
    (1, "invest_data.bundle")
]
assert list(absolute_imports(b"import invest_data.pit\n")) == [(1, "invest_data.pit")]
verified_bytes(policy_path)
out = {}
for package, folder in components.items():
    hits = []
    paths = sorted(p for p in tree if p.startswith(f"{folder}/src/{package}/") and p.endswith(".py"))
    for path in paths:
        for line, module in absolute_imports(verified_bytes(path)):
            if module and module.startswith("invest_") and module.split(".")[0] != package:
                hits.append({"path": path, "line": line, "module": module})
    out[package] = {"files_parsed": len(paths), "cross_component_absolute_imports": hits,
                    "outside_documented_data_module_list": sorted({
                        hit["module"] for hit in hits if hit["module"] not in documented_modules
                    })}
licenses = {}
members = tomllib.loads(verified_bytes("pyproject.toml").decode())["tool"]["uv"]["workspace"]["members"]
root_license = verified_bytes("LICENSE")
for member in members:
    project = tomllib.loads(verified_bytes(f"{member}/pyproject.toml").decode())["project"]
    licenses[project["name"]] = {"expression": project["license"],
                                 "license_files": project["license-files"],
                                 "copy_matches_root": verified_bytes(f"{member}/LICENSE") == root_license}
print(json.dumps({
    "scope": "Static absolute imports only. No imports of project modules or product execution.",
    "documented_modules": documented_modules,
    "consumers": out,
    "workspace_members": licenses,
    "root_license_sha256": hashlib.sha256(root_license).hexdigest(),
}, indent=2))
