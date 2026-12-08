# ABOUTME: Holds http_wire.py to the standard library, so the daemon and the phone gateway can share it.
# ABOUTME: Any import of a repo module (sidebar, phone_records, ...) would tie one process to the other.
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_http_wire_imports_only_the_standard_library():
    tree = ast.parse((ROOT / "http_wire.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"relative import from {node.module!r} in http_wire.py"
            imported.add(node.module.split(".")[0])
    assert sorted(imported - sys.stdlib_module_names) == []
