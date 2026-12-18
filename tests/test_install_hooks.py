# ABOUTME: Checks how install.sh replaces the hook folder live Claude Code sessions run their hooks from,
# ABOUTME: under an isolated HOME: the installed hooks stay in place while the next copy is unpacked.
from pathlib import Path

from test_uninstall import run, script_env

REPO = Path(__file__).resolve().parent.parent


def test_a_reinstall_unpacks_the_hooks_beside_the_live_ones_and_moves_them_in(tmp_path):
    home = tmp_path / "home"
    handler = home / ".claude" / "skills" / "agents-sidebar" / "hooks-handlers" / "emit-state.py"
    handler.parent.mkdir(parents=True)
    handler.write_text("# the hook a running session calls\n")
    # Unpacking is the one step that takes a while; it records whether the
    # installed hook was still there to run while it did. Its own folder goes
    # ahead of the logged commands, which run() writes a tar of their own into.
    seen = tmp_path / "seen.log"
    probe = tmp_path / "probe"
    probe.mkdir()
    (probe / "tar").write_text(f'''#!/bin/bash
if [ -f "{handler}" ]; then echo present >> "{seen}"; else echo missing >> "{seen}"; fi
exec /usr/bin/tar "$@"
''')
    (probe / "tar").chmod(0o755)

    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp",
                 PATH=f"{probe}:{script_env(home)['PATH']}")

    assert result.returncode == 0, result.stderr
    assert seen.read_text() == "present\n"
    assert handler.read_text() == (REPO / "plugin" / "hooks-handlers" / "emit-state.py").read_text()
    assert not (home / ".claude" / "skills" / "agents-sidebar" / "omp").exists()
    assert sorted(p.name for p in (home / ".claude" / "skills").iterdir()) == ["agents-sidebar"]
    assert sorted(p.name for p in (home / ".claude").iterdir() if "agents-sidebar." in p.name) == []


def test_a_reinstall_moves_in_only_the_hook_files_whose_content_changed(tmp_path):
    """Claude Code reloads the plugin's hooks module when its folder or the module's
    content changes, and a tool call in that moment finds no hook to answer it. A
    reinstall of the same module leaves the folder and the module file as they were,
    replaces a changed handler and drops a file the checkout no longer ships."""
    home = tmp_path / "home"
    flags = ("--no-statusline", "--no-codex", "--no-omp")
    first = run("install.sh", home, *flags)
    assert first.returncode == 0, first.stderr
    plugin = home / ".claude" / "skills" / "agents-sidebar"
    module = plugin / "hooks" / "link.tsx"
    handler = plugin / "hooks-handlers" / "emit-state.py"
    retired = plugin / "hooks-handlers" / "retired.py"
    installed = (plugin.stat().st_ino, module.stat().st_ino)
    handler.write_text("# an older handler\n")
    retired.write_text("# a handler the checkout no longer ships\n")

    second = run("install.sh", home, *flags)

    assert second.returncode == 0, second.stderr
    assert (plugin.stat().st_ino, module.stat().st_ino) == installed
    assert handler.read_text() == (REPO / "plugin" / "hooks-handlers" / "emit-state.py").read_text()
    assert not retired.exists()
    assert sorted(p.name for p in (home / ".claude").iterdir() if "agents-sidebar." in p.name) == []
