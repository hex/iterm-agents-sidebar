# ABOUTME: Runs the link mod's own kit tests (claude plugin test), so the suite and release.sh run them too.
# ABOUTME: On plugin/ as install.sh ships it, without omp/, whose test file is bun's; skipped only without claude.
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent / "plugin"


@pytest.mark.skipif(shutil.which("bun") is None, reason="bun is not installed")
def test_private_state_folder_for_task_notes(tmp_path):
    script = """
        import { register } from "./hooks/link.tsx"
        import { readFile, writeFile } from "node:fs/promises"
        let call
        register((event, handler) => {
            if (event === "tool.call") call = handler
            return { catch() {} }
        })
        const engine = {
            env: { get: key => process.env[key] },
            session: { id: () => "test-session" },
            clock: { now: () => 1000 },
            fs: { read: path => readFile(path, "utf8"), write: writeFile },
            process: { run: argv => Bun.spawnSync(argv) },
        }
        const input = { tool: "mcp__agents-sidebar__task_begin", title: "Test" }
        const reply = await call(engine, input, { signal: new AbortController().signal })
        console.log(reply.result)
    """
    tasks = tmp_path / ".claude" / "agents-sidebar-tasks"
    for mode in (0o700, 0o755):
        done = subprocess.run(["bun", "-e", script], cwd=PLUGIN_DIR, capture_output=True, text=True,
                              env={**os.environ, "HOME": str(tmp_path)}, timeout=10, umask=0o022)
        assert done.returncode == 0, done.stderr
        assert done.stdout.strip() == "Task line: Test"
        assert stat.S_IMODE(tasks.stat().st_mode) == mode
        tasks.chmod(0o755)


@pytest.mark.skipif(shutil.which("claude") is None, reason="claude is not installed")
def test_the_link_mod_passes_its_kit_tests(tmp_path):
    shipped = tmp_path / "plugin"
    shutil.copytree(PLUGIN_DIR, shipped, ignore=shutil.ignore_patterns("omp"))
    done = subprocess.run(["claude", "plugin", "test", str(shipped)], cwd=tmp_path, capture_output=True, text=True,
                          timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "0 fail" in done.stdout + done.stderr, done.stdout + done.stderr
