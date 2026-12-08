# ABOUTME: Answers the gateway's read of Tailscale's status from a file, in the gateway's own process, for a run on a
# ABOUTME: Mac too busy to start a tailscale stand-in within the read's 5 s.
import json
from pathlib import Path


def read_from(path: Path):
    """A tailscale_cli.read_status that answers what `path` holds at each read and starts no process."""
    def read_status(binary, timeout=5.0):
        return json.loads(path.read_text(encoding="utf-8"))
    return read_status
