# ABOUTME: Checks the address watch's decisions between two readings of the tailnet and the local network, one
# ABOUTME: failure mode per test. Builds readings from placeholder tailnet and RFC 5737 local addresses.
import ipaddress
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import phone_network  # noqa: E402
import phone_tailnet  # noqa: E402
import phone_watch  # noqa: E402

MAC = ipaddress.IPv4Address("100.64.0.1")
MOVED = ipaddress.IPv4Address("100.64.0.11")
ROUTER = ipaddress.IPv4Address("192.0.2.30")
LOCAL = phone_network.LocalNetwork(ROUTER, "02:00:5e:10:00:01", "en0", ipaddress.IPv4Address("192.0.2.40"))
NO_LOCAL = phone_network.NoLocalNetwork("no Wi-Fi or Ethernet interface is up, only utun8")
TURNED_ON = phone_network.TurnedOn("02:00:5e:10:00:01", ROUTER, 1796126400)


def good(address=MAC, local=NO_LOCAL, networks=()):
    return phone_watch.Reading(phone_watch.GoodRead(address), local, tuple(networks))


def failed(reason=phone_tailnet.Unavailable.TAILSCALE_UNREACHABLE, local=NO_LOCAL, networks=()):
    return phone_watch.Reading(phone_watch.FailedRead(reason, "tailscale is stopped"), local, tuple(networks))


def held(address=MAC, local=NO_LOCAL, networks=()):
    return phone_watch.Reading(phone_watch.HeldRead(address, 1796126400, "tailscale timed out after 5 s"), local,
                               tuple(networks))


def test_a_good_read_carries_this_node_tailnet_ipv4_and_nothing_else():
    for address in (None, ipaddress.ip_address("fd7a:115c:a1e0::1"), "100.64.0.1"):
        with pytest.raises(TypeError, match=re.escape(f"a good read needs this node's tailnet IPv4 address: {address!r}")):
            phone_watch.GoodRead(address)  # pyright: ignore[reportArgumentType] -- the wrong type is the input under test


def last_actions(readings):
    """Feeds the readings in order from a fresh watch and returns what the last one decided."""
    watch, actions = phone_watch.Watch(), ()
    for reading in readings:
        watch, actions = phone_watch.step(watch, reading)
    return actions


def tailnet_only(address=MAC):
    return phone_watch.Addresses(None, address)


def test_the_first_good_reading_opens_phone_access_at_its_address():
    assert last_actions([good()]) == (phone_watch.Open(tailnet_only()),)


def test_a_failed_first_reading_binds_nothing_and_suspends_nothing():
    assert last_actions([failed()]) == ()


def test_a_held_reading_keeps_the_address_of_the_good_one_before_it():
    assert held().addresses() == tailnet_only()
    assert last_actions([good(), held()]) == ()
    assert last_actions([good(), held(), held()]) == ()


def test_a_failed_reading_after_a_held_one_closes():
    assert last_actions([good(), held(), failed()]) == (phone_watch.Close(),)


def test_a_good_reading_like_the_last_decides_nothing():
    assert last_actions([good(), good()]) == ()


def test_a_failed_reading_after_a_good_one_closes_the_tailnet_listeners_and_suspends_nothing():
    assert last_actions([good(), failed()]) == (phone_watch.Close(),)


def test_another_failed_reading_decides_nothing_more():
    assert last_actions([good(), failed(), failed("tailscale status timed out")]) == ()


def test_a_good_reading_after_a_failure_opens_again():
    assert last_actions([good(), failed(), good()]) == (phone_watch.Open(tailnet_only()),)
    assert last_actions([good(), failed(), good(MOVED)]) == (phone_watch.Open(tailnet_only(MOVED)),)


def test_a_change_of_this_node_ipv4_listens_at_the_new_address():
    assert last_actions([good(), good(MOVED)]) == (phone_watch.Listen(tailnet_only(MOVED)),)


def test_a_network_turned_on_or_off_while_the_tailnet_listens_changes_only_the_local_address():
    on = good(local=LOCAL, networks=[TURNED_ON])
    assert last_actions([good(), on]) == (phone_watch.Listen(phone_watch.Addresses(LOCAL.address, MAC)),)
    assert last_actions([on, good(local=LOCAL)]) == (phone_watch.Listen(tailnet_only()),)
    assert last_actions([on, failed(local=LOCAL, networks=[TURNED_ON])]) == (
        phone_watch.Listen(phone_watch.Addresses(LOCAL.address, None)),)
    assert last_actions([failed(local=LOCAL, networks=[TURNED_ON])]) == (
        phone_watch.Open(phone_watch.Addresses(LOCAL.address, None)),)


def test_an_address_the_gateway_could_not_bind_is_tried_again_at_the_next_reading():
    on = good(local=LOCAL, networks=[TURNED_ON])
    # The local bind was refused: the gateway puts back only the tailnet address.
    assert phone_watch.step(phone_watch.Watch(tailnet_only()), on) == (
        phone_watch.Watch(phone_watch.Addresses(LOCAL.address, MAC)), (phone_watch.Listen(phone_watch.Addresses(LOCAL.address, MAC)),))
    assert phone_watch.step(phone_watch.Watch(), on)[1] == (phone_watch.Open(phone_watch.Addresses(LOCAL.address, MAC)),)


def test_the_addresses_are_the_local_one_on_a_turned_on_network_and_the_tailnet_one_while_tailscale_runs():
    assert good(local=LOCAL, networks=[TURNED_ON]).addresses() == phone_watch.Addresses(LOCAL.address, MAC)
    assert failed(local=LOCAL, networks=[TURNED_ON]).addresses() == phone_watch.Addresses(LOCAL.address, None)
    assert good(local=LOCAL).addresses() == phone_watch.Addresses(None, MAC)
    assert good(networks=[TURNED_ON]).addresses() == phone_watch.Addresses(None, MAC)
    assert failed(local=LOCAL).addresses() == phone_watch.Addresses(None, None)
