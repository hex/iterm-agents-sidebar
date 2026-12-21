# ABOUTME: Runs the phone gateway as a real process for a test, under a spare HOME short enough for its socket
# ABOUTME: paths: by its production command line, or through gateway_launcher.py with the test's ports and Tailscale.
import errno
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: The interpreter the gateway runs on: the pinned one when the suite names it, else the one running the tests,
#: outside any virtual environment, since the gateway imports only the standard library and its own modules.
GATEWAY_PYTHON = os.environ.get("AGENTS_SIDEBAR_GATEWAY_PYTHON") or sys._base_executable


@contextmanager
def spare_home():
    """A HOME of the test's own, whose link folder's socket paths fit sun_path's 104 bytes."""
    home = Path(tempfile.mkdtemp(prefix="gw-", dir="/tmp"))
    try:
        yield home
    finally:
        shutil.rmtree(home)


def link_folder(home):
    return home / ".local" / "share" / "agents-sidebar" / "link"


class Gateway:
    """One gateway process and everything it printed. With `stdout`, an fd, the gateway prints to it as to a log
    launchd opened, and `lines` stays empty."""

    def __init__(self, home, argv, env=None, stdout=None):
        self.home = home
        self.lines = []
        self.process = subprocess.Popen(
            [GATEWAY_PYTHON, "-E", "-s", *argv], env={"HOME": str(home), "PATH": os.environ["PATH"], **(env or {})},
            stdout=subprocess.PIPE if stdout is None else stdout, stderr=subprocess.STDOUT, text=True,
            start_new_session=True)
        self._reading = threading.Thread(target=self._read, daemon=True)
        self._reading.start()

    def _read(self):
        if self.process.stdout is None:
            return
        for line in self.process.stdout:
            self.lines.append(line.rstrip("\n"))

    def ended(self, seconds=10):
        """Waits for the process to end -> its exit status, everything it printed read."""
        status = self.process.wait(seconds)
        self._reading.join(seconds)
        return status

    def signal(self, number=signal.SIGTERM):
        self.process.send_signal(number)

    def kill(self, seconds=10):
        """SIGKILL to the gateway and every process it started, and the wait for all of them to be gone: a
        Tailscale read the gateway had under way outlives it otherwise, and writes into the spare HOME while the
        test removes it."""
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        status = self.ended(seconds)
        deadline = time.monotonic() + seconds
        while True:
            try:
                os.killpg(self.process.pid, 0)
            except ProcessLookupError:
                return status
            except PermissionError:
                # macOS answers EPERM for a group whose processes are still exiting; measured to end in ESRCH.
                pass
            assert time.monotonic() < deadline, f"processes of the gateway's group {self.process.pid} outlived its kill"
            time.sleep(0.01)


def production_gateway(home, env=None, stdout=None):
    """The gateway as launchd runs it: the script by its path, every path from HOME."""
    return Gateway(home, [str(ROOT / "phone_gateway.py")], env, stdout)


def lock_retry(seconds):
    """The environment that has a gateway try a held gateway.lock again every `seconds`."""
    return {"AGENTS_SIDEBAR_GATEWAY_LOCK_RETRY_SECONDS": str(seconds)}


#: Below the ports macOS (49152 up) and Linux (32768 up) give a connection or a bind that names none.
CHOSEN_PORTS = range(20000, 32768)
#: Those ports in a random order, each handed out once at most, so no two calls answer one port.
UNTRIED_PORTS = iter(random.sample(CHOSEN_PORTS, len(CHOSEN_PORTS)))


def free_port():
    """A TCP port nothing holds at any of this machine's IPv4 addresses, and one the system gives nobody by itself, so
    the test can bind it at several addresses in turn."""
    for port in UNTRIED_PORTS:
        with socket.socket() as probe:
            try:
                probe.bind(("0.0.0.0", port))
            except OSError as error:
                if error.errno != errno.EADDRINUSE:
                    raise
                continue
            return port
    raise AssertionError(f"every port in {CHOSEN_PORTS} was handed out or held by another process")


def launched_gateway(home, bin_folder, panel_port, pairing_port, watch_seconds=0.05, records_write_seconds=0,
                     local_read_hangs=False, tailscale_status_file=None):
    """The gateway through gateway_launcher.py: its two ports the test's own, its watch at the test's pace, and
    `bin_folder`, which holds the test's tailscale, first on its PATH. With `records_write_seconds`, each of its
    records writes takes that long, as on a slow disk. With `local_read_hangs`, a read of the local network never
    ends; home/local-read-began says it began. With `tailscale_status_file`, it reads Tailscale's status from that file
    in its own process and never runs the tailscale it finds."""
    config = home / "gateway-launcher.json"
    config.write_text(json.dumps({"panel_port": panel_port, "pairing_port": pairing_port,
                                  "watch_seconds": watch_seconds, "read_seconds": 0,
                                  "records_write_seconds": records_write_seconds,
                                  "local_read_hangs": local_read_hangs,
                                  "tailscale_status_file": None if tailscale_status_file is None
                                  else str(tailscale_status_file)}))
    return Gateway(home, [str(ROOT / "tests" / "gateway_launcher.py"), str(config)],
                   env={"PATH": f"{bin_folder}:{os.environ['PATH']}"})
