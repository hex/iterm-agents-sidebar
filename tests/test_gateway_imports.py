# ABOUTME: Holds the phone gateway and the daemon apart: no module the gateway reaches imports sidebar, sidebar.py
# ABOUTME: imports none of the gateway's own, and everything the gateway reaches is standard library and Python 3.10.
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def imports_of(name):
    """-> the top-level module names `name`.py imports."""
    tree = ast.parse((ROOT / f"{name}.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"relative import from {node.module!r} in {name}.py"
            imported.add(node.module.split(".")[0])
    return imported


def reached_from(name):
    """-> (the repo modules `name` reaches through its imports, itself included; the other modules they import)."""
    repo, other, waiting = set(), set(), [name]
    while waiting:
        module = waiting.pop()
        if module in repo:
            continue
        repo.add(module)
        for imported in imports_of(module):
            if (ROOT / f"{imported}.py").exists():
                waiting.append(imported)
            else:
                other.add(imported)
    return repo, other


def test_the_gateway_reaches_no_daemon_module_and_only_the_standard_library_beside_its_own():
    repo, other = reached_from("phone_gateway")
    assert sorted(repo) == ["http_wire", "phone", "phone_bonjour", "phone_gateway", "phone_identity", "phone_link",
                            "phone_network", "phone_pairing", "phone_photo", "phone_ports", "phone_push_records",
                            "phone_push_sender", "phone_qr", "phone_records",
                            "phone_runtime", "phone_tailnet", "phone_terminal", "phone_voice", "phone_voice_records",
                            "phone_watch", "tailscale_cli"]
    assert "sidebar" not in repo
    assert sorted(other - sys.stdlib_module_names) == []


def test_the_gateway_and_what_it_reaches_parse_as_python_3_10():
    repo, _ = reached_from("phone_gateway")
    for name in sorted(repo):
        ast.parse((ROOT / f"{name}.py").read_text(encoding="utf-8"), filename=f"{name}.py", feature_version=(3, 10))


#: The modules only the gateway runs. The two processes share http_wire, phone_link, phone_network, phone_photo,
#: phone_voice and tailscale_cli.
GATEWAY_ONLY = {"phone", "phone_pairing", "phone_records", "phone_identity", "phone_watch", "phone_qr", "phone_tailnet",
                "phone_ports", "phone_runtime", "phone_gateway", "phone_bonjour", "phone_terminal",
                "phone_push_records", "phone_push_sender", "phone_voice_records"}


def test_the_daemon_imports_none_of_the_gateways_own_modules():
    assert sorted(imports_of("sidebar") & GATEWAY_ONLY) == []


def test_the_shared_modules_reach_no_module_of_either_process():
    for shared in ("http_wire", "phone_link", "phone_network", "phone_photo", "phone_voice", "tailscale_cli"):
        repo, other = reached_from(shared)
        assert sorted(repo) == [shared]
        assert sorted(other - sys.stdlib_module_names) == []
