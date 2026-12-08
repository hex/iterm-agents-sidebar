# ABOUTME: Decides what the address watch must do when a reading of the tailnet and the local network follows the last
# ABOUTME: one, and which addresses phone access listens on. Pure decisions only: the gateway performs the binds.
import ipaddress
from dataclasses import dataclass

import phone_network
import phone_tailnet


@dataclass(frozen=True)
class GoodRead:
    """A `tailscale status --json` read that gave a running backend and this node's tailnet IPv4."""
    address: ipaddress.IPv4Address

    def __post_init__(self):
        if not isinstance(self.address, ipaddress.IPv4Address):
            raise TypeError(f"a good read needs this node's tailnet IPv4 address: {self.address!r}")


@dataclass(frozen=True)
class HeldRead:
    """A read that gave no answer (tailscale did not end in time, or could not be run) while the last good read's
    address is still kept: that address, when it was read (epoch seconds), and the unanswered read's own words."""
    address: ipaddress.IPv4Address
    since: int
    detail: str


@dataclass(frozen=True)
class FailedRead:
    """A read that failed: tailscale missing or unreadable, its backend stopped, no IPv4, or no answer with no
    address left to keep. `detail` is the reader's own words for it, taken with the same read, so a cause is never
    told in a later read's words."""
    reason: phone_tailnet.Unavailable
    detail: str | None = None


TailnetReading = GoodRead | HeldRead | FailedRead


@dataclass(frozen=True)
class Addresses:
    """The addresses phone access listens on: this Mac's on the local network while the owner turned that
    network on, and its tailnet one while Tailscale runs."""
    local: ipaddress.IPv4Address | None
    tailnet: ipaddress.IPv4Address | None

    def listed(self) -> tuple[ipaddress.IPv4Address, ...]:
        """The addresses there are, the local one first."""
        return tuple(dict.fromkeys(address for address in (self.local, self.tailnet) if address is not None))


@dataclass(frozen=True)
class Reading:
    """One reading of the address watch: the tailnet, the local network and the networks turned on."""
    tailnet: TailnetReading
    local: phone_network.LocalNetwork | phone_network.NoLocalNetwork
    networks: tuple[phone_network.TurnedOn, ...]

    def local_on(self) -> bool:
        """Whether the owner turned on the local network this reading found."""
        return any(entry.matches(self.local) for entry in self.networks)

    def addresses(self) -> Addresses:
        local = self.local.address if self.local_on() else None
        tailnet = None if isinstance(self.tailnet, FailedRead) else self.tailnet.address
        return Addresses(local, tailnet)


@dataclass(frozen=True)
class Watch:
    """What the watch carries between readings: the addresses the ports listen on. The gateway puts back what its
    binds gave, so an address whose bind was refused is missing here and the next reading tries it again."""
    bound: Addresses = Addresses(None, None)


@dataclass(frozen=True)
class Open:
    """Addresses with nothing listening yet: bind the panel port at each."""
    addresses: Addresses


@dataclass(frozen=True)
class Listen:
    """The addresses changed while some listen: one that goes closes its listeners and ends its connections, one
    that comes binds the panel port, and the pairing port if a window is open; the rest keep running."""
    addresses: Addresses


@dataclass(frozen=True)
class Close:
    """No address is left (no turned-on network, and Tailscale stopped or its read failed): every listener closes.
    Nothing is suspended for it."""


Action = Open | Listen | Close


def step(watch: Watch, reading: Reading) -> tuple[Watch, tuple[Action, ...]]:
    """The watch after this reading, and the actions the gateway takes for it, in order."""
    addresses = reading.addresses()
    if addresses == watch.bound:
        return watch, ()
    if not addresses.listed():
        return Watch(), (Close(),)
    if not watch.bound.listed():
        return Watch(addresses), (Open(addresses),)
    return Watch(addresses), (Listen(addresses),)
