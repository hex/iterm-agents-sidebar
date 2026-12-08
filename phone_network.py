# ABOUTME: Reads the local network of this Mac's Wi-Fi or Ethernet from configd through scutil, VPN or not: its router,
# ABOUTME: the router's hardware address and this Mac's IPv4 address there; and the networks the owner turned on.
import ipaddress
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

SCUTIL = "/usr/sbin/scutil"
#: scutil's command that lists every network service with IPv4 state.
LIST_SERVICES = "list State:/Network/Service/[^/]+/IPv4\n"
#: scutil's command that shows this Mac's local hostname as configd keeps it, without .local.
SHOW_HOSTNAMES = "show Setup:/Network/HostNames\n"
#: One DNS label: letters, digits and hyphens, 1 to 63 of them, with no hyphen at either end.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_ONE_LABEL = re.compile(_LABEL)
_LOCAL_HOSTNAME = re.compile(rf"(?:{_LABEL}\.)+local")
#: How long the commands of one read may take together, well inside the 5 s the daemon waits on the gateway for
#: Turn on, which reads first; past it the read fails.
READ_SECONDS = 2
#: A hardware address as the settings file and the row keep it, and as configd prints a router's in a network
#: signature: six two-digit lowercase hex octets.
HARDWARE = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}")
#: Wi-Fi and Ethernet: a VPN's utun, ipsec or ppp interface, a bridge and every other kind are not a local network.
_PHYSICAL = re.compile(r"en[0-9]+")
_SERVICE_KEY = re.compile(r"  subKey \[(?P<index>[0-9]+)\] = (?P<key>State:/Network/Service/[^/\s]+/IPv4)")
_FIELD = re.compile(r"  (?P<name>[A-Za-z0-9]+) : (?P<value>.*)")
_ITEM = re.compile(r"    [0-9]+ : (?P<value>.*)")
#: An interface's first line in scutil --nwi, then the lines that may follow it.
_NWI_INTERFACE = re.compile(r" *(?P<name>[a-z]+[0-9]+) : flags +: 0x[0-9a-f]+ \([^)]*\)")
_NWI_DETAIL = re.compile(r" {11}[A-Za-z][A-Za-z ]* : \S.*")
_NWI_REACH = re.compile(r"   REACH : flags 0x[0-9a-f]{8} \([^)]*\)")
_NWI_NONE = "   No IPv4 states found"
#: An unreadable service's interface, found without reading the rest of it.
_INTERFACE_LINE = re.compile(r"  InterfaceName : (?P<name>\S+)")


@dataclass(frozen=True)
class LocalNetwork:
    """The network of this Mac's Wi-Fi or Ethernet: its router, known by its IP and hardware address, the interface
    that reaches it, and this Mac's IPv4 address on that interface."""
    router: ipaddress.IPv4Address
    hardware: str
    interface: str
    address: ipaddress.IPv4Address


@dataclass(frozen=True)
class NoLocalNetwork:
    """A read that found no local network, or failed; `cause` is the row's words for why."""
    cause: str


@dataclass(frozen=True)
class NoHostname:
    """A hostname read that found no usable name, or failed; `cause` says why."""
    cause: str


@dataclass(frozen=True)
class Ran:
    """A command that ran: its exit status and what it printed, stderr after stdout."""
    code: int
    text: str


@dataclass(frozen=True)
class NotRan:
    """A command that could not run, or did not end within the time the read had left for it."""
    reason: str


def _named(argv: list[str]) -> str:
    """A command as a cause names it: `scutil`, `scutil --nwi`."""
    return " ".join([argv[0].rsplit("/", 1)[-1], *argv[1:]])


def _out_of_time(argv: list[str], verb: str) -> NotRan:
    return NotRan(f"{_named(argv)} {verb}: the local network read takes at most {READ_SECONDS} s")


def run_command(argv: list[str], seconds: float, stdin: str | None) -> Ran | NotRan:
    """Runs one command as argv, `stdin` written to it (nothing when None), in the C locale, within `seconds`."""
    try:
        done = subprocess.run(argv, input=stdin, stdin=subprocess.DEVNULL if stdin is None else None,
                              capture_output=True, text=True, errors="replace", timeout=seconds,
                              env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C"})
    except subprocess.TimeoutExpired:
        return _out_of_time(argv, "did not answer")
    except OSError as error:
        return NotRan(f"{_named(argv)} could not run: {error}")
    return Ran(done.returncode, done.stdout + done.stderr)


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "no output")


def parse_service_keys(text: str) -> list[str] | NoLocalNetwork:
    """scutil's answer to LIST_SERVICES -> the services' IPv4 state keys, in the order it printed them."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return NoLocalNetwork("scutil printed no output for the network services")
    if lines == ["  no keys."]:
        return []
    keys = []
    for line in lines:
        listed = _SERVICE_KEY.fullmatch(line)
        if listed is None or int(listed["index"]) != len(keys):
            return NoLocalNetwork(f"scutil listed {line.strip()[:80]!r} among the network services")
        keys.append(listed["key"])
    return keys


def split_answers(text: str) -> list[list[str] | None] | NoLocalNetwork:
    """scutil's answers to one show per service -> each service's lines inside its outer braces, in order; None for
    a service gone since the list. Only this framing is strict here: a service's own lines are read apart."""
    lines, answers, at = text.splitlines(), [], 0
    while at < len(lines):
        line = lines[at]
        at += 1
        if line == "  No such key":
            answers.append(None)
            continue
        if line != "<dictionary> {":
            return NoLocalNetwork(f"scutil printed {line.strip()[:80]!r} for a network service")
        try:
            end = lines.index("}", at)
        except ValueError:
            return NoLocalNetwork("scutil printed a network service that does not end")
        answers.append(lines[at:end])
        at = end + 1
    return answers


def parse_service(lines: list[str]) -> dict | str:
    """One service's lines inside its outer braces -> its top-level fields, an array as the list of its items; or
    why they cannot be read, as words that follow "<interface>'s state"."""
    fields, depth, array = {}, 0, None
    for line in lines:
        if depth == 0:
            field = _FIELD.fullmatch(line)
            if field is None:
                return f"holds {line.strip()[:80]!r}"
            if field["name"] in fields:
                return f"names {field['name']} twice"
            if field["value"].endswith(" {"):
                depth, array = 1, field["name"] if field["value"] == "<array> {" else None
                if array is not None:
                    fields[array] = []
            else:
                fields[field["name"]] = field["value"]
        elif line.strip() == "}":
            depth -= 1
        elif line.endswith(" {"):
            depth += 1
        elif depth == 1 and array is not None:
            item = _ITEM.fullmatch(line)
            if item is None:
                return f"holds {line.strip()[:80]!r}"
            fields[array].append(item["value"])
    if depth != 0:
        return "does not close what it opens"
    return fields


def parse_nwi(text: str) -> list[str] | NoLocalNetwork:
    """`scutil --nwi`'s output -> the interfaces of its IPv4 list, in the order it lists them; its IPv6 list is not
    read. Every line of the IPv4 list must be one scutil prints there."""
    lines = text.splitlines()
    try:
        start = lines.index("IPv4 network interface information")
        end = lines.index("IPv6 network interface information", start)
    except ValueError:
        return NoLocalNetwork(f"scutil --nwi printed no IPv4 interface list: {_first_line(text)}")
    names = []
    for line in lines[start + 1:end]:
        interface = _NWI_INTERFACE.fullmatch(line)
        if interface is not None:
            names.append(interface["name"])
        elif not (line == "" or line == _NWI_NONE or _NWI_REACH.fullmatch(line) or
                  (names and _NWI_DETAIL.fullmatch(line))):
            return NoLocalNetwork(f"scutil --nwi printed {line.strip()[:80]!r} among its IPv4 interfaces")
    return names


def _router(interface: str, fields: dict) -> tuple[ipaddress.IPv4Address, str] | str:
    """The router a service's network signature names, its IP and hardware address; or why it names none."""
    signature = fields.get("NetworkSignature")
    if signature is None:
        return f"{interface} names no router"
    parts = {}
    for part in signature.split(";"):
        name, equals, value = part.partition("=")
        if not equals or name in parts:
            return f"{interface} has a network signature of {signature[:120]!r}"
        parts[name] = value
    if "IPv4.Router" not in parts:
        return f"{interface} names no router"
    named = parts["IPv4.Router"]
    try:
        router = ipaddress.IPv4Address(named)
    except ValueError:
        return f"{interface} names a router of {named[:40]!r}"
    if "Router" in fields and fields["Router"] != named:
        return f"{interface} names the router {named} in its signature and {fields['Router'][:40]} as its Router"
    hardware = parts.get("IPv4.RouterHardwareAddress")
    if hardware is None:
        return f"{interface} names no hardware address for its router"
    if not HARDWARE.fullmatch(hardware):
        return f"{interface} names a router hardware address of {hardware[:40]!r}"
    if hardware == "00:00:00:00:00:00":
        kind = "all zeros"
    elif hardware == "ff:ff:ff:ff:ff:ff":
        kind = "the broadcast address"
    elif int(hardware[:2], 16) & 1:
        kind = "a multicast address"
    else:
        return router, hardware
    return f"{interface} names {hardware} as its router's hardware address, which is {kind}"


def unusable_address(address: ipaddress.IPv4Address) -> str | None:
    """Why the phone ports cannot listen at this address, read as one of this Mac's own: a bind at the unspecified
    address listens on every address, one at a multicast address on none of this Mac's. None when they can."""
    if address.is_unspecified:
        return "the unspecified address"
    if address.is_multicast:
        return "a multicast address"
    return None


def _address(interface: str, fields: dict, router: ipaddress.IPv4Address) -> ipaddress.IPv4Address | str:
    """This Mac's one IPv4 address in the router's subnet, from the service's Addresses and SubnetMasks; or why
    there is none."""
    addresses, masks = fields.get("Addresses"), fields.get("SubnetMasks")
    if not isinstance(addresses, list) or not isinstance(masks, list):
        return f"{interface} has no list of IPv4 addresses and subnet masks"
    if len(addresses) != len(masks):
        return f"{interface} has {len(addresses)} IPv4 addresses and {len(masks)} subnet masks"
    found = []
    for address, mask in zip(addresses, masks):
        try:
            own = ipaddress.IPv4Interface(f"{address}/{mask}")
        except ValueError:
            return f"{interface} has an address {address[:40]!r} with a netmask of {mask[:40]!r}"
        if router in own.network and own.ip != router:
            unusable = unusable_address(own.ip)
            if unusable is not None:
                return f"{interface} has the address {own.ip}, which is {unusable}"
            found.append(own.ip)
    if len(found) != 1:
        held = "no IPv4 address" if not found else f"{len(found)} IPv4 addresses"
        return f"{interface} has {held} in the subnet of the router {router}"
    return found[0]


def _wi_fi_or_ethernet(lines: list[str]) -> tuple[str | None, LocalNetwork | str | None]:
    """One service's lines -> its interface (None when unknown) and, for Wi-Fi or Ethernet or an interface that
    cannot be told, the network it reads or why it is passed over; None for any other kind."""
    fields = parse_service(lines)
    if isinstance(fields, str):
        named = [found["name"] for found in map(_INTERFACE_LINE.fullmatch, lines) if found]
        interface = named[0] if len(set(named)) == 1 else None
        if interface is not None and not _PHYSICAL.fullmatch(interface):
            return interface, None
        return interface, f"{interface or 'a service'}'s state {fields}"
    interface = fields.get("InterfaceName")
    if interface is None or not _PHYSICAL.fullmatch(interface):
        return interface, None
    router = _router(interface, fields)
    if isinstance(router, str):
        return interface, router
    address = _address(interface, fields, router[0])
    if isinstance(address, str):
        return interface, address
    return interface, LocalNetwork(router[0], router[1], interface, address)


def read_local_network(run: Callable[[list[str], float, str | None], Ran | NotRan] | None = None
                       ) -> LocalNetwork | NoLocalNetwork:
    """The local network of this Mac's Wi-Fi or Ethernet, as configd holds it: a service whose interface is en<N>
    and whose network signature names its router's IP and hardware address; of several, the first in `scutil
    --nwi`'s order. A service that cannot be read is passed over, and why is said only when none is left. A VPN
    that holds the default route does not hide the network. Its commands share READ_SECONDS. `run` runs one
    command within the seconds given, with what to write to it; run_command, looked up at each call, when none is
    given."""
    run_one = run or run_command
    deadline = monotonic() + READ_SECONDS

    def run(argv, stdin=None):
        left = deadline - monotonic()
        if left <= 0:
            return _out_of_time(argv, "did not run")
        ran = run_one(argv, left, stdin)
        if isinstance(ran, Ran) and ran.code != 0:
            return NotRan(f"{_named(argv)} failed: {_first_line(ran.text)}")
        return ran

    listed = run([SCUTIL], LIST_SERVICES)
    if isinstance(listed, NotRan):
        return NoLocalNetwork(listed.reason)
    keys = parse_service_keys(listed.text)
    if isinstance(keys, NoLocalNetwork):
        return keys
    if not keys:
        return NoLocalNetwork("no network service has an IPv4 address")
    shown = run([SCUTIL], "".join(f"show {key}\n" for key in keys))
    if isinstance(shown, NotRan):
        return NoLocalNetwork(shown.reason)
    answers = split_answers(shown.text)
    if isinstance(answers, NoLocalNetwork):
        return answers
    if len(answers) != len(keys):
        return NoLocalNetwork(f"scutil answered {len(answers)} of {len(keys)} services")
    read = [_wi_fi_or_ethernet(lines) for lines in answers if lines is not None]
    networks = [network for _, network in read if isinstance(network, LocalNetwork)]
    passed = [network for _, network in read if isinstance(network, str)]
    if not networks:
        if passed:
            return NoLocalNetwork("; ".join(passed))
        names = [interface[:20] for interface, _ in read if interface is not None]
        if not names:
            return NoLocalNetwork("no network service has an IPv4 address")
        return NoLocalNetwork(f"no Wi-Fi or Ethernet interface is up, only {', '.join(names)}")
    if len(networks) > 1:
        ordered = run([SCUTIL, "--nwi"])
        if isinstance(ordered, NotRan):
            return NoLocalNetwork(ordered.reason)
        order = parse_nwi(ordered.text)
        if isinstance(order, NoLocalNetwork):
            return order
        networks = sorted((network for network in networks if network.interface in order),
                          key=lambda network: order.index(network.interface))
        if not networks:
            return NoLocalNetwork("scutil --nwi lists none of the Wi-Fi or Ethernet interfaces with a router")
    return networks[0]


def is_local_hostname(hostname) -> bool:
    """Whether `hostname` is DNS labels ending in .local, at most 253 characters."""
    return isinstance(hostname, str) and len(hostname) <= 253 and _LOCAL_HOSTNAME.fullmatch(hostname) is not None


def read_local_hostname(run: Callable[[list[str], float, str | None], Ran | NotRan] | None = None
                        ) -> str | NoHostname:
    """This Mac's .local hostname: LocalHostName under Setup:/Network/HostNames in configd, one DNS label, with .local
    after it, read through scutil within READ_SECONDS. `run` runs one command as read_local_network's does."""
    ran = (run or run_command)([SCUTIL], READ_SECONDS, SHOW_HOSTNAMES)
    if isinstance(ran, NotRan):
        return NoHostname(ran.reason)
    if ran.code != 0:
        return NoHostname(f"scutil failed: {_first_line(ran.text)}")
    lines = [line for line in ran.text.splitlines() if line.strip()]
    if not lines:
        return NoHostname("scutil printed nothing for Setup:/Network/HostNames")
    if lines == ["  No such key"]:
        return NoHostname("configd holds no Setup:/Network/HostNames")
    if len(lines) < 2 or lines[0] != "<dictionary> {" or lines[-1] != "}":
        return NoHostname(f"scutil printed {lines[0].strip()[:80]!r} for Setup:/Network/HostNames")
    fields = {}
    for line in lines[1:-1]:
        field = _FIELD.fullmatch(line)
        if field is None:
            return NoHostname(f"scutil printed {line.strip()[:80]!r} for Setup:/Network/HostNames")
        if field["name"] in fields:
            return NoHostname(f"Setup:/Network/HostNames names {field['name']} twice")
        fields[field["name"]] = field["value"]
    name = fields.get("LocalHostName")
    if name is None:
        return NoHostname("Setup:/Network/HostNames holds no LocalHostName")
    if _ONE_LABEL.fullmatch(name) is None:
        return NoHostname(f"LocalHostName is not one DNS label: {name[:80]!r}")
    return f"{name}.local"


def parse_pair(value) -> tuple[str, ipaddress.IPv4Address] | None:
    """A Turn on or Turn off body, {"hardware", "router"} as the row showed them -> the pair, or None for anything
    else."""
    if not isinstance(value, dict) or set(value) != {"hardware", "router"}:
        return None
    hardware, router = value["hardware"], value["router"]
    if not (isinstance(hardware, str) and HARDWARE.fullmatch(hardware) and isinstance(router, str)):
        return None
    try:
        address = ipaddress.IPv4Address(router)
    except ValueError:
        return None
    return (hardware, address) if str(address) == router else None


@dataclass(frozen=True)
class TurnedOn:
    """A network the owner turned on: its router's hardware and IP address, and when (epoch seconds)."""
    hardware: str
    router: ipaddress.IPv4Address
    since: int

    def matches(self, local: LocalNetwork | NoLocalNetwork) -> bool:
        """Whether `local` is this network: both of its router's addresses match."""
        return isinstance(local, LocalNetwork) and (local.hardware, local.router) == (self.hardware, self.router)

    def wire(self) -> dict:
        return {"hardware": self.hardware, "router": str(self.router), "since": self.since}


def turned_on(value) -> TurnedOn | None:
    """One entry of phone_networks as the settings file keeps it -> TurnedOn, or None for anything else."""
    if not isinstance(value, dict) or set(value) != {"hardware", "router", "since"}:
        return None
    pair = parse_pair({"hardware": value["hardware"], "router": value["router"]})
    since = value["since"]
    if pair is None or not isinstance(since, int) or isinstance(since, bool) or since < 0:
        return None
    return TurnedOn(pair[0], pair[1], since)


def turned_on_list(value) -> list[TurnedOn] | None:
    """phone_networks as the settings file keeps it -> its entries, a repeated pair kept once at its first place;
    None when it is not a list or any entry is malformed."""
    if not isinstance(value, list):
        return None
    entries = [turned_on(item) for item in value]
    if any(entry is None for entry in entries):
        return None
    kept = {}
    for entry in entries:
        kept.setdefault((entry.hardware, entry.router), entry)
    return list(kept.values())
