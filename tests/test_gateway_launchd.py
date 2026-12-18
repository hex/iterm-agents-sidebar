# ABOUTME: The whole gateway deployment against the real launchd, under a spare HOME and the test's own label:
# ABOUTME: install starts the job on an appended, trimmed log, a changed copy restarts it on /hello, uninstall ends it.
import asyncio
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pytest

import sidebar
from conftest import PRODUCTION_GATEWAY_LABEL
from phone_gateway import PRESENCE_RETRY_MOST
from test_install_gateway import FLAGS, checkout, share
from test_uninstall import script_env, seed_runtime

DOMAIN = f"gui/{os.getuid()}"


def require_gui_domain(domain):
    """Fails the test, naming why, when `domain` is not there to bootstrap into, as over ssh with no desktop login."""
    printed = subprocess.run(["launchctl", "print", domain], capture_output=True, text=True, timeout=10)
    if printed.returncode != 0:
        pytest.fail(f"{domain} has no GUI login, so no LaunchAgent can be bootstrapped into it: launchctl print "
                    f"{domain} exited {printed.returncode}: {' '.join(printed.stderr.split())}")


def live(script, home, *args):
    """`script` under the spare `home` with every command faked as in the script tests but launchctl, which is the
    real one."""
    env = script_env(home)
    (home.parent / "commands" / "launchctl").unlink()
    return subprocess.run(["bash", "-c", 'enable -n kill; script=$1; shift; source "$script" "$@"',
                           "bash", str(script), *args], env=env, capture_output=True, text=True, timeout=60)


def job_pid(label):
    """-> the pid launchd reports for the job, None while it has none, or False once the job is not loaded."""
    printed = subprocess.run(["launchctl", "print", f"{DOMAIN}/{label}"], capture_output=True, text=True, timeout=10)
    if printed.returncode != 0:
        return False
    found = re.search(r"^\s*pid = (\d+)$", printed.stdout, re.M)
    return int(found.group(1)) if found else None


def stdout_open_flags(pid):
    """-> (access, flags) of fd 1 in process `pid`, as lsof reads them from the kernel: access "r", "w" or "u",
    and the open file's flags, O_APPEND among them."""
    listed = subprocess.run(["lsof", "-a", "-p", str(pid), "-d", "1", "-F", "aG"], capture_output=True, text=True,
                            timeout=30)
    assert listed.returncode == 0, listed.stderr
    fields = {line[0]: line[1:] for line in listed.stdout.splitlines() if line[:1] in ("a", "G")}
    return fields["a"], int(fields["G"].split(";")[0], 16)


def wait_for(predicate, seconds, what):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if (value := predicate()):
            return value
        time.sleep(0.1)
    raise AssertionError(f"{what} within {seconds} s")


def hello(home, seconds=10):
    """GET /hello on the spare HOME's gateway.sock -> the answer's JSON body. A socket not there or not listening
    yet, as between a gateway's exit and launchd's next start of it, is tried again for up to `seconds`."""
    deadline = time.monotonic() + seconds
    while True:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(5)
            try:
                client.connect(str(share(home) / "link" / "gateway.sock"))
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.1)
                continue
            client.sendall(b"GET /hello HTTP/1.1\r\nContent-Length: 0\r\n\r\n")
            answer = b""
            while chunk := client.recv(65536):
                answer += chunk
        head, _, body = answer.partition(b"\r\n\r\n")
        assert head.startswith(b"HTTP/1.1 200 "), head
        return json.loads(body)


class PresenceHolder:
    """The daemon's end of daemon.sock as the gateway's presence sees it: each connection accepted and held open,
    nothing written, so the gateway never connects again and the daemon's /hello alone checks its copy."""

    def __init__(self, home):
        folder = share(home) / "link"
        folder.mkdir(mode=0o700, parents=True)
        folder.chmod(0o700)
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(str(folder / "daemon.sock"))
        self.listener.listen()
        self.held = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            self.held.append(connection)

    def close(self):
        self.listener.close()
        for connection in self.held:
            connection.close()


@pytest.fixture
def spare():
    """A HOME of the test's own, short enough for its socket paths, beside the folder its commands live in; the
    test's job is booted out and checked gone afterwards, whatever the test's outcome."""
    label = os.environ["AGENTS_SIDEBAR_GATEWAY_LABEL"]
    assert label != PRODUCTION_GATEWAY_LABEL
    require_gui_domain(DOMAIN)
    base = Path(tempfile.mkdtemp(prefix="gw-", dir="/tmp"))
    home = base / "h"
    home.mkdir()
    try:
        yield home, label
    finally:
        subprocess.run(["launchctl", "bootout", f"{DOMAIN}/{label}"], capture_output=True, timeout=30)
        try:
            wait_for(lambda: job_pid(label) is False, 15, f"{label} gone after its bootout")
        finally:
            shutil.rmtree(base)


def test_a_domain_with_no_gui_login_fails_the_live_test_by_name_before_any_job_is_loaded():
    """Over ssh with no desktop login gui/<uid> does not exist; launchctl answers 112, as it does for uid 1's."""
    with pytest.raises(pytest.fail.Exception) as failed:
        require_gui_domain("gui/1")
    assert str(failed.value) == ("gui/1 has no GUI login, so no LaunchAgent can be bootstrapped into it: launchctl "
                                 "print gui/1 exited 112: Bad request. Could not find domain for user gui: 1")


@pytest.fixture
def presence(spare):
    holder = PresenceHolder(spare[0])
    try:
        yield holder
    finally:
        holder.close()


def test_install_starts_the_gateway_under_launchd_a_new_copy_restarts_it_and_uninstall_takes_it_away(
        spare, presence, tmp_path):
    home, label = spare
    here = checkout(tmp_path)
    seed_runtime(home)
    version = (here / "VERSION").read_text().strip()
    log = home / ".claude" / "agents-sidebar-status" / "gateway.log"
    # Over 1 MB, as a log launchd has appended to for long: the gateway's first start cuts it to its last 256 KB.
    log.parent.mkdir(parents=True)
    seeded = b"".join(b"%08d\n" % number for number in range(1_572_864 // 9 + 1))[:1_572_864]
    log.write_bytes(seeded)

    installed = live(here / "install.sh", home, *FLAGS)
    assert installed.returncode == 0, installed.stderr
    assert f"  ✓ gateway     started by launchd as {label}\n" in installed.stdout
    first_pid = wait_for(lambda: job_pid(label), 10, "a pid for the job")
    # The daemon's own read of the job's pid, which LeaseListener admits on daemon.sock, names the same process.
    read_logs = []
    assert asyncio.run(sidebar.launchd_job_pid(f"{DOMAIN}/{label}", read_logs.append)) == first_pid
    assert read_logs == []
    assert hello(home) == {"version": version}
    access, flags = stdout_open_flags(first_pid)
    # Measured 2026-11-29: "u" and 0x1000b. Read-write is what lets the gateway read the tail it keeps off fd 1.
    assert (access, bool(flags & os.O_APPEND)) == ("u", True)
    # gateway.sock answers before the gateway logs its start.
    wait_for(lambda: b"gateway: started" in log.read_bytes(), 10, "the start in the log")
    assert log.read_bytes() == seeded[-262_144:] + f"gateway: started, version {version}\n".encode()
    wait_for(lambda: len(presence.held) == 1, 10, "the gateway's presence connection")
    first_copy = os.path.realpath(share(home) / "gateway" / "current")
    # Named before gateway.sock answers anything, so any /hello answered means it is written.
    assert (share(home) / "gateway" / ".running").read_text() == f"{os.path.basename(first_copy)}\n"

    again = live(here / "install.sh", home, *FLAGS)
    assert again.returncode == 0, again.stderr
    assert "  ✓ gateway     already running\n" in again.stdout
    assert job_pid(label) == first_pid

    with open(here / "phone_qr.py", "a") as module:
        module.write("# a new copy\n")
    moved = live(here / "install.sh", home, *FLAGS)
    assert moved.returncode == 0, moved.stderr
    assert ("  ✓ gateway     running; it moves to this copy when the panel next starts, or within 30 s while no "
            "panel runs\n") in moved.stdout
    second_copy = os.path.realpath(share(home) / "gateway" / "current")
    assert second_copy != first_copy
    # Past the longest wait before a presence attempt: with presence held, nothing else checks the copy.
    time.sleep(PRESENCE_RETRY_MOST * 2)
    assert job_pid(label) == first_pid

    # The daemon's /hello when it starts: answered, then the gateway stops and launchd starts it on the new copy,
    # after up to the 10 s launchd waits between two starts of a job.
    assert hello(home) == {"version": version}
    second_pid = wait_for(lambda: (pid := job_pid(label)) not in (first_pid, None) and pid, 30,
                          "launchd starting the gateway again")
    wait_for(lambda: log.read_text().count("gateway: started, version") == 2, 10, "the second start in the log")
    assert (f"gateway: {share(home) / 'gateway' / 'current'} now leads to {second_copy}, not {first_copy}; "
            f"stopping for launchd to start that copy\ngateway: stopped\n") in log.read_text()
    assert hello(home) == {"version": version}
    assert second_pid != first_pid
    assert (share(home) / "gateway" / ".running").read_text() == f"{os.path.basename(second_copy)}\n"

    # A SIGTERM from outside launchd, as troubleshooting.md has a reader send: the gateway exits and launchd's
    # KeepAlive starts it again.
    os.kill(second_pid, signal.SIGTERM)
    third_pid = wait_for(lambda: (pid := job_pid(label)) not in (second_pid, None) and pid, 30,
                         "launchd starting the gateway again after its SIGTERM")
    assert hello(home) == {"version": version}
    assert third_pid != second_pid

    removed = live(here / "uninstall.sh", home)
    assert (removed.returncode, removed.stderr) == (0, "")
    assert job_pid(label) is False
    assert not (home / "Library" / "LaunchAgents" / f"{label}.plist").exists()
    assert sorted(os.listdir(share(home))) == []


def test_an_install_after_a_repair_restarts_a_gateway_that_could_not_start(spare, tmp_path):
    """The repair changes neither the copy nor the plist, so only the install's /hello finds the gateway waiting."""
    home, label = spare
    here = checkout(tmp_path)
    seed_runtime(home)
    version = (here / "VERSION").read_text().strip()
    log = home / ".claude" / "agents-sidebar-status" / "gateway.log"
    folder = share(home) / "link"
    folder.mkdir(parents=True)
    folder.chmod(0o755)

    installed = live(here / "install.sh", home, *FLAGS)
    assert installed.returncode == 0, installed.stderr
    first_pid = wait_for(lambda: job_pid(label), 10, "a pid for the job")
    refusal = f"gateway: not started: {folder} has mode 755, not 700; waiting to be stopped or replaced\n"
    wait_for(lambda: log.exists() and log.read_text() == refusal, 10, "the refusal in the log")

    folder.chmod(0o700)
    repaired = live(here / "install.sh", home, *FLAGS)
    assert repaired.returncode == 0, repaired.stderr
    assert ("  ✓ gateway     restarted by launchd: it did not answer on ~/.local/share/agents-sidebar/link/gateway.sock\n"
            in repaired.stdout)
    second_pid = wait_for(lambda: (pid := job_pid(label)) not in (first_pid, None) and pid, 30,
                          "launchd starting the gateway again")
    assert hello(home) == {"version": version}
    assert log.read_text().startswith(refusal + f"gateway: started, version {version}\n")
    assert job_pid(label) == second_pid
