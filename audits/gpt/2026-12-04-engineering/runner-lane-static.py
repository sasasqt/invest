"""Read pinned runner_workload.py as inert text and inspect dependency gates.

The path is required. This tool does not import, compile for execution or run the
audited file, Python interpreters, package tools or product tests.
"""
import ast
import json
from pathlib import Path
import sys


def command_calls(node):
    return sorted(
        (
            (n.lineno, ast.unparse(n.args[0]))
            for n in ast.walk(node)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id == "execute"
        ),
        key=lambda item: item[0],
    )


source = ast.parse(Path(sys.argv[1]).read_bytes())
main = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "main")
lane = next(
    n for n in ast.walk(main)
    if isinstance(n, ast.For) and ast.unparse(n.target) == "component"
    and ast.unparse(n.iter) == "components"
)
lanes = command_calls(lane)
all_commands = command_calls(main)
assert [c for _, c in lanes] == [
    "name + '-venv'", "name + '-install'", "'evaluation-independent-import'", "name + '-tests'"
]
assert not any("verify_installed" in ast.unparse(n) for n in lane.body)
checks = [
    (i.lineno, ast.unparse(i.test), type(i.body[0]).__name__)
    for i in main.body if isinstance(i, ast.If)
    and (ast.unparse(i.test).startswith("checks[0]") or "'build-environment'" in ast.unparse(i.test))
]
assert len(checks) == 2 and all(r[2] == "Return" for r in checks)
assert any("'installed-graph'" in c for _, c in all_commands)
print(json.dumps({
    "scope": "static AST only, no execution of pinned source",
    "full_runtime_and_build_guards": checks,
    "python_311_component_lane_execute_calls": lanes,
    "absent_component_venv_attestation": True,
    "new_venv_reuses_primary_attestation": False,
    "observed_dependency_drift": None,
}, indent=2))
