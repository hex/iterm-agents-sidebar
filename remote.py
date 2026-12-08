# ABOUTME: Remote Control on a Claude session's card: reads each session's state file for whether its bridge is
# ABOUTME: connected, and says once per process when a state file is not what Claude Code writes.
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path

SESSIONS_DIR = Path(os.path.expanduser("~/.claude/sessions"))
STATE_MAX = 64 * 1024


@dataclass(frozen=True)
class Reading:
    #: "on", "off" or "unknown".
    state: str
    at: float
    fault: str | None = None


def read_state(path, pid, now):
    """One session's Remote Control from its state file. A missing file reads unknown with no fault; a file that is
    not what Claude Code writes reads unknown with the fault named."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return Reading("unknown", now)
    except OSError as error:
        return Reading("unknown", now, f"cannot open: {error.strerror}")
    with os.fdopen(descriptor, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode):
            return Reading("unknown", now, "not a plain file")
        if info.st_size > STATE_MAX:
            return Reading("unknown", now, f"{info.st_size} bytes, over {STATE_MAX}")
        try:
            value = json.loads(f.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return Reading("unknown", now, "not whole JSON")
    if not isinstance(value, dict):
        return Reading("unknown", now, "not a JSON object")
    if value.get("pid") != pid:
        return Reading("unknown", now, f"pid {value.get('pid')!r}, not {pid}")
    bridge = value.get("bridgeSessionId")
    if bridge is None:
        return Reading("off", now)
    if isinstance(bridge, str) and bridge:
        return Reading("on", now)
    return Reading("unknown", now, f"bridgeSessionId {bridge!r}")


def read_all(directory, pids, now):
    """pane -> its Reading, from the state file of the pane's agent pid."""
    return {pane: read_state(Path(directory) / f"{pid}.json", pid, now) for pane, pid in pids.items()}


class Faults:
    """Which state-file faults were already logged, by agent pid and fault, so each is said once."""

    def __init__(self):
        self.said = set()

    def new(self, readings, pids):
        """-> a log line for each fault in `readings` not said before. `pids` maps each pane to its agent pid."""
        lines = []
        for pane, reading in readings.items():
            pid = pids[pane]
            if reading.fault and (pid, reading.fault) not in self.said:
                self.said.add((pid, reading.fault))
                lines.append(f"remote control: {SESSIONS_DIR}/{pid}.json: {reading.fault}")
        return lines
