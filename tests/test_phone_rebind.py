# ABOUTME: Checks the phone ports on several addresses at once, and their move to a new one, through real sockets on
# ABOUTME: two local addresses: 127.0.0.1 and one of this machine's own non-loopback IPv4 addresses, read from ifconfig.
import asyncio
import ipaddress
import re
import socket
import subprocess

import pytest

import phone
import phone_ports
from test_lease_listener import Dispatched
from test_phone_listener import FOCUS, JSON, connect, exchange, json_answer, open_pairing, running_ports, wire
from test_phone_pairing import until


def reachable_from_loopback(address):
    """Whether a connection from 127.0.0.1 reaches a listener at the address, as a tailnet peer's does."""
    with socket.socket() as listener, socket.socket() as client:
        listener.bind((str(address), 0))
        listener.listen()
        client.settimeout(1)
        client.bind(("127.0.0.1", 0))
        try:
            client.connect(listener.getsockname())
        except OSError:
            return False
        return True


def other_address():
    """One of this machine's own non-loopback IPv4 addresses that a connection from 127.0.0.1 reaches: a
    second local address the ports can bind besides 127.0.0.1, with test clients standing in as peers."""
    listing = subprocess.run(["/sbin/ifconfig"], capture_output=True, text=True, timeout=5, check=True).stdout
    for value in re.findall(r"^\s+inet (\d+\.\d+\.\d+\.\d+)", listing, re.M):
        address = ipaddress.IPv4Address(value)
        if not address.is_loopback and reachable_from_loopback(address):
            return address
    raise AssertionError(f"no non-loopback IPv4 that 127.0.0.1 reaches in:\n{listing}")


LOOPBACK = ipaddress.IPv4Address("127.0.0.1")


async def refused(address, port):
    with pytest.raises(ConnectionRefusedError):
        await asyncio.wait_for(asyncio.open_connection(str(address), port), 1)


async def answers(address, port):
    reader, writer = await asyncio.wait_for(asyncio.open_connection(str(address), port), 1)
    writer.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("window", [False, True])
async def test_a_move_to_a_new_address_takes_the_panel_port_and_an_open_windows_pairing_port(tmp_path, capsys, window):
    target = other_address()
    async with running_ports(tmp_path, capsys) as env:
        if window:
            env.access.open_window()
            await until(lambda: env.ports.listeners[LOOPBACK].pairing_server is not None)
        panel, pairing = env.ports.panel_port, env.ports.pairing_port
        assert await env.ports.listen([target]) == {target: phone_ports.PortsBound()}
        assert env.ports.listening() == (target,)
        assert env.ports.listeners[target].panel_server.sockets[0].getsockname() == (str(target), panel)
        await answers(target, panel)
        await refused("127.0.0.1", panel)
        await env.ports.pairing_settled()
        if window:
            assert env.ports.pairing_at(target) is True
            assert env.ports.listeners[target].pairing_server.sockets[0].getsockname() == (str(target), pairing)
            await answers(target, pairing)
            await refused("127.0.0.1", pairing)
        else:
            assert env.ports.pairing_at(target) is False
            assert env.ports.listeners[target].pairing_server is None


@pytest.mark.asyncio
async def test_a_move_onto_a_held_port_leaves_nothing_bound(tmp_path, capsys):
    target = other_address()
    async with running_ports(tmp_path, capsys) as env:
        panel = env.ports.panel_port
        holder = await asyncio.start_server(lambda reader, writer: writer.close(), str(target), panel)
        try:
            assert await env.ports.listen([target]) == {target: phone_ports.PortsRefused(
                target, panel, f"port {panel} at {target} is held by another process", None)}
            assert env.ports.listeners == {}
            await refused("127.0.0.1", panel)
        finally:
            holder.close()
            await holder.wait_closed()


@pytest.mark.asyncio
async def test_a_move_to_another_address_leaves_the_work_dispatched_for_a_phone_running(tmp_path, capsys):
    dispatched = Dispatched()
    async with running_ports(tmp_path, capsys) as env:
        env.app.action_fn = dispatched
        assert await exchange(env, headers=JSON) == json_answer(200, {"ok": True}, compact=False)
        assert dispatched.ended == [] and len(env.access._leases) == 1
        target = other_address()
        assert await env.ports.listen([target]) == {target: phone_ports.PortsBound()}
        # Long enough for the daemon to have heard a lease's end, had the move ended it.
        await asyncio.sleep(0.2)
        assert dispatched.ended == [] and len(env.access._leases) == 1
        dispatched.release.set()
        await until(lambda: dispatched.ended == ["finished"])
        await until(lambda: env.access._leases == set())


@pytest.mark.asyncio
async def test_an_address_that_leaves_ends_its_own_connections_and_no_other(tmp_path, capsys):
    target = other_address()
    async with running_ports(tmp_path, capsys) as env:
        await open_pairing(env)
        assert await env.ports.listen([LOOPBACK, target]) == {target: phone_ports.PortsBound()}
        await until(lambda: env.ports.listeners[target].pairing_server is not None)
        panel, pairing = env.ports.panel_port, env.ports.pairing_port
        for address in (LOOPBACK, target):
            listener = env.ports.listeners[address]
            assert listener.panel_server.sockets[0].getsockname() == (str(address), panel)
            assert listener.pairing_server.sockets[0].getsockname() == (str(address), pairing)
        # A phone's request at each address, its head sent and its body still to come.
        kept_reader, kept = await connect(env, env.phones[0])
        gone_reader, gone = await connect(env, env.phones[0], address=str(target))
        for writer in (kept, gone):
            writer.write(wire("POST", "/action", b"", JSON, declared=len(FOCUS)))
            await writer.drain()
        await until(lambda: len(env.ports.connections) == 2 and env.ports.pending == 0)
        assert await env.ports.listen([LOOPBACK]) == {}
        assert list(env.ports.listeners) == [LOOPBACK]
        assert await asyncio.wait_for(gone_reader.read(), 2) == b""
        await refused(target, panel)
        await refused(target, pairing)
        await answers(LOOPBACK, pairing)
        kept.write(FOCUS)
        await kept.drain()
        assert await asyncio.wait_for(kept_reader.read(), 2) == json_answer(200, {"ok": True}, compact=False)
        assert [call[:2] for call in env.calls] == [("abc", "focus")]


@pytest.mark.asyncio
async def test_a_source_at_its_cap_at_one_address_leaves_other_sources_and_addresses_connecting(tmp_path, capsys):
    target = other_address()
    async with running_ports(tmp_path, capsys) as env:
        assert await env.ports.listen([LOOPBACK, target]) == {target: phone_ports.PortsBound()}
        for _ in range(4):
            await connect(env, plain=True, address=str(target), source="127.0.0.1")
        await until(lambda: env.ports.pending == 4)
        reader, writer = await connect(env, plain=True, address=str(target), source="127.0.0.1")
        assert await asyncio.wait_for(reader.read(), 1) == b""
        await connect(env, plain=True, address=str(target), source=str(target))
        await connect(env, plain=True, address="127.0.0.1", source="127.0.0.1")
        await until(lambda: env.ports.pending == 6)
        assert env.ports.listeners[target].sources == {"127.0.0.1": 4, str(target): 1}
        assert env.ports.listeners[LOOPBACK].sources == {"127.0.0.1": 1}


@pytest.mark.asyncio
async def test_sixteen_held_at_one_address_refuse_a_seventeenth_there_and_leave_another_address_free(
        tmp_path, capsys, monkeypatch):
    # One source on this Mac stands in for the several a device on a local network can take.
    monkeypatch.setattr(phone_ports, "PHONE_SOURCE_LIMIT", 16)
    target = other_address()
    async with running_ports(tmp_path, capsys) as env:
        assert await env.ports.listen([LOOPBACK, target]) == {target: phone_ports.PortsBound()}
        for _ in range(16):
            await connect(env, plain=True, address=str(target))
        await until(lambda: env.ports.pending == 16)
        reader, writer = await connect(env, plain=True, address=str(target))
        assert await asyncio.wait_for(reader.read(), 1) == b""
        await connect(env, plain=True)
        await until(lambda: env.ports.pending == 17)
        assert (env.ports.listeners[target].pending, env.ports.listeners[LOOPBACK].pending) == (16, 1)


@pytest.mark.asyncio
async def test_a_stop_cancelled_at_its_first_wait_leaves_no_address_listening(tmp_path, capsys):
    target = other_address()
    async with running_ports(tmp_path, capsys) as env:
        assert await env.ports.listen([LOOPBACK, target]) == {target: phone_ports.PortsBound()}
        panel = env.ports.panel_port
        # A connection at each address, held in its handshake: only the stop ends one within the handshake's limit.
        readers = [(await connect(env, plain=True, address=str(address)))[0] for address in (LOOPBACK, target)]
        await until(lambda: len(env.ports.connections) == 2)
        stopping = asyncio.ensure_future(env.ports.stop())
        await asyncio.sleep(0)
        stopping.cancel()
        await asyncio.gather(stopping, return_exceptions=True)
        await refused(LOOPBACK, panel)
        await refused(target, panel)
        assert [await read_or_open(reader) for reader in readers] == [b"", b""]
        assert env.ports.connections == set()


async def read_or_open(reader):
    """What a connection reads to its end within a second, or "open" while it is still served."""
    try:
        return await asyncio.wait_for(reader.read(), 1)
    except asyncio.TimeoutError:
        return "open"


@pytest.mark.asyncio
async def test_a_stop_cancelled_while_a_pairing_bind_is_under_way_leaves_nothing_bound_and_stops_again(
        tmp_path, capsys, monkeypatch):
    pairing = free_port(LOOPBACK)
    async with running_ports(tmp_path, capsys, pairing_port=pairing) as env:
        inside, release = asyncio.Event(), asyncio.Event()
        real_bind = phone_ports.PhonePorts._bind

        async def held_bind(self, listener, port, number):
            if port is phone.Port.PAIRING:
                inside.set()
                await release.wait()
            return await real_bind(self, listener, port, number)
        monkeypatch.setattr(phone_ports.PhonePorts, "_bind", held_bind)
        panel = env.ports.panel_port
        env.access.open_window()
        await asyncio.wait_for(inside.wait(), 2)
        stopping = asyncio.ensure_future(env.ports.stop())
        # One loop turn takes the stop to its wait on the bind.
        await asyncio.sleep(0)
        stopping.cancel()
        await asyncio.gather(stopping, return_exceptions=True)
        release.set()
        # A second stop waits for the bind, which lands after the first stop's unbind and is let go.
        assert await asyncio.wait_for(env.ports.stop(), 2) is None
        await refused(LOOPBACK, pairing)
        await refused(LOOPBACK, panel)


def held_binds(monkeypatch, held_port):
    """Holds every bind of `held_port` until released -> (an event set once one is held, the release)."""
    inside, release = asyncio.Event(), asyncio.Event()
    real_bind = phone_ports.PhonePorts._bind

    async def held_bind(self, listener, port, number):
        if port is held_port:
            inside.set()
            await release.wait()
        return await real_bind(self, listener, port, number)
    monkeypatch.setattr(phone_ports.PhonePorts, "_bind", held_bind)
    return inside, release


@pytest.mark.asyncio
async def test_a_pairing_bind_that_ends_after_its_window_closed_is_let_go(tmp_path, capsys, monkeypatch):
    pairing = free_port(LOOPBACK)
    async with running_ports(tmp_path, capsys, pairing_port=pairing) as env:
        inside, release = held_binds(monkeypatch, phone.Port.PAIRING)
        env.access.open_window()
        await asyncio.wait_for(inside.wait(), 2)
        env.access.close_window()
        release.set()
        await asyncio.wait_for(env.ports.pairing_settled(), 2)
        assert env.ports.listeners[LOOPBACK].pairing_server is None
        await refused(LOOPBACK, pairing)


@pytest.mark.asyncio
async def test_a_panel_bind_that_ends_after_the_stop_is_let_go(tmp_path, capsys, monkeypatch):
    async with running_ports(tmp_path, capsys) as env:
        panel = env.ports.panel_port
        assert await env.ports.listen([]) == {}
        inside, release = held_binds(monkeypatch, phone.Port.PANEL)
        binding = asyncio.ensure_future(env.ports.listen([LOOPBACK]))
        await asyncio.wait_for(inside.wait(), 2)
        await asyncio.wait_for(env.ports.stop(), 2)
        release.set()
        assert await asyncio.wait_for(binding, 2) == {}
        assert env.ports.listening() == ()
        await refused(LOOPBACK, panel)


def free_port(address):
    """A port free at the address now, for a port number the test binds itself."""
    with socket.socket() as probe:
        probe.bind((str(address), 0))
        return probe.getsockname()[1]


@pytest.mark.asyncio
async def test_a_pairing_bind_that_ends_after_its_address_left_is_let_go(tmp_path, capsys, monkeypatch):
    target = other_address()
    pairing = free_port(target)
    async with running_ports(tmp_path, capsys, pairing_port=pairing) as env:
        assert await env.ports.listen([LOOPBACK, target]) == {target: phone_ports.PortsBound()}
        inside, release = asyncio.Event(), asyncio.Event()
        real_bind = phone_ports.PhonePorts._bind

        async def held_bind(self, listener, port, number):
            if port is phone.Port.PAIRING and listener.address == target:
                inside.set()
                await release.wait()
            return await real_bind(self, listener, port, number)
        monkeypatch.setattr(phone_ports.PhonePorts, "_bind", held_bind)
        # The first address's close held until the window opened, so its pairing bind starts at the second meanwhile.
        closing, go_on = asyncio.Event(), asyncio.Event()
        real_end = phone_ports.PhonePorts._end

        async def held_end(self, listener, servers, connections):
            if listener.address == LOOPBACK:
                closing.set()
                await go_on.wait()
            await real_end(self, listener, servers, connections)
        monkeypatch.setattr(phone_ports.PhonePorts, "_end", held_end)
        leaving = asyncio.ensure_future(env.ports.listen([]))
        await closing.wait()
        assert list(env.ports.listeners) == [target]
        env.access.open_window()
        await inside.wait()
        go_on.set()
        await leaving
        assert env.ports.listeners == {}
        release.set()
        await env.ports.pairing_settled()
        await refused(target, pairing)


@pytest.mark.asyncio
async def test_a_connection_accepted_as_its_address_closes_is_refused_and_holds_no_slot(tmp_path, capsys):
    target = other_address()
    async with running_ports(tmp_path, capsys) as env:
        assert await env.ports.listen([LOOPBACK, target]) == {target: phone_ports.PortsBound()}
        closed = env.ports.listeners[target]
        assert await env.ports.listen([LOOPBACK]) == {}
        # A connection its server had accepted, reaching the gateway only now that its address has closed.
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            reader, writer = await asyncio.open_connection(*server.getsockname())
            accepted, _ = server.accept()
        await asyncio.get_running_loop().connect_accepted_socket(
            lambda: phone_ports._PhoneConnection(env.ports, closed, phone.Port.PANEL), accepted)
        assert await asyncio.wait_for(reader.read(), 1) == b""
        writer.close()
        assert (closed.pending, closed.sources) == (0, {})
        assert env.ports.connections == set()
