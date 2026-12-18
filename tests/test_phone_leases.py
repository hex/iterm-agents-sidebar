# ABOUTME: PhoneAccess holds the gateway's end of each lease and shuts it on revocation: which leases each revocation
# ABOUTME: shuts, read from the daemon's end of a real socket pair right after the revocation returns.
import asyncio
import socket
from contextlib import ExitStack

import pytest

import phone_pairing as pairing
from test_phone_pairing import access_at, poll_request, redeem

REQUEST, LIVE = pairing.LeaseKind.REQUEST, pairing.LeaseKind.LIVE


async def paired(env):
    """A phone paired -> its pairing id."""
    _, offer = redeem(env)
    assert env.access.allow(offer.pending) is True
    assert await asyncio.wait_for(env.access.poll(poll_request(offer)), 1) == pairing.PollState("paired")
    return env.access.pairings()[-1].pairing_id


def daemon_reads(daemon_end):
    """What the daemon's peek reads on its end of a lease: "end" once the gateway shut it, else "open"."""
    try:
        return "end" if daemon_end.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b"" else "data"
    except BlockingIOError:
        return "open"


class Leases:
    """Leases held under `access`, each a real socket pair: the gateway's end registered, the daemon's end kept to
    read from."""

    def __init__(self, access, stack):
        self.access, self.stack, self.gateway_ends, self.daemon_ends = access, stack, {}, {}

    def hold(self, name, pairing_id, kind):
        gateway_end, daemon_end = socket.socketpair()
        self.stack.enter_context(gateway_end)
        self.stack.enter_context(daemon_end)
        self.stack.enter_context(self.access.hold_lease(gateway_end, pairing_id, kind))
        self.gateway_ends[name], self.daemon_ends[name] = gateway_end, daemon_end

    def reads(self):
        return {name: daemon_reads(end) for name, end in self.daemon_ends.items()}


@pytest.mark.asyncio
async def test_forget_shuts_every_request_lease_and_the_forgotten_phones_live_only(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        first, second = await paired(env), await paired(env)
        with ExitStack() as stack:
            leases = Leases(env.access, stack)
            leases.hold("first request", first, REQUEST)
            leases.hold("second request", second, REQUEST)
            leases.hold("first live", first, LIVE)
            leases.hold("second live", second, LIVE)

            assert env.access.forget(first) is True

            assert leases.reads() == {"first request": "end", "second request": "end",
                                      "first live": "end", "second live": "open"}


async def suspend_by_cause(access):
    access.suspend(pairing.SuspendCause.RESETTING)


async def turn_off(access):
    await access.close()


async def stop(access):
    await access.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("revoke", [suspend_by_cause, turn_off, stop], ids=["a new suspension cause", "off", "stop"])
async def test_every_suspension_shuts_every_lease_streams_included(tmp_path, monkeypatch, revoke):
    async with access_at(tmp_path, monkeypatch) as env:
        first, second = await paired(env), await paired(env)
        with ExitStack() as stack:
            leases = Leases(env.access, stack)
            leases.hold("first request", first, REQUEST)
            leases.hold("first live", first, LIVE)
            leases.hold("second live", second, LIVE)

            await revoke(env.access)

            assert leases.reads() == {"first request": "end", "first live": "end", "second live": "end"}


@pytest.mark.asyncio
async def test_a_cause_already_suspending_shuts_no_lease_held_since(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await paired(env)
        env.access.suspend(pairing.SuspendCause.RESETTING)
        with ExitStack() as stack:
            leases = Leases(env.access, stack)
            leases.hold("held after", first, REQUEST)

            env.access.suspend(pairing.SuspendCause.RESETTING)

            assert leases.reads() == {"held after": "open"}


def already_shut(gateway_end, daemon_end):
    gateway_end.shutdown(socket.SHUT_WR)


def daemon_end_closed(gateway_end, daemon_end):
    daemon_end.close()


def gateway_end_closed(gateway_end, daemon_end):
    gateway_end.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("before", [already_shut, daemon_end_closed, gateway_end_closed],
                         ids=["shut already", "its daemon end closed", "its socket closed"])
async def test_a_lease_that_cannot_be_shut_again_counts_as_shut(tmp_path, monkeypatch, before):
    """Measured: the second shutdown and the one on a closed daemon end raise ENOTCONN, the one on a closed
    socket EBADF; each lease is shut, and the revocation goes on to the next."""
    async with access_at(tmp_path, monkeypatch) as env:
        first = await paired(env)
        with ExitStack() as stack:
            leases = Leases(env.access, stack)
            leases.hold("odd", first, REQUEST)
            leases.hold("plain", first, LIVE)
            before(leases.gateway_ends["odd"], leases.daemon_ends["odd"])

            env.access.suspend(pairing.SuspendCause.RESETTING)

            assert daemon_reads(leases.daemon_ends["plain"]) == "end"
            assert env.logs == []


@pytest.mark.asyncio
async def test_a_lease_whose_block_raised_is_released_and_no_later_revocation_touches_it(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await paired(env)
        gateway_end, daemon_end = socket.socketpair()
        with gateway_end, daemon_end:
            with pytest.raises(RuntimeError, match="the forward failed"):
                with env.access.hold_lease(gateway_end, first, REQUEST):
                    raise RuntimeError("the forward failed")

            env.access.suspend(pairing.SuspendCause.RESETTING)

            assert daemon_reads(daemon_end) == "open"
