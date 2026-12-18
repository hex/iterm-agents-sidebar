# ABOUTME: Checks shared and throttled tailnet reads through real executable scripts.
# ABOUTME: Uses a controlled clock and observable run files for success and failure states.
import asyncio
import ipaddress
import json
from types import SimpleNamespace

import pytest

from test_phone import status_data
from test_tailscale_cli import executable


MAC = ipaddress.IPv4Address("100.64.0.1")
#: The wall clock of a reader under test, at its first read: noon UTC.
NOON = 1796126400


def status_script(tmp_path, delay=0):
    counter, output = tmp_path / "runs", tmp_path / "output"
    output.write_text(json.dumps(status_data()))
    binary = executable(tmp_path, 'import time\nfrom pathlib import Path\n'
                        f'with Path({str(counter)!r}).open("a") as stream:\n    stream.write("run\\n")\n'
                        f'time.sleep({delay!r})\n'
                        f'print(Path({str(output)!r}).read_text())\n')
    return SimpleNamespace(binary=binary, counter=counter, output=output)


@pytest.mark.asyncio
async def test_reader_starts_unread_and_keeps_one_successful_address(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path)
    reader = phone_tailnet.TailnetReader(script.binary)
    assert reader.address() is None
    assert reader.reason() == "not read yet"
    address = await asyncio.wait_for(reader.refresh(), 6)
    assert address == MAC
    assert reader.address() is address
    assert reader.reason() is None
    assert script.counter.read_text() == "run\n"


@pytest.mark.asyncio
async def test_a_status_read_from_a_file_gives_the_address_while_the_tailscale_on_the_path_never_answers(
        tmp_path, monkeypatch):
    import phone_tailnet
    import tailscale_cli
    from tailscale_status_file import read_from

    binary = executable(tmp_path, "import time\ntime.sleep(60)\n")
    status = tmp_path / "status.json"
    status.write_text(json.dumps(status_data()))
    monkeypatch.setattr(tailscale_cli, "read_status", read_from(status))
    reader = phone_tailnet.TailnetReader(binary)

    assert await asyncio.wait_for(reader.refresh(), 2) == MAC
    assert (reader.reason(), reader.failure()) == (None, None)


@pytest.mark.asyncio
async def test_ten_concurrent_refreshes_share_the_running_read(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path, delay=0.1)
    reader = phone_tailnet.TailnetReader(script.binary)
    results = await asyncio.wait_for(asyncio.gather(*(reader.refresh() for _ in range(10))), 6)
    assert results == [MAC] * 10
    assert script.counter.read_text() == "run\n"
    assert all(address is results[0] for address in results)


@pytest.mark.asyncio
async def test_refresh_is_throttled_from_read_start_for_five_seconds(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path)
    clock = [100.0]
    reader = phone_tailnet.TailnetReader(script.binary, clock=lambda: clock[0])
    address = await asyncio.wait_for(reader.refresh(), 6)
    clock[0] = 104.999
    assert await asyncio.wait_for(reader.refresh(), 6) is address
    assert script.counter.read_text() == "run\n"
    clock[0] = 105.0
    assert await asyncio.wait_for(reader.refresh(), 6) == address
    assert script.counter.read_text() == "run\nrun\n"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["gui", "identity"])
async def test_failed_refresh_clears_the_address_and_recovers_on_the_next_read(tmp_path, failure):
    import phone_tailnet

    script = status_script(tmp_path)
    clock = [100.0]
    reader = phone_tailnet.TailnetReader(script.binary, clock=lambda: clock[0])
    expected = MAC
    assert await asyncio.wait_for(reader.refresh(), 6) == expected
    if failure == "gui":
        script.output.write_text("The Tailscale GUI failed to start")
        reason = f"{script.binary} printed no JSON object: The Tailscale GUI failed to start"
    else:
        status = status_data()
        status["BackendState"] = "Stopped"
        script.output.write_text(json.dumps(status))
        reason = "BackendState must be 'Running': 'Stopped'"
    clock[0] = 105.0
    assert await asyncio.wait_for(reader.refresh(), 6) is None
    assert reader.address() is None
    assert reader.reason() == reason
    clock[0] = 109.999
    assert await asyncio.wait_for(reader.refresh(), 6) is None
    assert script.counter.read_text() == "run\nrun\n"
    script.output.write_text(json.dumps(status_data()))
    clock[0] = 110.0
    assert await asyncio.wait_for(reader.refresh(), 6) == expected
    assert reader.reason() is None
    assert script.counter.read_text() == "run\nrun\nrun\n"


def timed_reader(script):
    """A reader on clocks the test moves: `clock` gates the reads, `wall` dates a good one."""
    import phone_tailnet

    times = SimpleNamespace(clock=100.0, wall=NOON)
    reader = phone_tailnet.TailnetReader(script.binary, clock=lambda: times.clock, wall=lambda: times.wall)
    return reader, times


async def read_again(reader, times, seconds=30):
    """The next reading, `seconds` after the last on both clocks."""
    times.clock += seconds
    times.wall += seconds
    return await asyncio.wait_for(reader.refresh(), 8)


@pytest.mark.asyncio
async def test_one_read_that_does_not_end_in_time_keeps_the_address_and_says_how_old_it_is(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path)
    reader, times = timed_reader(script)
    address = await read_again(reader, times, 0)
    assert (address, reader.held()) == (MAC, None)
    executable(tmp_path, "import time\ntime.sleep(30)\n")
    assert await read_again(reader, times) is address
    assert reader.address() is address
    assert reader.held() == phone_tailnet.Held(since=NOON, reason=f"{script.binary} timed out after 5 s")
    assert reader.failure() is None


def unanswered(script):
    """Leaves the script unable to run, so a read of it gives no answer -> that read's words."""
    script.binary.chmod(0o600)
    return f"{script.binary} not run: [Errno 13] Permission denied: '{script.binary}'"


@pytest.mark.asyncio
async def test_the_third_read_in_a_row_with_no_answer_gives_the_address_up(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path)
    reader, times = timed_reader(script)
    address = await read_again(reader, times, 0)
    assert address == MAC
    reason = unanswered(script)
    held = phone_tailnet.Held(since=NOON, reason=reason)
    assert await read_again(reader, times) is address
    assert reader.held() == held
    assert await read_again(reader, times) is address
    assert (reader.held(), reader.failure(), reader.reason()) == (held, None, None)
    assert await read_again(reader, times) is None
    assert reader.address() is None
    assert (reader.held(), reader.failure(), reader.reason()) == (
        None, phone_tailnet.Unavailable.TAILSCALE_UNREACHABLE, reason)
    assert await read_again(reader, times) is None
    assert reader.held() is None


@pytest.mark.asyncio
async def test_a_good_read_starts_the_count_of_unanswered_reads_again(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path)
    reader, times = timed_reader(script)
    address = await read_again(reader, times, 0)
    assert address == MAC
    reason = unanswered(script)
    assert await read_again(reader, times) is address
    assert await read_again(reader, times) is address
    script.binary.chmod(0o700)
    assert await read_again(reader, times) == address
    assert reader.held() is None
    unanswered(script)
    assert await read_again(reader, times) == address
    assert await read_again(reader, times) == address
    # The hold dates from the good read between the two runs, 90 s after the first.
    assert reader.held() == phone_tailnet.Held(since=NOON + 90, reason=reason)
    assert await read_again(reader, times) is None


@pytest.mark.asyncio
async def test_an_answer_with_no_address_gives_up_a_held_address_at_once(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path)
    reader, times = timed_reader(script)
    address = await read_again(reader, times, 0)
    assert address == MAC
    reason = unanswered(script)
    assert await read_again(reader, times) is address
    assert reader.held() == phone_tailnet.Held(since=NOON, reason=reason)
    status = status_data()
    status["BackendState"] = "Stopped"
    script.output.write_text(json.dumps(status))
    script.binary.chmod(0o700)
    assert await read_again(reader, times) is None
    assert (reader.held(), reader.failure(), reader.reason()) == (
        None, phone_tailnet.Unavailable.TAILSCALE_UNREACHABLE, "BackendState must be 'Running': 'Stopped'")
    # Nothing is left to hold: a read with no answer after it gives no address either.
    unanswered(script)
    assert await read_again(reader, times) is None
    assert (reader.held(), reader.reason()) == (None, reason)


@pytest.mark.asyncio
async def test_an_address_that_changed_while_reads_went_unanswered_is_the_one_read(tmp_path):
    script = status_script(tmp_path)
    reader, times = timed_reader(script)
    assert await read_again(reader, times, 0) == MAC
    unanswered(script)
    assert await read_again(reader, times) == MAC
    status = status_data()
    status["Self"]["TailscaleIPs"] = ["100.64.0.7"]
    script.output.write_text(json.dumps(status))
    script.binary.chmod(0o700)
    assert await read_again(reader, times) == ipaddress.IPv4Address("100.64.0.7")
    assert reader.address() == ipaddress.IPv4Address("100.64.0.7")
    assert reader.held() is None


@pytest.mark.asyncio
async def test_a_first_read_with_no_answer_has_no_address_to_keep(tmp_path):
    import phone_tailnet

    script = status_script(tmp_path)
    reader, times = timed_reader(script)
    reason = unanswered(script)
    assert await read_again(reader, times, 0) is None
    assert (reader.held(), reader.failure(), reader.reason()) == (
        None, phone_tailnet.Unavailable.TAILSCALE_UNREACHABLE, reason)


@pytest.mark.asyncio
@pytest.mark.parametrize(("change", "failure"), [
    ("gui", "tailscale_unreachable"), ("stopped", "tailscale_unreachable"), ("signed-out", "tailscale_unreachable"),
    ("no-self", "tailscale_unreachable"), ("tagged", None), ("tagged-without-ipv4", "no_ipv4"),
    ("ipv6-only", "no_ipv4"), ("two-ipv4", "no_ipv4"), ("unspecified", "no_ipv4"), ("multicast", "no_ipv4"),
    ("none", None)])
async def test_a_failed_read_says_which_unavailable_state_it_is(tmp_path, change, failure):
    import phone_tailnet

    script = status_script(tmp_path)
    status = status_data()
    if change == "gui":
        script.output.write_text("The Tailscale GUI failed to start")
    else:
        if change == "stopped":
            status["BackendState"] = "Stopped"
        elif change == "signed-out":
            status["BackendState"] = "NeedsLogin"
        elif change == "no-self":
            del status["Self"]
        elif change.startswith("tagged"):
            status["Self"]["Tags"] = ["tag:server"]
            if change == "tagged-without-ipv4":
                status["Self"]["TailscaleIPs"] = ["fd7a:115c:a1e0::1"]
        elif change == "ipv6-only":
            status["Self"]["TailscaleIPs"] = ["fd7a:115c:a1e0::1"]
        elif change == "two-ipv4":
            status["Self"]["TailscaleIPs"] = ["100.64.0.1", "100.64.0.9"]
        elif change == "unspecified":
            status["Self"]["TailscaleIPs"] = ["0.0.0.0", "::"]
        elif change == "multicast":
            status["Self"]["TailscaleIPs"] = ["224.0.0.1"]
        script.output.write_text(json.dumps(status))
    reader = phone_tailnet.TailnetReader(script.binary)
    assert reader.failure() is None
    address = await asyncio.wait_for(reader.refresh(), 6)
    assert address == (None if failure is not None else MAC)
    assert reader.failure() == (None if failure is None else phone_tailnet.Unavailable(failure))


@pytest.mark.parametrize("change", ["none", "tagged", "peers"])
def test_the_address_is_this_nodes_one_ipv4_whatever_its_tags_and_peers(change):
    import phone_tailnet

    status = status_data()
    if change == "tagged":
        status["Self"]["Tags"] = ["tag:server"]
    elif change == "peers":
        status["Peer"] = {"phone": {"ID": "nPHONEnodeCNTRL", "TailscaleIPs": ["100.64.0.2"], "Tags": ["tag:phone"]},
                          "same": {"ID": "nSAMEnodeCNTRL", "TailscaleIPs": ["100.64.0.1"], "UserID": 1002}}
    assert phone_tailnet.tailnet_address(status) == MAC


@pytest.mark.parametrize(("case", "message"), [
    ("stopped", "BackendState must be 'Running': 'Stopped'"),
    ("missing-addresses", "missing Self.TailscaleIPs: {}"),
    # A port bound there would listen on every address, or on none of this Mac's.
    ("unspecified", "Self.TailscaleIPs holds 0.0.0.0, which is the unspecified address"),
    ("multicast", "Self.TailscaleIPs holds 239.1.2.3, which is a multicast address"),
])
def test_tailnet_address_refuses_a_status_with_no_usable_address(case, message):
    import phone_tailnet

    status = status_data()
    if case == "stopped":
        status["BackendState"] = "Stopped"
    elif case == "unspecified":
        status["Self"]["TailscaleIPs"] = ["0.0.0.0", "::"]
    elif case == "multicast":
        status["Self"]["TailscaleIPs"] = ["239.1.2.3"]
    else:
        status["Self"] = {}
    with pytest.raises(ValueError) as caught:
        phone_tailnet.tailnet_address(status)
    assert str(caught.value) == message


@pytest.mark.parametrize("addresses", [[], ["100.64.0.1", "100.64.0.8"]])
def test_tailnet_address_requires_exactly_one_mac_ipv4_address(addresses):
    import phone_tailnet

    status = status_data()
    status["Self"]["TailscaleIPs"] = addresses
    with pytest.raises(ValueError) as caught:
        phone_tailnet.tailnet_address(status)
    assert str(caught.value) == f"Self.TailscaleIPs must hold one IPv4 address: {addresses}"
