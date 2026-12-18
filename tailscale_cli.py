# ABOUTME: Reads a Tailscale status object using the gateway's inherited environment.
# ABOUTME: Tells no answer from an answer with no status, never treating exit zero as proof; opens the download page.
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StatusUnread:
    """Tailscale answered, but with no status object: a failed exit, or output that is no JSON object."""
    reason: str


@dataclass(frozen=True)
class NoAnswer:
    """Tailscale gave no answer: the command did not end within its limit, or could not be run."""
    reason: str


def _first_line(output: bytes) -> str:
    lines = output.decode("utf-8", errors="replace").splitlines()
    return lines[0][:200] if lines else ""


def read_status(binary: Path, timeout: float = 5.0) -> dict | StatusUnread | NoAnswer:
    try:
        result = subprocess.run([str(binary), "status", "--json"], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return NoAnswer(f"{binary} timed out after {timeout:g} s")
    except OSError as error:
        return NoAnswer(f"{binary} not run: {error}")
    if result.returncode != 0:
        return StatusUnread(f"{binary} exited {result.returncode}: {_first_line(result.stderr)}")
    try:
        status = json.loads(result.stdout)
    except (ValueError, UnicodeDecodeError):
        return StatusUnread(f"{binary} printed no JSON object: {_first_line(result.stdout or result.stderr)}")
    if not isinstance(status, dict):
        return StatusUnread(f"{binary} printed no JSON object: {_first_line(result.stdout or result.stderr)}")
    return status


#: Tailscale's download page, which the Settings row's button opens: a fixed address, never the page's.
DOWNLOAD_URL = "https://tailscale.com/download"
OPEN_TIMEOUT = 5


@dataclass(frozen=True)
class Opened:
    pass


@dataclass(frozen=True)
class NotOpened:
    reason: str


def open_download() -> Opened | NotOpened:
    """Opens Tailscale's download page in the default browser."""
    try:
        subprocess.run(["open", DOWNLOAD_URL], check=True, timeout=OPEN_TIMEOUT, capture_output=True, text=True)
    except subprocess.CalledProcessError as failed:
        return NotOpened(f"could not open {DOWNLOAD_URL}: {failed.stderr.strip()}")
    except (subprocess.TimeoutExpired, OSError) as failed:
        return NotOpened(f"could not open {DOWNLOAD_URL}: {failed}")
    return Opened()
