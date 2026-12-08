# ABOUTME: Starts the phone gateway for a test: sets the ports, the watch's pace, the Tailscale lookup and status read,
# ABOUTME: the local network and the disk's pace a test needs, from the JSON file named as its one argument, and a
# ABOUTME: SIGUSR1 that holds its loop, then runs phone_gateway.main().
import json
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import phone_network  # noqa: E402
import phone_records  # noqa: E402
from local_network_outputs import NO_LOCAL_NETWORK, recorded  # noqa: E402
from tailscale_status_file import read_from  # noqa: E402

config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
REQUIRED_KEYS = {"panel_port", "pairing_port", "watch_seconds", "read_seconds", "records_write_seconds",
                 "local_read_hangs", "tailscale_status_file"}
assert set(config) == REQUIRED_KEYS, (
    f"missing {sorted(REQUIRED_KEYS - set(config))}, unknown {sorted(set(config) - REQUIRED_KEYS)}")
if config["records_write_seconds"]:
    # A disk that takes this long over each records write. Before the gateway's modules load: phone access takes
    # the function it writes with when its module does.
    write_records = phone_records.write_records

    def slow_write_records(path, records):
        time.sleep(config["records_write_seconds"])
        return write_records(path, records)

    phone_records.write_records = slow_write_records

import phone_gateway  # noqa: E402
import phone_ports  # noqa: E402
import phone_runtime  # noqa: E402
import phone_tailnet  # noqa: E402
import tailscale_cli  # noqa: E402

phone_ports.PANEL_PORT = config["panel_port"]
phone_ports.PAIRING_PORT = config["pairing_port"]
# Only a tailscale on the test's PATH: never this machine's Tailscale app.
phone_ports.TAILSCALE_PATHS = ()
phone_runtime.PHONE_WATCH_SECONDS = config["watch_seconds"]
phone_runtime.PHONE_LOCAL_SECONDS = config["watch_seconds"]
# The local network from recorded output, never this machine's scutil: no Wi-Fi or Ethernet router, so none.
phone_network.run_command = recorded(NO_LOCAL_NETWORK)
if config["local_read_hangs"]:
    # A local network read that never ends, as a command stuck past its kill would: it says when it began, beside
    # this file, and then waits on nothing that ever comes.
    def hung(*args):
        Path(sys.argv[1]).with_name("local-read-began").touch()
        threading.Event().wait()

    phone_network.run_command = hung
phone_tailnet.READ_SECONDS = config["read_seconds"]
if config["tailscale_status_file"] is not None:
    # Tailscale's status from this file, read in this process: the tailscale on the PATH is found and never run, so
    # a Mac too busy to start it within the read's 5 s takes no address away.
    tailscale_cli.read_status = read_from(Path(config["tailscale_status_file"]))


def hold_the_loop(*_):
    """On SIGUSR1, in the loop's thread: says the loop is held with loop-held, beside this file's argument, and
    runs nothing more of the loop until loop-let-go is there. Not a SIGSTOP, which any other process may undo
    with a SIGCONT: the gateway's other threads run on, and none of them accepts, answers, cancels or shuts."""
    held, let_go = (Path(sys.argv[1]).with_name(name) for name in ("loop-held", "loop-let-go"))
    held.touch()
    while not let_go.exists():
        time.sleep(0.01)
    let_go.unlink()
    held.unlink()


signal.signal(signal.SIGUSR1, hold_the_loop)
sys.exit(phone_gateway.main())
