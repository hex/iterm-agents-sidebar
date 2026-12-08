# ABOUTME: scutil output recorded on a Mac with the reader's own argv and input, its addresses swapped for RFC 5737
# ABOUTME: ones, made-up hardware address, hash and service ids, and a runner that answers the reader's commands with them.
import phone_network

#: What the reader writes to scutil to list the services that have IPv4.
LIST_INPUT = "list State:/Network/Service/[^/]+/IPv4\n"

#: The four services' IPv4 state, recorded on 2026-12-02 on a Mac whose full-tunnel VPN (utun8) holds the default
#: route, with `show State:/Network/Service/<id>/IPv4`, in the order `list` printed their keys. A USB Ethernet
#: (en11) with a link-local address and no router:
EN11 = ("0A1B2C3D-0000-4000-8000-000000000011", """<dictionary> {
  AdditionalRoutes : <array> {
    0 : <dictionary> {
      DestinationAddress : 203.0.113.20
      SubnetMask : 255.255.255.255
    }
  }
  Addresses : <array> {
    0 : 203.0.113.20
  }
  ConfirmedInterfaceName : en11
  InterfaceName : en11
  SubnetMasks : <array> {
    0 : 255.255.0.0
  }
}""")

#: The full-tunnel VPN:
UTUN8 = ("0A1B2C3D-0000-4000-8000-000000000008", """<dictionary> {
  AdditionalRoutes : <array> {
    0 : <dictionary> {
      DestinationAddress : 198.51.100.60
      GatewayAddress : 198.51.100.60
      SubnetMask : 255.255.255.255
    }
  }
  Addresses : <array> {
    0 : 198.51.100.60
  }
  InterfaceName : utun8
  Router : 198.51.100.60
  ServerAddress : 127.0.0.1
}""")

#: Tailscale:
UTUN4 = ("0A1B2C3D-0000-4000-8000-000000000004", """<dictionary> {
  AdditionalRoutes : <array> {
    0 : <dictionary> {
      DestinationAddress : 203.0.113.0
      SubnetMask : 255.192.0.0
    }
    1 : <dictionary> {
      DestinationAddress : 192.0.2.0
      SubnetMask : 255.255.255.0
    }
    2 : <dictionary> {
      DestinationAddress : 203.0.113.22
      SubnetMask : 255.255.255.255
    }
  }
  Addresses : <array> {
    0 : 203.0.113.13
  }
  InterfaceName : utun4
  Router : 203.0.113.13
  ServerAddress : 127.0.0.1
}""")

#: The Wi-Fi, whose network signature names its router's IP and hardware address:
EN0 = ("0A1B2C3D-0000-4000-8000-000000000000", """<dictionary> {
  ARPResolvedHardwareAddress : 02:00:5e:10:00:01
  ARPResolvedIPAddress : 192.0.2.30
  AdditionalRoutes : <array> {
    0 : <dictionary> {
      DestinationAddress : 192.0.2.40
      SubnetMask : 255.255.255.255
    }
    1 : <dictionary> {
      DestinationAddress : 203.0.113.0
      SubnetMask : 255.255.0.0
    }
  }
  Addresses : <array> {
    0 : 192.0.2.40
  }
  ConfirmedInterfaceName : en0
  InterfaceName : en0
  NetworkSignature : IPv4.Router=192.0.2.30;IPv4.RouterHardwareAddress=02:00:5e:10:00:01
  NetworkSignatureHash : <data> 0x00112233445566778899aabbccddeeff00112233
  Router : 192.0.2.30
  SubnetMasks : <array> {
    0 : 255.255.255.0
  }
}""")

#: Derived from EN0: a second Wi-Fi or Ethernet (en7) on another router, for a Mac with two.
EN7 = ("0A1B2C3D-0000-4000-8000-000000000007",
       EN0[1].replace("en0", "en7").replace("192.0.2.", "198.51.100.").replace("02:00:5e:10:00:01", "02:00:5e:10:00:02"))
#: The recorded services in the order scutil listed them.
RECORDED = (EN11, UTUN8, UTUN4, EN0)

#: `scutil --nwi` recorded on 2026-12-02 on the same Mac: the VPN's utun8 first, the Wi-Fi after it.
NWI_THROUGH_VPN = """Network information

IPv4 network interface information
   utun8 : flags      : 0x5 (IPv4,DNS)
           address    : 198.51.100.60
           VPN server : 127.0.0.1
           reach      : 0x00000003 (Reachable,Transient Connection)
     en0 : flags      : 0x5 (IPv4,DNS)
           address    : 192.0.2.40
           reach      : 0x00000002 (Reachable)

   REACH : flags 0x00000003 (Reachable,Transient Connection)

IPv6 network interface information
   No IPv6 states found


   REACH : flags 0x00000000 (Not Reachable)

Network interfaces: utun8 en0 utun4
"""
#: Derived from NWI_THROUGH_VPN with en7 added: listed after en0 in one, before it in the other.
_EN7_LINES = """     en7 : flags      : 0x5 (IPv4,DNS)
           address    : 198.51.100.40
           reach      : 0x00000002 (Reachable)
"""
_EN0_LINES = NWI_THROUGH_VPN[NWI_THROUGH_VPN.index("     en0 :"):NWI_THROUGH_VPN.index("\n\n   REACH") + 1]
NWI_EN0_FIRST = (NWI_THROUGH_VPN.replace(_EN0_LINES, _EN0_LINES + _EN7_LINES)
                 .replace("utun8 en0 utun4", "utun8 en0 en7 utun4"))
NWI_EN7_FIRST = (NWI_THROUGH_VPN.replace(_EN0_LINES, _EN7_LINES + _EN0_LINES)
                 .replace("utun8 en0 utun4", "utun8 en7 en0 utun4"))

ROUTER_HARDWARE = "02:00:5e:10:00:01"

#: `show Setup:/Network/HostNames` recorded on 2026-12-02, its name swapped for a made-up one: this Mac's local
#: hostname as configd keeps it, without .local.
HOSTNAMES = """<dictionary> {
  LocalHostName : example
}
"""
SHOW_HOSTNAMES = ((phone_network.SCUTIL,), "show Setup:/Network/HostNames\n")

LIST = ((phone_network.SCUTIL,), LIST_INPUT)
NWI = ((phone_network.SCUTIL, "--nwi"), None)


def show(services):
    """The reader's show command for `services`, (id, answer) pairs in list order."""
    return (phone_network.SCUTIL,), "".join(f"show State:/Network/Service/{key}/IPv4\n" for key, _ in services)


def services_answers(services):
    """scutil's answers to the reader's list and show commands on a Mac with `services`, in the formats recorded, and
    to the hostname's read."""
    if not services:
        return {LIST: (0, "  no keys.\n"), SHOW_HOSTNAMES: (0, HOSTNAMES)}
    listed = "".join(f"  subKey [{index}] = State:/Network/Service/{key}/IPv4\n" for index, (key, _) in enumerate(services))
    return {LIST: (0, listed), show(services): (0, "".join(answer + "\n" for _, answer in services)),
            SHOW_HOSTNAMES: (0, HOSTNAMES)}


#: The Mac on its Wi-Fi behind its VPN, as recorded.
ON_ROUTER = services_answers(RECORDED)
#: Derived: the same Mac with its Wi-Fi off, so only the VPN, Tailscale and the routerless en11 have IPv4.
NO_LOCAL_NETWORK = services_answers((EN11, UTUN8, UTUN4))


def recorded(outputs):
    """A runner for phone_network.read_local_network that answers each command from `outputs`, (argv, input) ->
    (exit, text), and fails the test on any other command."""
    def run(argv, seconds, stdin):
        key = (tuple(argv), stdin)
        assert key in outputs, f"the reader ran {argv} with {stdin!r}, which no recording answers"
        code, text = outputs[key]
        return phone_network.Ran(code, text)
    return run
