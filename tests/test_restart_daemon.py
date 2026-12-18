# ABOUTME: Exercises restart-daemon.sh against real Python processes in a short, disposable HOME.
# ABOUTME: The launch stand-in holds the phone lock and socket without speaking the gateway protocol.
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from test_install_launch import LAUNCH
from test_uninstall import REPO, run


STUB = Path(".config/iterm2/AppSupport/Scripts/AutoLaunch/agents_sidebar.py")
ENDPOINT = Path(".local/share/agents-sidebar/endpoint.json")

DAEMON = '''import fcntl, json, os, signal, socket, sys, time
from pathlib import Path

home = Path.home()
share = home / ".local/share/agents-sidebar"
link = share / "link"
mode = sys.argv[1]
deadline = time.monotonic() + 20

def stop(*args):
    global deadline
    deadline = min(deadline, time.monotonic() + 1.5)

if mode == "slow":
    signal.signal(signal.SIGTERM, stop)
elif mode == "ignore":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
elif mode in ("replacement", "no-lock"):
    if mode == "replacement":
        lock = (link / "daemon.lock").open("w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(link / "daemon.sock"))
    listener.listen()
    (home / "replacement.pid").write_text(str(os.getpid()))
(share / "endpoint.json").write_text(json.dumps({"pid": os.getpid()}))
while home.exists() and time.monotonic() < deadline:
    time.sleep(0.05)
'''


@pytest.fixture
def home(short_folder):
    home = short_folder / "home"
    stub = home / "Library/Application Support/iTerm2/Scripts/AutoLaunch/agents_sidebar.py"
    stub.parent.mkdir(parents=True)
    stub.write_text(DAEMON)
    (home / STUB).parent.mkdir(parents=True)
    (home / STUB).symlink_to(stub)
    (home / ENDPOINT).with_name("link").mkdir(parents=True)
    return home


@pytest.fixture
def start(home):
    processes = []

    def launch(mode):
        process = subprocess.Popen([sys.executable, str(home / STUB), mode], env={**os.environ, "HOME": str(home)})
        # Reap during run(): a zombie still answers kill -0.
        waiter = threading.Thread(target=process.wait)
        waiter.start()
        processes.append((process, waiter))
        deadline = time.monotonic() + 5
        while not (home / ENDPOINT).exists() or not (home / ENDPOINT).stat().st_size:
            assert process.returncode is None and time.monotonic() < deadline
            time.sleep(0.01)
        return process

    yield launch
    for process, waiter in processes:
        if process.returncode is None:
            process.kill()
        waiter.join(timeout=5)


def restart(home, old=None, wait=6, replacement="replacement"):
    pid = str(old.pid) if old else ""
    return run("restart-daemon.sh", home, "--wait", str(wait), TEST_ITERM="1", TEST_REAL_PROCESSES="1",
               TEST_KILLABLE=pid, TEST_OLD_PID=pid, TEST_RESTART_PYTHON=sys.executable, TEST_REPLACEMENT=replacement)


def actions(home):
    calls = (home.parent / "commands.log").read_text().splitlines()
    return [line for line in calls if line.startswith(("osascript\t", "kill\t")) and not line.startswith("kill\t-0\t")]


def test_restart_waits_for_the_old_daemon_to_exit_before_launching(home, start):
    old = start("slow")
    before = time.monotonic()
    result = restart(home, old)
    assert result.returncode == 0, result.stderr
    assert time.monotonic() - before >= 1.5
    assert old.returncode == 0
    assert (home / "launches").read_text() == "gone\n"
    assert actions(home) == [f"kill\t-TERM\t{old.pid}", f"osascript\t-e\t{LAUNCH}"]
    pid = (home / "replacement.pid").read_text()
    assert f"stopped {old.pid} in " in result.stdout
    assert f"daemon {pid} runs; reopen the panel: View > Toolbelt > Agents" in result.stdout


def test_restart_launches_nothing_while_the_old_daemon_outlives_the_wait(home, start):
    old = start("ignore")
    result = restart(home, old, wait=1)
    assert result.returncode == 1
    assert result.stderr == (f"Daemon {old.pid} still runs after 1 s. Read ~/.claude/agents-sidebar-status/daemon.log, "
                             f"then run kill -9 {old.pid} and run this script again.\n")
    assert actions(home) == [f"kill\t-TERM\t{old.pid}"]
    assert old.poll() is None


def test_restart_signals_the_daemon_and_not_iterms_wrapper(home, start):
    old = start("normal")
    wrapper = home / "it2_api_wrapper.sh"
    wrapper.write_text("read -r line\n")
    with subprocess.Popen(["/bin/bash", str(wrapper), sys.executable, str(home / STUB)], stdin=subprocess.PIPE) as parent:
        result = restart(home, old)
        assert result.returncode == 0, result.stderr
        assert parent.poll() is None
        assert actions(home) == [f"kill\t-TERM\t{old.pid}", f"osascript\t-e\t{LAUNCH}"]


@pytest.mark.parametrize("scanned", [False, True])
def test_restart_refuses_when_endpoint_and_scan_disagree(home, start, scanned):
    old = start("normal") if scanned else None
    (home / ENDPOINT).write_text(json.dumps({"pid": os.getpid()}))
    result = restart(home, old, wait=1)
    assert result.returncode == 1
    if old:
        assert result.stderr == f"Found daemon {old.pid} but endpoint.json names {os.getpid()}.\n"
        assert old.poll() is None
    else:
        assert result.stderr == f"No daemon found for this checkout, but endpoint.json names live pid {os.getpid()}.\n"
    assert actions(home) == []


def test_restart_fails_when_no_new_daemon_takes_the_lock(home):
    result = restart(home, wait=1, replacement="no-lock")
    assert result.returncode == 1
    pid = (home / "replacement.pid").read_text()
    assert result.stderr == f"Daemon not ready after 1 s: daemon.lock expected pid {pid}, found none.\n"
    assert actions(home) == [f"osascript\t-e\t{LAUNCH}"]


@pytest.mark.parametrize("iterm,stub,pids,refusal", [
    ("0", True, "", "iTerm2 is not running.\n"),
    ("1", False, "", f"The AutoLaunch stub is missing. Run {REPO}/install.sh.\n"),
    ("1", True, "4242\n4343", "Found more than one daemon: 4242 4343.\n"),
    ("1", True, "4242", "Found daemon 4242 but endpoint.json names no pid (missing or unreadable).\n"),
])
def test_restart_refuses_before_signalling_or_launching(home, iterm, stub, pids, refusal):
    if not stub:
        (home / STUB).resolve().unlink()
    result = run("restart-daemon.sh", home, "--wait", "1", TEST_ITERM=iterm, TEST_PIDS=pids, TEST_REAL_PROCESSES="")
    assert result.returncode == 1
    assert result.stderr == refusal
    assert actions(home) == []


def test_restart_reports_iterms_launch_error(home):
    result = run("restart-daemon.sh", home, "--wait", "1", TEST_ITERM="1", TEST_PIDS="", TEST_REAL_PROCESSES="",
                 TEST_LAUNCH_ERROR="iTerm2 refused the API script")
    assert result.returncode == 1
    assert result.stderr == "iTerm2 refused the API script\n"
    assert actions(home) == [f"osascript\t-e\t{LAUNCH}"]
