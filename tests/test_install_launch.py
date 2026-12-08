# ABOUTME: Checks automatic launch and restart instructions under an isolated HOME.
# ABOUTME: Every process command is logged by the script runner, never sent to iTerm2.
import os
import subprocess
import sys

import pytest

from test_uninstall import REPO, as_daemon, decoy, near_checkouts, run, seed_runtime


LAUNCH = 'tell application "iTerm2" to launch API script named "agents_sidebar"'


def test_install_starts_the_panel_when_iterm_is_running(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp", TEST_ITERM="1")
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "commands.log").read_text().splitlines()
    assert [line for line in calls if line.startswith("osascript\t")] == [f"osascript\t-e\t{LAUNCH}"]
    assert "  ✓ daemon      started in iTerm2\n" in result.stdout
    assert "Start it:" not in result.stdout


def test_install_leaves_a_running_daemon_and_prints_its_restart_command(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp",
                 TEST_ITERM="1", TEST_PIDS="4242")
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "commands.log").read_text().splitlines()
    assert [line for line in calls if line.startswith(("osascript\t", "kill\t"))] == []
    assert f"Restart it: kill 4242; osascript -e '{LAUNCH}'\n" in result.stdout
    assert "Start it:" not in result.stdout


def test_iterms_python_wrapper_does_not_count_as_a_daemon(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp",
                 TEST_ITERM="1", TEST_PIDS="4242",
                 TEST_ARGS=f"/bin/bash /Applications/iTerm.app/Contents/Resources/it2_api_wrapper.sh "
                           f"{home}/.config/iterm2/AppSupport/uv/venvs/3.10/bin/python "
                           f"{home}/.config/iterm2/AppSupport/Scripts/AutoLaunch/agents_sidebar.py")
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "commands.log").read_text().splitlines()
    assert [line for line in calls if line.startswith("osascript\t")] == [f"osascript\t-e\t{LAUNCH}"]


def test_a_launch_failure_warns_without_failing_the_install(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp",
                 TEST_ITERM="1", TEST_LAUNCH_ERROR="iTerm2 refused the API script")
    assert result.returncode == 0, result.stderr
    assert "  ! daemon      iTerm2 refused the API script\n" in result.stderr
    assert "Start it:   Scripts > AutoLaunch > agents_sidebar\n" in result.stdout


def test_an_install_without_iterm_prints_manual_start_instructions(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp")
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "commands.log").read_text().splitlines()
    assert [line for line in calls if line.startswith(("osascript\t", "kill\t"))] == []
    assert "Start it:   Scripts > AutoLaunch > agents_sidebar\n" in result.stdout


def test_a_non_python_process_with_the_stub_in_its_arguments_does_not_block_launch(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp",
                 TEST_ITERM="1", TEST_PIDS="4242", TEST_COMM="bash")
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "commands.log").read_text().splitlines()
    assert [line for line in calls if line.startswith("osascript\t")] == [f"osascript\t-e\t{LAUNCH}"]


@pytest.mark.usefixtures("process_with_non_utf8_argv")
def test_only_a_daemon_of_its_own_home_counts_as_running(tmp_path):
    """On the real process table: a daemon of another HOME, this machine's own among them and one of a HOME inside
    this one, is not this install's, nor a Python running another checkout's sidebar.py."""
    home = tmp_path / "home"
    home.mkdir()
    other = decoy(tmp_path / "elsewhere" / "AutoLaunch" / "agents_sidebar.py")
    nested = decoy(home / "nested" / ".config" / "iterm2" / "AppSupport" / "Scripts" / "AutoLaunch"
                   / "agents_sidebar.py")
    near = near_checkouts(tmp_path)
    try:
        alone = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp",
                    TEST_ITERM="1", TEST_REAL_PROCESSES="1")
        assert alone.returncode == 0, alone.stderr
        assert "  ✓ daemon      started in iTerm2\n" in alone.stdout
        own = decoy(home / ".config" / "iterm2" / "AppSupport" / "Scripts" / "AutoLaunch" / "agents_sidebar.py")
        try:
            beside = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp",
                         TEST_ITERM="1", TEST_REAL_PROCESSES="1")
            assert beside.returncode == 0, beside.stderr
            assert f"Restart it: kill {own.pid}; osascript -e '{LAUNCH}'\n" in beside.stdout
        finally:
            own.kill()
    finally:
        for process in (other, nested, *near):
            process.kill()


@pytest.mark.usefixtures("process_with_non_utf8_argv")
@pytest.mark.parametrize("restarted", [False, True], ids=["started-by-iterm2", "restarted-by-an-update"])
def test_an_update_run_by_the_daemon_counts_that_daemon_as_running_and_launches_no_second(tmp_path, restarted):
    """An Update runs install.sh as the daemon's child, and the daemon restarts itself once it returns; the daemon
    is the script's ancestor, which pgrep leaves out of its match unless asked not to. A daemon one Update already
    restarted runs this checkout's sidebar.py, no longer the stub, and the next Update finds it all the same."""
    home = tmp_path / "home"
    home.mkdir()
    seed_runtime(home)
    _, printed = as_daemon(home, "import update\nfrom pathlib import Path\nprint(update._install(Path(sys.path[0])))\n",
                           restarted=restarted, TEST_ITERM="1", TEST_REAL_PROCESSES="1")
    assert printed == "None\n"
    calls = (tmp_path / "commands.log").read_text().splitlines()
    assert [line for line in calls if line.startswith("osascript\t")] == []


def test_a_daemon_an_update_restarted_runs_the_checkouts_sidebar_py_by_its_own_path(tmp_path):
    """The reading the daemon searches rest on, taken with restart() itself: iTerm2 starts the stub, the stub runs
    the checkout's sidebar.py through runpy, which sets sys.argv[0] to that file, and restart() execs sys.argv. After
    an Update the stub is gone from the daemon's arguments and the checkout's sidebar.py ends them."""
    stub = tmp_path / "AutoLaunch" / "agents_sidebar.py"
    stub.parent.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    stub.write_text(f"import runpy\nrunpy.run_path({str(checkout / 'sidebar.py')!r}, run_name='__main__')\n")
    (checkout / "sidebar.py").write_text(f"""import os, subprocess, sys
for column in ("args=", "comm="):
    print(subprocess.run(["/bin/ps", "-o", column, "-p", str(os.getpid())],
                         capture_output=True, text=True, check=True).stdout.strip(), flush=True)
if "TEST_RESTARTED" not in os.environ:
    os.environ["TEST_RESTARTED"] = "1"
    sys.path.insert(0, {str(REPO)!r})
    import sidebar
    sidebar.restart()
""")
    home = tmp_path / "home"
    home.mkdir()
    ran = subprocess.run([sys.executable, str(stub)], env={**os.environ, "HOME": str(home)},
                         capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.splitlines() == [f"{sys.executable} {stub}", sys.executable,
                                       "sidebar: restarting on the new release",
                                       f"{sys.executable} {checkout / 'sidebar.py'}", sys.executable]
