# ABOUTME: Reads the local network from scutil output recorded on a real Mac, never by running it, and checks which
# ABOUTME: networks the owner turned on match it.
import ipaddress

import phone_network
import pytest
from local_network_outputs import (EN0, EN7, EN11, HOSTNAMES, LIST, NO_LOCAL_NETWORK, NWI, NWI_EN0_FIRST, NWI_EN7_FIRST,
                                   NWI_THROUGH_VPN, ON_ROUTER, RECORDED, ROUTER_HARDWARE, SHOW_HOSTNAMES, UTUN4, UTUN8,
                                   recorded, services_answers, show)

ROUTER = ipaddress.IPv4Address("192.0.2.30")
WI_FI = phone_network.LocalNetwork(ROUTER, ROUTER_HARDWARE, "en0", ipaddress.IPv4Address("192.0.2.40"))


def test_behind_a_vpn_holding_the_default_route_the_wi_fis_router_hardware_address_and_this_macs_address_are_read():
    assert phone_network.read_local_network(recorded(ON_ROUTER)) == WI_FI


def test_a_mac_with_no_wi_fi_or_ethernet_router_is_no_local_network_naming_what_it_has():
    assert phone_network.read_local_network(recorded(NO_LOCAL_NETWORK)) == phone_network.NoLocalNetwork(
        "en11 names no router")
    assert phone_network.read_local_network(recorded(services_answers((UTUN8, UTUN4)))) == \
        phone_network.NoLocalNetwork("no Wi-Fi or Ethernet interface is up, only utun8, utun4")
    assert phone_network.read_local_network(recorded(services_answers(()))) == phone_network.NoLocalNetwork(
        "no network service has an IPv4 address")


def test_of_two_wi_fi_or_ethernet_networks_the_one_scutil_nwi_lists_first_is_read():
    services = (EN7, EN11, UTUN8, UTUN4, EN0)
    en7 = phone_network.LocalNetwork(ipaddress.IPv4Address("198.51.100.30"), "02:00:5e:10:00:02", "en7",
                                     ipaddress.IPv4Address("198.51.100.40"))
    assert phone_network.read_local_network(recorded({**services_answers(services), NWI: (0, NWI_EN0_FIRST)})) == WI_FI
    assert phone_network.read_local_network(recorded({**services_answers(services), NWI: (0, NWI_EN7_FIRST)})) == en7


def test_a_service_gone_between_the_list_and_its_show_is_passed_over():
    outputs = dict(ON_ROUTER)
    code, text = outputs[show(RECORDED)]
    outputs[show(RECORDED)] = (code, text.replace(EN11[1] + "\n", "  No such key\n"))
    assert phone_network.read_local_network(recorded(outputs)) == WI_FI


def test_an_answer_short_of_a_service_and_a_command_that_did_not_run_are_each_no_local_network_with_their_words():
    outputs = dict(ON_ROUTER)
    code, text = outputs[show(RECORDED)]
    outputs[show(RECORDED)] = (code, text.replace(EN0[1] + "\n", ""))
    assert phone_network.read_local_network(recorded(outputs)) == phone_network.NoLocalNetwork(
        "scutil answered 3 of 4 services")
    assert phone_network.read_local_network(lambda argv, seconds, stdin: phone_network.NotRan("scutil did not answer")) \
        == phone_network.NoLocalNetwork("scutil did not answer")


def test_one_deadline_covers_the_commands_of_a_read(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(phone_network, "monotonic", lambda: now[0])
    given = []
    outputs = {**services_answers((EN7, EN11, UTUN8, UTUN4, EN0)), NWI: (0, NWI_EN0_FIRST)}

    def taking(step):
        def run(argv, seconds, stdin):
            given.append(((tuple(argv), stdin), seconds))
            now[0] += step
            return recorded(outputs)(argv, seconds, stdin)
        return run

    # Each command has what the ones before it left of the 2 s.
    listed, shown = LIST, show((EN7, EN11, UTUN8, UTUN4, EN0))
    assert phone_network.read_local_network(taking(0.5)) == WI_FI
    assert given == [(listed, 2), (shown, 1.5), (NWI, 1)]
    # Two commands that take it all leave the third unrun.
    given.clear()
    assert phone_network.read_local_network(taking(1)) == phone_network.NoLocalNetwork(
        "scutil --nwi did not run: the local network read takes at most 2 s")
    assert given == [(listed, 2), (shown, 1)]


def test_a_wi_fi_with_no_address_in_its_routers_subnet_is_no_local_network():
    elsewhere = services_answers((EN11, UTUN8, UTUN4, (EN0[0], EN0[1].replace("    0 : 192.0.2.40", "    0 : 198.51.100.7"))))
    assert phone_network.read_local_network(recorded(elsewhere)) == phone_network.NoLocalNetwork(
        "en11 names no router; en0 has no IPv4 address in the subnet of the router 192.0.2.30")


def test_a_network_is_turned_on_only_when_both_its_router_hardware_and_ip_address_match():
    local = phone_network.read_local_network(recorded(ON_ROUTER))
    same = phone_network.TurnedOn(ROUTER_HARDWARE, ROUTER, 1796126400)
    other_ip = phone_network.TurnedOn(ROUTER_HARDWARE, ipaddress.IPv4Address("198.51.100.30"), 1796126400)
    other_hardware = phone_network.TurnedOn("02:00:5e:10:00:02", ROUTER, 1796126400)
    assert [entry.matches(local) for entry in (same, other_ip, other_hardware)] == [True, False, False]
    assert same.matches(phone_network.NoLocalNetwork("en11 names no router")) is False


def changed(service, old, new):
    """A recorded service's answer with one piece of it changed, which must be there."""
    key, answer = service
    assert old in answer, old
    return key, answer.replace(old, new)


def read(*services, nwi=None):
    outputs = services_answers(services)
    if nwi is not None:
        outputs[NWI] = nwi
    return phone_network.read_local_network(recorded(outputs))


def no(cause):
    return phone_network.NoLocalNetwork(cause)


SIGNED_HARDWARE = "IPv4.RouterHardwareAddress=02:00:5e:10:00:01"
EN0_ADDRESSES = "  Addresses : <array> {\n    0 : 192.0.2.40\n  }"
EN0_MASKS = "  SubnetMasks : <array> {\n    0 : 255.255.255.0\n  }"


def test_a_service_that_cannot_be_read_is_passed_over_and_named_only_when_no_wi_fi_or_ethernet_qualifies():
    garbled = changed(EN7, "  InterfaceName : en7\n", "  InterfaceName : en7\n  garbled\n")
    twice = changed(UTUN8, "  InterfaceName : utun8\n", "  InterfaceName : utun8\n  InterfaceName : utun8\n")
    unsigned = changed(EN7, "IPv4.Router=198.51.100.30;", "IPv4.Router;")
    assert [read(service, EN0) for service in (garbled, twice, unsigned)] == [WI_FI] * 3
    en0_twice = changed(EN0, "  Router : 192.0.2.30\n", "  Router : 192.0.2.30\n  Router : 192.0.2.30\n")
    assert read(EN11, twice, garbled, en0_twice) == no(
        "en11 names no router; en7's state holds 'garbled'; en0's state names Router twice")


def test_scutil_nwi_ranks_only_the_interfaces_of_its_ipv4_list_and_refuses_a_line_it_cannot_read():
    # en7 qualifies but is no IPv4 interface of --nwi, here or in its IPv6 list.
    assert read(EN7, EN0, nwi=(0, NWI_THROUGH_VPN)) == WI_FI
    en7_as_ipv6 = NWI_THROUGH_VPN.replace("   No IPv6 states found\n",
                                          "     en7 : flags      : 0x5 (IPv6,DNS)\n           address    : fe80::1\n")
    assert read(EN7, EN0, nwi=(0, en7_as_ipv6)) == WI_FI
    unread = NWI_THROUGH_VPN.replace("     en0 : flags", "   something else\n     en0 : flags")
    assert read(EN7, EN0, nwi=(0, unread)) == no("scutil --nwi printed 'something else' among its IPv4 interfaces")


def test_a_router_hardware_address_is_six_two_digit_octets_of_one_device():
    def signed(hardware):
        return read(changed(EN0, SIGNED_HARDWARE, hardware))
    assert read(changed(EN0, ";" + SIGNED_HARDWARE, "")) == no("en0 names no hardware address for its router")
    assert signed("IPv4.RouterHardwareAddress=02:00:5e:10:0:1") == no(
        "en0 names a router hardware address of '02:00:5e:10:0:1'")
    assert signed("IPv4.RouterHardwareAddress=02:00:5E:10:00:01") == no(
        "en0 names a router hardware address of '02:00:5E:10:00:01'")
    assert signed("IPv4.RouterHardwareAddress=00:00:00:00:00:00") == no(
        "en0 names 00:00:00:00:00:00 as its router's hardware address, which is all zeros")
    assert signed("IPv4.RouterHardwareAddress=ff:ff:ff:ff:ff:ff") == no(
        "en0 names ff:ff:ff:ff:ff:ff as its router's hardware address, which is the broadcast address")
    assert signed("IPv4.RouterHardwareAddress=01:00:5e:10:00:01") == no(
        "en0 names 01:00:5e:10:00:01 as its router's hardware address, which is a multicast address")


def test_the_router_is_the_signatures_in_canonical_form_and_the_services_router_agrees():
    assert read(changed(EN0, "IPv4.Router=192.0.2.30;", "IPv4.Router=192.0.2.030;")) == no(
        "en0 names a router of '192.0.2.030'")
    assert read(changed(EN0, "  Router : 192.0.2.30\n", "  Router : 192.0.2.31\n")) == no(
        "en0 names the router 192.0.2.30 in its signature and 192.0.2.31 as its Router")


def test_this_macs_address_is_its_one_own_address_in_the_routers_subnet():
    def held(addresses, masks):
        service = changed(EN0, EN0_ADDRESSES, "  Addresses : <array> {\n" + "".join(
            f"    {index} : {address}\n" for index, address in enumerate(addresses)) + "  }")
        return read(changed(service, EN0_MASKS, "  SubnetMasks : <array> {\n" + "".join(
            f"    {index} : {mask}\n" for index, mask in enumerate(masks)) + "  }"))
    mask = "255.255.255.0"
    assert held(["192.0.2.30", "192.0.2.40"], [mask, mask]) == WI_FI
    assert held(["192.0.2.40", "192.0.2.41"], [mask, mask]) == no(
        "en0 has 2 IPv4 addresses in the subnet of the router 192.0.2.30")
    assert held(["198.51.100.7", "192.0.2.40"], [mask]) == no("en0 has 2 IPv4 addresses and 1 subnet masks")
    # A port bound there would listen on every address, or on none of this Mac's.
    assert held(["0.0.0.0"], ["0.0.0.0"]) == no("en0 has the address 0.0.0.0, which is the unspecified address")
    assert held(["224.0.0.1"], ["0.0.0.0"]) == no("en0 has the address 224.0.0.1, which is a multicast address")


def test_a_command_that_fails_or_prints_nothing_is_named_as_scutil():
    assert phone_network.read_local_network(recorded({LIST: (1, "")})) == no("scutil failed: no output")
    assert phone_network.read_local_network(recorded({LIST: (0, "")})) == no(
        "scutil printed no output for the network services")
    assert read(EN7, EN0, nwi=(1, "nwi: unavailable\n")) == no("scutil --nwi failed: nwi: unavailable")
    assert read(EN7, EN0, nwi=(0, "")) == no("scutil --nwi printed no IPv4 interface list: no output")


def test_this_macs_local_hostname_is_its_local_host_name_with_dot_local_after_it():
    assert phone_network.read_local_hostname(recorded({SHOW_HOSTNAMES: (0, HOSTNAMES)})) == "example.local"


@pytest.mark.parametrize(("answer", "cause"), [
    ((0, "  No such key\n"), "configd holds no Setup:/Network/HostNames"),
    ((0, "<dictionary> {\n  HostName : example\n}\n"), "Setup:/Network/HostNames holds no LocalHostName"),
    ((0, ""), "scutil printed nothing for Setup:/Network/HostNames"),
    ((0, "<dictionary> {\n  LocalHostName : example\n"), "scutil printed '<dictionary> {' for Setup:/Network/HostNames"),
    ((0, "  LocalHostName : example\n}\n"), "scutil printed 'LocalHostName : example' for Setup:/Network/HostNames"),
    ((0, "<dictionary> {\n  LocalHostName : example\n  LocalHostName : other\n}\n"),
     "Setup:/Network/HostNames names LocalHostName twice"),
    ((0, "<dictionary> {\n  LocalHostName : example\n  extra\n}\n"),
     "scutil printed 'extra' for Setup:/Network/HostNames"),
    ((1, "scutil: no session\n"), "scutil failed: scutil: no session"),
    ((0, "<dictionary> {\n  LocalHostName : Jane's Mac\n}\n"), "LocalHostName is not one DNS label: \"Jane's Mac\""),
    ((0, "<dictionary> {\n  LocalHostName : example.studio\n}\n"),
     "LocalHostName is not one DNS label: 'example.studio'"),
    ((0, "<dictionary> {\n  LocalHostName : -example\n}\n"), "LocalHostName is not one DNS label: '-example'"),
    ((0, "<dictionary> {\n  LocalHostName : example-\n}\n"), "LocalHostName is not one DNS label: 'example-'"),
    ((0, "<dictionary> {\n  LocalHostName : \n}\n"), "LocalHostName is not one DNS label: ''"),
    ((0, "<dictionary> {\n  LocalHostName : " + "a" * 64 + "\n}\n"),
     "LocalHostName is not one DNS label: '" + "a" * 64 + "'"),
])
def test_a_local_hostname_that_cannot_be_read_names_why(answer, cause):
    assert phone_network.read_local_hostname(recorded({SHOW_HOSTNAMES: answer})) == phone_network.NoHostname(cause)


def test_a_hostname_read_that_did_not_run_says_so_in_the_runners_words():
    seen = []

    def run(argv, seconds, stdin):
        seen.append((argv, seconds, stdin))
        return phone_network.NotRan("scutil did not answer")
    assert phone_network.read_local_hostname(run) == phone_network.NoHostname("scutil did not answer")
    assert seen == [([phone_network.SCUTIL], phone_network.READ_SECONDS, "show Setup:/Network/HostNames\n")]


def test_a_label_of_63_characters_is_a_local_hostname():
    name = "Studio-2" + "a" * 55
    answer = (0, HOSTNAMES.replace("example", name))
    assert phone_network.read_local_hostname(recorded({SHOW_HOSTNAMES: answer})) == name + ".local"
