# ABOUTME: uninstall.sh takes the phone gateway away: its LaunchAgent booted out and waited for, then its plist,
# ABOUTME: Python, copies and link folder; and it stops the panel daemon by the path iTerm2 really starts it with.
import os
import sys
from pathlib import Path

import pytest

from test_uninstall import as_daemon, decoy, launchd_trace, loaded_jobs, near_checkouts, run

FLAGS = ("--no-statusline", "--no-codex", "--no-omp")


def share(home):
    return home / ".local" / "share" / "agents-sidebar"


def label():
    return os.environ["AGENTS_SIDEBAR_GATEWAY_LABEL"]


def test_uninstall_waits_for_the_gateway_to_be_gone_before_it_removes_its_files(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    (share(home) / "link").mkdir(mode=0o700)
    (share(home) / "link" / "gateway.lock").write_text("")
    (share(home) / "src").mkdir()
    trace = len(launchd_trace(home))

    result = run("uninstall.sh", home, TEST_STOP_PRINTS="3")
    assert (result.returncode, result.stderr) == (0, "")
    assert launchd_trace(home)[trace:] == ["bootout present"] + ["print present"] * 4
    assert loaded_jobs(home) == {}
    assert sorted(os.listdir(share(home))) == ["src"]
    assert not (home / "Library" / "LaunchAgents" / f"{label()}.plist").exists()
    assert "  ✓ gateway     stopped, and its Python, copies and link folder removed\n" in result.stdout


def test_a_gateway_that_was_never_loaded_is_quiet_to_uninstall(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("uninstall.sh", home)
    assert (result.returncode, result.stderr) == (0, "")
    assert "  - gateway     not installed\n" in result.stdout
    assert launchd_trace(home) == ["bootout absent", "print absent"]


def test_a_gateway_still_loaded_long_after_its_bootout_keeps_its_files_for_another_uninstall(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    result = run("uninstall.sh", home, TEST_STOP_PRINTS="1000")
    # Every other step runs first; the exit says the uninstall is not done.
    assert result.returncode == 1
    assert "  ✓ data        settings, state and the account store removed\n" in result.stdout
    assert not (home / ".claude" / "skills" / "agents-sidebar").exists()
    assert result.stderr == (f"  ! gateway     {label()} still loaded 10 s after its bootout; leaving its files, "
                             "the photos, the paired devices, this Mac's phone key and gateway.log for another uninstall\n")
    assert sorted(os.listdir(share(home))) == ["gateway", "python"]
    assert (home / "Library" / "LaunchAgents" / f"{label()}.plist").exists()


@pytest.mark.parametrize("flags", [(), ("--keep-accounts",)])
def test_loaded_gateway_keeps_phone_records_identity_and_log(tmp_path, flags):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    config = home / ".config" / "agents-sidebar"
    status = home / ".claude" / "agents-sidebar-status"
    (config / "phone-identity").mkdir(parents=True)
    (config / "push").mkdir()
    (config / "accounts.json").write_text('{"accounts":[]}')
    kept = [config / "phones.json", config / "phones.lock", config / "phone-identity" / "key", status / "gateway.log",
            config / "phone-push.json", config / "push" / "keys.json", share(home) / "agents-push",
            share(home) / "agents-push.sha256"]
    for path in [*kept, config / "other", status / "other"]:
        path.write_text(path.name)
    result = run("uninstall.sh", home, *flags, TEST_STOP_PRINTS="1000")
    assert result.returncode == 1
    assert [path.name for path in kept if path.exists()] == [
        "phones.json", "phones.lock", "key", "gateway.log", "phone-push.json", "keys.json", "agents-push",
        "agents-push.sha256"]
    assert all(path.read_text() == path.name for path in kept)
    assert sorted(os.listdir(config)) == (["accounts.json"] if flags else []) + [
        "phone-identity", "phone-push.json", "phones.json", "phones.lock", "push"]
    assert os.listdir(status) == ["gateway.log"]
    assert "the photos, the paired devices, this Mac's phone key and gateway.log" in result.stderr + result.stdout


def daemon_calls(tmp_path):
    return [line for line in (tmp_path / "commands.log").read_text().splitlines()
            if line.startswith(("pgrep\t", "kill\t"))]


@pytest.mark.usefixtures("process_with_non_utf8_argv")
def test_uninstall_stops_the_daemon_of_its_own_home_and_no_other(tmp_path):
    """On the real process table: iTerm2 starts the daemon through ~/.config/iterm2/AppSupport, a link to its
    Application Support folder, where the stub is; a daemon of another HOME, this machine's own among them and one
    of a HOME inside this one, stays."""
    home = tmp_path / "home"
    home.mkdir()
    own = decoy(home / ".config" / "iterm2" / "AppSupport" / "Scripts" / "AutoLaunch" / "agents_sidebar.py")
    by_stub = decoy(home / "Library" / "Application Support" / "iTerm2" / "Scripts" / "AutoLaunch"
                    / "agents_sidebar.py")
    other = decoy(tmp_path / "elsewhere" / "AutoLaunch" / "agents_sidebar.py")
    nested = decoy(home / "nested" / "Library" / "Application Support" / "iTerm2" / "Scripts" / "AutoLaunch"
                   / "agents_sidebar.py")
    # A Python of this HOME running another HOME's daemon: the script's path decides, not the interpreter's.
    (home / "bin").mkdir()
    (home / "bin" / "python3").symlink_to(sys.executable)
    borrowed = decoy(tmp_path / "another" / "AutoLaunch" / "agents_sidebar.py", python=home / "bin" / "python3")
    try:
        result = run("uninstall.sh", home, TEST_REAL_PROCESSES="1")
        assert result.returncode == 0, result.stderr
        assert daemon_calls(tmp_path) == ["pgrep\t-a\t-f\tAutoLaunch/agents_sidebar.py|/sidebar.py$",
                                          *sorted([f"kill\t{own.pid}", f"kill\t{by_stub.pid}"],
                                                  key=lambda call: int(call.split("\t")[1]))]
    finally:
        for process in (own, by_stub, other, nested, borrowed):
            process.kill()


@pytest.mark.usefixtures("process_with_non_utf8_argv")
def test_uninstall_leaves_a_python_running_another_checkouts_sidebar_py(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    near = near_checkouts(tmp_path)
    try:
        result = run("uninstall.sh", home, TEST_REAL_PROCESSES="1")
        assert result.returncode == 0, result.stderr
        assert [call for call in daemon_calls(tmp_path) if call.startswith("kill\t")] == []
    finally:
        for process in near:
            process.kill()


@pytest.mark.usefixtures("process_with_non_utf8_argv")
@pytest.mark.parametrize("restarted", [False, True], ids=["started-by-iterm2", "restarted-by-an-update"])
def test_uninstall_started_from_the_page_stops_the_daemon_that_started_it(tmp_path, restarted):
    """The page's Uninstall runs uninstall.sh as the daemon's child; the daemon is the script's ancestor, which
    pgrep leaves out of its match unless asked not to. A daemon an Update restarted runs this checkout's
    sidebar.py, no longer the stub, and stops all the same."""
    home = tmp_path / "home"
    home.mkdir()
    daemon, printed = as_daemon(home, """import asyncio, sidebar
async def uninstall():
    job = sidebar.Uninstall(False)
    await job.start()
    print(job.output.name, await job.process.wait())
asyncio.run(uninstall())
""", restarted=restarted, TEST_REAL_PROCESSES="1")
    log, status = printed.split()
    assert status == "0", Path(log).read_text()
    assert f"kill\t{daemon}" in daemon_calls(tmp_path)


def test_uninstall_leaves_iterm2s_wrapper_and_any_process_not_python(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    wrapper = run("uninstall.sh", home, TEST_PIDS="4242",
                  TEST_ARGS=f"/bin/bash /Applications/iTerm.app/Contents/Resources/it2_api_wrapper.sh "
                            f"{home}/.config/iterm2/AppSupport/uv/venvs/3.10/bin/python "
                            f"{home}/.config/iterm2/AppSupport/Scripts/AutoLaunch/agents_sidebar.py")
    assert wrapper.returncode == 0, wrapper.stderr
    assert daemon_calls(tmp_path) == ["pgrep\t-a\t-f\tAutoLaunch/agents_sidebar.py|/sidebar.py$"]
    (tmp_path / "commands.log").unlink()
    other = run("uninstall.sh", home, TEST_PIDS="4243", TEST_COMM="bash")
    assert other.returncode == 0, other.stderr
    assert daemon_calls(tmp_path) == ["pgrep\t-a\t-f\tAutoLaunch/agents_sidebar.py|/sidebar.py$"]


def test_voice_records_stay_only_while_the_gateway_may_run(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    voice = home / ".config/agents-sidebar/phone-voice.json"
    voice.parent.mkdir(parents=True, exist_ok=True)
    voice.write_text("records")
    # The job remains loaded for the first uninstall's 100 checks.
    assert run("uninstall.sh", home, TEST_STOP_PRINTS="100").returncode == 1
    assert voice.read_text() == "records"
    assert run("uninstall.sh", home).returncode == 0
    assert not voice.exists()
