# ABOUTME: Reads this Mac's tailnet IPv4 address, the one the phone ports listen on there, without blocking the loop.
# ABOUTME: Shares status reads, holds the last address through reads with no answer, and says why none is available.
import asyncio
import ipaddress
import time
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import phone_network
import tailscale_cli

READ_SECONDS = 5
#: How many reads in a row may give no answer before the address of the last good one goes: the third closes. The
#: gateway reads every 30 s and waits 5 s on a read, so two slow reads in a row, a minute or so of a loaded Mac,
#: keep the address, and one nothing has confirmed for about 105 s is given up.
UNANSWERED_READS = 3


class Unavailable(str, Enum):
    """Why there is no tailnet address, as the Settings row names it; the value is its wire string."""
    TAILSCALE_MISSING = "tailscale_missing"
    TAILSCALE_UNREACHABLE = "tailscale_unreachable"
    NO_IPV4 = "no_ipv4"


@dataclass(frozen=True)
class Held:
    """The address of the last good read, kept through a read that gave no answer: when that good read was (epoch
    seconds), and the unanswered read's own words."""
    since: int
    reason: str


def _required(values, key, path):
    if not isinstance(values, Mapping) or key not in values:
        raise ValueError(f"missing {path}: {values!r}")
    return values[key]


def tailnet_address(status: dict) -> ipaddress.IPv4Address:
    """A tailscale status snapshot -> this node's tailnet IPv4 address."""
    state = _required(status, "BackendState", "BackendState")
    if state != "Running":
        raise ValueError(f"BackendState must be 'Running': {state!r}")
    own_ips = _required(_required(status, "Self", "Self"), "TailscaleIPs", "Self.TailscaleIPs")
    own_addresses = {ipaddress.ip_address(value) for value in own_ips}
    ipv4 = [value for value in own_addresses if isinstance(value, ipaddress.IPv4Address)]
    if len(ipv4) != 1:
        raise ValueError(f"Self.TailscaleIPs must hold one IPv4 address: {own_ips}")
    unusable = phone_network.unusable_address(ipv4[0])
    if unusable is not None:
        raise ValueError(f"Self.TailscaleIPs holds {ipv4[0]}, which is {unusable}")
    return ipv4[0]


def _unavailable(status: dict) -> Unavailable:
    """A status object tailnet_address refused -> which state it shows, checked in the order tailnet_address checks
    it: a backend not running, then this node's IPv4 count; anything else is a status that cannot be read."""
    if status.get("BackendState") != "Running":
        return Unavailable.TAILSCALE_UNREACHABLE
    own = status.get("Self")
    if not isinstance(own, dict):
        return Unavailable.TAILSCALE_UNREACHABLE
    addresses = own.get("TailscaleIPs")
    if not isinstance(addresses, list) or not all(isinstance(value, str) for value in addresses):
        return Unavailable.TAILSCALE_UNREACHABLE
    try:
        ipv4 = [value for value in addresses if isinstance(ipaddress.ip_address(value), ipaddress.IPv4Address)]
    except ValueError:
        return Unavailable.TAILSCALE_UNREACHABLE
    if len(ipv4) != 1 or phone_network.unusable_address(ipaddress.IPv4Address(ipv4[0])) is not None:
        return Unavailable.NO_IPV4
    return Unavailable.TAILSCALE_UNREACHABLE


class TailnetReader:
    def __init__(self, binary: Path, clock=time.monotonic, wall=time.time):
        self.binary = binary
        self.clock = clock
        self.wall = wall
        self._address = None
        self._read_at = None
        self._held = None
        self._unanswered = 0
        self._reason = "not read yet"
        self._failure = None
        self._reading = None
        self._started = None

    def address(self) -> ipaddress.IPv4Address | None:
        return self._address

    def reason(self) -> str | None:
        """Why the last read gave no address, in its own words; None while there is one, a held one included."""
        return self._reason

    def failure(self) -> Unavailable | None:
        """Which unavailable state the last read showed; None before any read, after a good one and while the
        address is held."""
        return self._failure

    def held(self) -> Held | None:
        """The hold the address is kept under, when the last read gave no answer; None after a read that answered."""
        return self._held

    async def refresh(self) -> ipaddress.IPv4Address | None:
        if self._reading is not None and not self._reading.done():
            return await asyncio.shield(self._reading)
        now = self.clock()
        if self._started is not None and now - self._started < READ_SECONDS:
            return self._address
        self._started = now
        self._reading = asyncio.create_task(self._read())
        return await asyncio.shield(self._reading)

    async def _read(self) -> ipaddress.IPv4Address | None:
        status = await asyncio.to_thread(tailscale_cli.read_status, self.binary)
        if isinstance(status, tailscale_cli.NoAnswer):
            self._unanswered += 1
            if self._address is not None and self._unanswered < UNANSWERED_READS:
                self._held = Held(self._read_at, status.reason)
                return self._address
        else:
            self._unanswered = 0
        self._held = None
        if isinstance(status, (tailscale_cli.StatusUnread, tailscale_cli.NoAnswer)):
            self._address = None
            self._reason = status.reason
            self._failure = Unavailable.TAILSCALE_UNREACHABLE
        else:
            try:
                self._address = tailnet_address(status)
            except ValueError as error:
                self._address = None
                self._reason = str(error)
                self._failure = _unavailable(status)
            except Exception as error:  # noqa: BLE001 -- a field of the wrong type is a status that cannot be read
                self._address = None
                self._reason = f"{type(error).__name__}: {error}"
                self._failure = _unavailable(status)
            else:
                self._read_at = int(self.wall())
                self._reason = None
                self._failure = None
        return self._address
