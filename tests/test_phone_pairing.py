# ABOUTME: Exercises pairing transitions and durable records through the real owner and filesystem.
# ABOUTME: Controls deadlines and disk completion to verify revocation and ordered writes.
import asyncio
import os
import re
import socket
import stat
import threading
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest

import phone
import phone_pairing as pairing
import phone_records as records
from test_phone import POLL_SECRET, pairing_certificate

#: Two source addresses on a local network: a device spending failed attempts, and the owner's phone.
FLOOD = "192.0.2.66"
OWNER = "192.0.2.41"


@asynccontextmanager
async def access_at(tmp_path, monkeypatch, write_fn=records.write_records):
    import phone_pairing as pairing

    clock = SimpleNamespace(mono=100.0, wall=10000000)
    monkeypatch.setattr(pairing, "time", SimpleNamespace(monotonic=lambda: clock.mono, time=lambda: clock.wall))
    env = SimpleNamespace(clock=clock, logs=[], path=tmp_path / "phones.json", certificate_count=0)
    env.certificate = certificate_for(env)
    lock = records.take_lock(tmp_path / "phones.lock")
    assert isinstance(lock, records.HeldLock)
    opened = records.open_records(lock, env.path, clock.wall)
    assert isinstance(opened, records.OpenedRecords)
    env.access = pairing.PhoneAccess(opened, log_fn=env.logs.append, write_fn=write_fn)
    try:
        yield env
    finally:
        if isinstance(write_fn, DiskGate):
            write_fn.release.set()
        await asyncio.wait_for(env.access.close(), 1)
        lock.release()


def certificate_for(env):
    folder = env.path.parent / f"certificate-{env.certificate_count}"
    env.certificate_count += 1
    folder.mkdir()
    result = phone.check_certificate(pairing_certificate(folder, ["basicConstraints=CA:FALSE"]).read_text())
    assert isinstance(result, phone.PhoneCertificate)
    return result


def redeem(env, secret=POLL_SECRET):
    window = env.access.open_window()
    code = window["code"]
    env.certificate = certificate_for(env)
    offer = env.access.pair(code, secret, env.certificate, "phone", OWNER)
    return code, offer


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong_code", ["wrong", "\ud800"])
async def test_window_and_single_use_redemption(tmp_path, monkeypatch, wrong_code):
    async with access_at(tmp_path, monkeypatch) as env:
        access = env.access
        assert access.state() == {"window": None, "requests": [], "phones": [], "suspended": []}
        assert access.pair("absent", POLL_SECRET, env.certificate, "phone", OWNER) is pairing.PairRefusal.NO_WINDOW
        code, offer = redeem(env)
        assert re.fullmatch(r"[A-Za-z0-9_-]{22}", code) is not None
        assert re.fullmatch(r"[A-Za-z0-9_-]{22}", offer.pending) is not None
        assert re.fullmatch(r"[0-9]{6}", offer.number) is not None
        window = {"code": code, "closes_in": 300, "used": True}
        request = {"pending": offer.pending, "number": offer.number, "label": "phone", "state": "pending"}
        assert access.state() == {"window": window, "requests": [request], "phones": [], "suspended": []}
        assert access.pair(code, POLL_SECRET, env.certificate, "different label", OWNER) == offer
        for secret, attempted, refusal in [("another-secret-placeholder", code, pairing.PairRefusal.CODE_USED),
                (POLL_SECRET, wrong_code, pairing.PairRefusal.CODE_USED)]:
            assert access.pair(attempted, secret, env.certificate, "phone", OWNER) is refusal
        assert access.state()["window"]["used"] is True
        assert access.pair("wrong", POLL_SECRET, env.certificate, "phone", OWNER) is pairing.PairRefusal.CODE_USED
        assert access.state()["window"] is not None
        assert access.pair("wrong", POLL_SECRET, env.certificate, "phone", OWNER) is pairing.PairRefusal.CODE_USED
        assert access.state() == {"window": window, "requests": [request], "phones": [], "suspended": []}
        assert access._window.failures == {}
        other = certificate_for(env)
        assert access.pair(code, POLL_SECRET, other, "phone", OWNER) is pairing.PairRefusal.CODE_USED
        assert access._window.failures == {}


@pytest.mark.asyncio
async def test_window_timeout_and_replacement(tmp_path, monkeypatch):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        monkeypatch.setattr(pairing, "PAIR_WINDOW_SECONDS", 5)
        code = env.access.open_window()["code"]
        env.clock.mono += 6
        assert env.access.pair(code, POLL_SECRET, env.certificate, "phone", OWNER) is pairing.PairRefusal.NO_WINDOW
        assert env.access.state() == {"window": None, "requests": [], "phones": [], "suspended": []}
        monkeypatch.setattr(pairing, "PAIR_WINDOW_SECONDS", 300)
        code = env.access.open_window()["code"]
        env.clock.mono += 270
        offer = env.access.pair(code, POLL_SECRET, env.certificate, "phone", OWNER)
        env.clock.mono += 31
        assert env.access.pair(code, POLL_SECRET, env.certificate, "phone", OWNER) == offer
        assert env.access.state()["window"]["closes_in"] == -1
        env.access.open_window()
        assert env.access.state()["requests"] == []
        code, second = redeem(env)
        env.access.open_window()
        assert env.access.state()["requests"] == []


@pytest.mark.asyncio
async def test_concurrent_redemptions_have_one_winner(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        code = env.access.open_window()["code"]
        async def attempt(secret):
            return env.access.pair(code, secret, env.certificate, "phone", OWNER)
        outcomes = await asyncio.gather(attempt(POLL_SECRET), attempt("another-secret-placeholder"))
        assert sum(isinstance(item, pairing.PairOffer) for item in outcomes) == 1
        assert [item for item in outcomes if not isinstance(item, pairing.PairOffer)] == [pairing.PairRefusal.CODE_USED]


@pytest.mark.asyncio
@pytest.mark.parametrize("window", ["absent", "expired", "used"])
async def test_stopping_takes_precedence_over_window_and_code_refusals(tmp_path, monkeypatch, window):
    async with access_at(tmp_path, monkeypatch) as env:
        if window != "absent":
            redeem(env)
        if window == "expired":
            env.clock.mono += 300
        await asyncio.wait_for(env.access.stop(), 1)
        before = env.access.state()
        for _ in range(6):
            assert env.access.pair("wrong", POLL_SECRET, env.certificate, "phone", OWNER) is pairing.PairRefusal.STOPPING
        unchanged = env.access.state() == before
        assert unchanged is True


def poll_request(offer):
    return phone.PollRequest(offer.pending, POLL_SECRET)


@pytest.mark.asyncio
async def test_allow_wakes_poll_when_the_certificate_record_lands(tmp_path, monkeypatch):
    import phone_pairing as pairing

    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        code, offer = redeem(env)
        monkeypatch.setattr(pairing, "POLL_WAIT_SECONDS", 0.01)
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("pending")
        monkeypatch.setattr(pairing, "POLL_WAIT_SECONDS", 1)
        waiting = asyncio.create_task(env.access.poll(poll_request(offer)))
        await asyncio.sleep(0)
        assert waiting.done() is False
        disk.armed = True
        assert env.access.allow(offer.pending) is True
        assert env.access.allow(offer.pending) is False
        assert env.access.deny(offer.pending) is False
        assert env.access.state()["requests"] == [{"pending": offer.pending, "number": offer.number, "label": "phone", "state": "allowed"}]
        await until(disk.started.is_set)
        assert waiting.done() is False
        assert env.access.pairings() == []
        assert env.access.pair(code, POLL_SECRET, env.certificate, "phone", OWNER) == offer
        disk.release.set()
        assert await asyncio.wait_for(waiting, 1) == pairing.PollState("paired")
        saved = records.load_records(env.path)
        assert len(saved) == 1
        assert re.fullmatch(r"[A-Za-z0-9_-]{22}", saved[0].pairing_id) is not None
        assert saved[0] == records.Record(saved[0].pairing_id, env.certificate, "phone", 10000000, 10000000)
        assert env.access.pairings() == [saved[0].pairing]
        assert env.access.state() == {"window": None, "requests": [], "phones": [
            {"pairing": saved[0].pairing_id, "label": "phone", "created": 10000000, "last_seen": 10000000, "forgetting": False}], "suspended": []}
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("paired")
        env.clock.mono += 119
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("paired")
        env.clock.mono += 1
        assert await env.access.poll(poll_request(offer)) is pairing.PollRefusal.NOT_THIS_REQUEST
        assert env.logs == []


@pytest.mark.asyncio
async def test_deny_wakes_poll_and_ended_requests_are_retained(tmp_path, monkeypatch):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        _, offer = redeem(env)
        waiting = asyncio.create_task(env.access.poll(poll_request(offer)))
        await asyncio.sleep(0)
        assert env.access.deny(offer.pending) is True
        assert env.access.deny(offer.pending) is False
        assert env.access.allow(offer.pending) is False
        assert await asyncio.wait_for(waiting, 1) == pairing.PollState("denied")
        assert env.access.state() == {"window": None, "requests": [], "phones": [], "suspended": []}
        env.clock.mono += 119
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("denied")
        env.clock.mono += 1
        assert await env.access.poll(poll_request(offer)) is pairing.PollRefusal.NOT_THIS_REQUEST


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["pending", "allowed", "replacement", "unobserved"])
async def test_request_expiration(tmp_path, monkeypatch, stage):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        _, offer = redeem(env)
        if stage == "allowed":
            assert env.access.allow(offer.pending) is True
        if stage == "replacement":
            env.access.open_window()
        else:
            env.clock.mono += 240 if stage == "unobserved" else 120
        if stage == "unobserved":
            assert await env.access.poll(poll_request(offer)) is pairing.PollRefusal.NOT_THIS_REQUEST
            return
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("expired")
        assert env.access.allow(offer.pending) is False
        env.clock.mono += 120
        assert await env.access.poll(poll_request(offer)) is pairing.PollRefusal.NOT_THIS_REQUEST


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong", ["secret", "id"])
async def test_poll_requires_the_bound_request(tmp_path, monkeypatch, wrong):
    async with access_at(tmp_path, monkeypatch) as env:
        _, offer = redeem(env)
        request = poll_request(offer)
        if wrong == "secret":
            request = replace(request, poll_secret="another-secret-placeholder")
        else:
            request = replace(request, pending_id="unknown-placeholder-22")
        assert await env.access.poll(request) is pairing.PollRefusal.NOT_THIS_REQUEST


async def until(predicate):
    async def wait():
        while not predicate():
            await asyncio.sleep(0.001)
    await asyncio.wait_for(wait(), 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["replace", "folder-fsync"])
async def test_failed_allow_retries_without_the_unsaved_phone(tmp_path, monkeypatch, capsys, failure):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        monkeypatch.setattr(pairing, "RECORDS_RETRY_SECONDS", 0.02)
        assert records.write_records(env.path, []) == records.Landed()
        before = env.path.read_bytes()
        code, offer = redeem(env)
        certificate = env.certificate
        operation = os.replace if failure == "replace" else os.fsync
        failed = False
        def fail_once(*args):
            nonlocal failed
            if not failed and (failure == "replace" or stat.S_ISDIR(os.fstat(args[0]).st_mode)):
                failed = True
                raise OSError("disk failure")
            return operation(*args)
        monkeypatch.setattr(os, "replace" if failure == "replace" else "fsync", fail_once)
        assert env.access.allow(offer.pending) is True
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert env.access.active is False
        assert env.access.state()["suspended"] == ["records not saved"]
        assert env.access.pairings() == []
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("failed")
        if failure == "replace":
            assert env.path.read_bytes() == before
        else:
            assert len(records.load_records(env.path)) == 1
        await until(lambda: env.access.active)
        assert env.path.read_bytes() == before
        step = "replace records" if failure == "replace" else "fsync records folder"
        assert env.logs == [f"phone records not saved: {step}: disk failure"]
        opened = records.open_records(env.access.opened.lock, env.path, env.clock.wall)
        restarted = pairing.PhoneAccess(opened, env.logs.append)
        try:
            assert restarted.state() == {"window": None, "requests": [], "phones": [], "suspended": []}
            assert restarted.pairings() == []
        finally:
            await restarted.close()
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("failed")
        await confirmed_phone(env)
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", "")
        assert all(value not in "\n".join(env.logs) for value in (code, POLL_SECRET, certificate.pem))


class DiskGate:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.armed = False
        self.history = []

    def __call__(self, path, contents):
        if self.armed:
            self.armed = False
            self.started.set()
            if not self.release.wait(2):
                raise RuntimeError("test did not release disk write")
        result = records.write_records(path, contents)
        self.history.append(list(contents))
        return result


async def confirmed_phone(env):
    _, offer = redeem(env)
    assert env.access.allow(offer.pending) is True
    assert await asyncio.wait_for(env.access.poll(poll_request(offer)), 1) == pairing.PollState("paired")
    return env.access.pairings()[-1].pairing_id


def allow_again(env):
    code = env.access.open_window()["code"]
    offer = env.access.pair(code, POLL_SECRET, env.certificate, "phone", OWNER)
    assert env.access.allow(offer.pending) is True
    return offer


@pytest.mark.asyncio
async def test_pairing_again_replaces_the_record_for_the_certificate(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch, DiskGate()) as env:
        first = await confirmed_phone(env)
        offer = allow_again(env)
        await asyncio.wait_for(env.access.settle(), 1)
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("paired")
        saved, = records.load_records(env.path)
        assert saved.certificate == env.certificate
        assert saved.pairing_id != first
        assert env.access.pairings() == [saved.pairing]


@pytest.mark.asyncio
async def test_failed_repeat_pairing_keeps_the_earlier_record_and_suspends_access(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch, DiskGate()) as env:
        first = await confirmed_phone(env)
        before = records.load_records(env.path)
        generation = env.access.generation
        task = pairing.FromPhone(env.access, first, generation).dispatch(asyncio.Event().wait())
        env.access.write_fn = RefusingDiskGate()
        offer = allow_again(env)
        await asyncio.wait_for(env.access.settle(), 1)
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("failed")
        assert records.load_records(env.path) == before
        assert env.access.pairings() == [before[0].pairing]
        assert env.access.state()["suspended"] == ["records not saved"]
        assert env.access.generation == generation + 1
        assert task.cancelling() == 1
        await cancelled(task)
        assert env.logs == ["phone records not saved: disk full"]


@pytest.mark.asyncio
async def test_pairing_again_ends_the_earlier_work_only_when_the_write_lands(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        other = await confirmed_phone(env)
        first = await confirmed_phone(env)
        generation = env.access.generation
        task = pairing.FromPhone(env.access, first, generation).dispatch(asyncio.Event().wait())
        other_task = pairing.FromPhone(env.access, other, generation).dispatch(asyncio.Event().wait())
        gateway, daemon = socket.socketpair()
        with gateway, daemon, env.access.hold_lease(gateway, first, pairing.LeaseKind.LIVE):
            daemon.setblocking(False)
            disk.armed = True
            allow_again(env)
            await until(disk.started.is_set)
            assert task.cancelling() == 0
            with pytest.raises(BlockingIOError):
                daemon.recv(1)
            disk.release.set()
            await asyncio.wait_for(env.access.settle(), 1)
            assert task.cancelling() == 1
            await cancelled(task)
            assert daemon.recv(1) == b""
            assert other_task.cancelling() == 0
            assert env.access.admits(other, env.access.generation)


@pytest.mark.asyncio
async def test_forget_revokes_immediately_and_waits_for_disk_in_local_state(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        first = await confirmed_phone(env)
        window = env.access.open_window()
        generation = env.access.generation
        disk.armed = True
        assert env.access.forget(first) is True
        assert env.access.pairings() == []
        assert env.access.generation == generation + 1
        assert env.access.state() == {"window": None, "requests": [], "phones": [
            {"pairing": first, "label": "phone", "created": 10000000, "last_seen": 10000000, "forgetting": True}], "suspended": []}
        assert env.access.forget("unknown") is False
        await until(disk.started.is_set)
        assert len(records.load_records(env.path)) == 1
        disk.release.set()
        await until(lambda: env.access.state()["phones"] == [])
        assert records.load_records(env.path) == []


@pytest.mark.asyncio
async def test_unknown_forget_preserves_the_window_and_pending_request(tmp_path, monkeypatch):
    import phone_pairing as pairing

    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        monkeypatch.setattr(pairing, "POLL_WAIT_SECONDS", 0.01)
        _, offer = redeem(env)
        before = env.access.state()
        generation = env.access.generation
        assert env.access.forget("unknown") is False
        unchanged = env.access.state() == before
        assert unchanged is True
        assert env.access.generation == generation
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("pending")
        assert env.path.exists() is False
    assert disk.history == []


@pytest.mark.asyncio
async def test_forget_failure_suspends_until_retry_lands(tmp_path, monkeypatch):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        monkeypatch.setattr(pairing, "RECORDS_RETRY_SECONDS", 0.02)
        operation = os.replace
        failures = 0
        def fail_twice(*args):
            nonlocal failures
            if failures < 2:
                failures += 1
                raise OSError("disk failure")
            return operation(*args)
        monkeypatch.setattr(os, "replace", fail_twice)
        assert env.access.forget(first) is True
        await until(lambda: not env.access.active)
        assert env.access.state()["phones"][0]["forgetting"] is True
        await until(lambda: env.access.active)
        assert records.load_records(env.path) == []
        assert env.access.state() == {"window": None, "requests": [], "phones": [], "suspended": []}
        assert env.logs == ["phone records not saved: replace records: disk failure"] * 2


@pytest.mark.asyncio
@pytest.mark.parametrize("interval", [0, 86400])
async def test_seen_updates_memory_and_limits_disk_writes(tmp_path, monkeypatch, interval):
    import phone_pairing as pairing

    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        first = await confirmed_phone(env)
        monkeypatch.setattr(pairing, "LAST_SEEN_WRITE_SECONDS", interval)
        env.clock.wall += 10
        env.access.seen(first)
        assert env.access.state()["phones"][0]["last_seen"] == 10000010
        await until(lambda: len(disk.history) == 2)
        assert records.load_records(env.path)[0].last_seen == 10000010
        env.clock.wall += 10
        env.access.seen(first)
        assert env.access.state()["phones"][0]["last_seen"] == 10000020
        if interval == 0:
            await until(lambda: len(disk.history) == 3)
        else:
            await asyncio.sleep(0.02)
            assert len(disk.history) == 2
        assert records.load_records(env.path)[0].last_seen == (10000020 if interval == 0 else 10000010)


@pytest.mark.asyncio
async def test_restart_drops_pending_requests(tmp_path, monkeypatch):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        redeem(env)
        opened = records.open_records(env.access.opened.lock, env.path, env.clock.wall)
        restarted = pairing.PhoneAccess(opened, env.logs.append)
        try:
            assert restarted.state() == {"window": None, "requests": [], "phones": [], "suspended": []}
            assert restarted.pairings() == []
        finally:
            await restarted.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("event", ["suspend", "resume", "forget", "forget-other"])
async def test_phone_authority_requires_current_generation(tmp_path, monkeypatch, event):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        second = await confirmed_phone(env)
        asker = pairing.FromPhone(env.access, first, env.access.generation)
        assert asker.admits() is True
        assert pairing.FromPhone(env.access, None, env.access.generation).admits() is False
        if event in ("suspend", "resume"):
            env.access.suspend("identity unavailable")
            if event == "resume":
                env.access.resume("identity unavailable")
                assert env.access.active is True
        else:
            assert env.access.forget(second if event == "forget-other" else first) is True
        assert asker.admits() is False


async def cancelled(task):
    outcomes = await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 1)
    assert len(outcomes) == 1
    assert isinstance(outcomes[0], asyncio.CancelledError)


@pytest.mark.asyncio
async def test_suspension_cancels_dispatched_work_once_per_cause(tmp_path, monkeypatch):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        asker = pairing.FromPhone(env.access, first, env.access.generation)
        task = asker.dispatch(asyncio.Event().wait())
        await asyncio.sleep(0)
        env.access.suspend("identity unavailable")
        await cancelled(task)
        following = asker.dispatch(asyncio.Event().wait())
        await asyncio.sleep(0)
        env.access.suspend("identity unavailable")
        assert following.cancelling() == 0
        assert following.done() is False
        await asyncio.wait_for(env.access.close(), 1)
        await cancelled(following)


@pytest.mark.asyncio
async def test_forget_cancels_only_its_tasks_and_hold_can_mark_connections(tmp_path, monkeypatch):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        second = await confirmed_phone(env)
        first_asker = pairing.FromPhone(env.access, first, env.access.generation)
        second_asker = pairing.FromPhone(env.access, second, env.access.generation)
        first_task = first_asker.dispatch(asyncio.Event().wait())
        second_task = second_asker.dispatch(asyncio.Event().wait())
        marked = asyncio.create_task(asyncio.Event().wait())
        head = asyncio.create_task(asyncio.Event().wait())
        env.access.hold(marked, None)
        env.access.hold(marked, first)
        env.access.hold(head, None)
        await asyncio.sleep(0)
        assert env.access.forget(first) is True
        await cancelled(first_task)
        await cancelled(marked)
        assert second_task.cancelling() == 0
        assert head.cancelling() == 0
        assert second_asker.admits() is False
        env.access.suspend("identity unavailable")
        await cancelled(second_task)
        await cancelled(head)


@pytest.mark.asyncio
async def test_finished_work_is_released_and_mac_work_is_independent(tmp_path, monkeypatch):
    import phone_pairing as pairing
    import sidebar

    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        ready = asyncio.Event()
        ready.set()
        task = pairing.FromPhone(env.access, first, env.access.generation).dispatch(ready.wait())
        assert await asyncio.wait_for(task, 1) is True
        await asyncio.sleep(0)
        assert env.access.tasks == {}
        mac_ready = asyncio.Event()
        mac_task = sidebar.FROM_MAC.dispatch(mac_ready.wait())
        try:
            assert sidebar.FROM_MAC.admits() is True
            assert env.access.tasks == {}
            env.access.suspend("identity unavailable")
            assert mac_task.cancelling() == 0
            mac_ready.set()
            assert await asyncio.wait_for(mac_task, 1) is True
        finally:
            mac_task.cancel()
            await asyncio.wait_for(asyncio.gather(mac_task, return_exceptions=True), 1)


@pytest.mark.asyncio
async def test_stop_refuses_pairing_changes_and_is_idempotent(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        code, offer = redeem(env)
        generation = env.access.generation
        await asyncio.wait_for(env.access.stop(), 1)
        before = env.access.state()
        assert before["suspended"] == ["stopping"]
        assert env.access.generation == generation + 1
        assert env.access.active is False
        assert env.access.open_window() is None
        assert env.access.pair(code, POLL_SECRET, env.certificate, "phone", OWNER) is pairing.PairRefusal.STOPPING
        assert env.access.allow(offer.pending) is False
        assert env.access.deny(offer.pending) is False
        assert env.access.forget(first) is False
        unchanged = env.access.state() == before
        assert unchanged is True
        await asyncio.wait_for(env.access.stop(), 1)
        assert env.access.generation == generation + 1


@pytest.mark.asyncio
async def test_stop_waits_for_the_active_records_write(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        first = await confirmed_phone(env)
        disk.armed = True
        assert env.access.forget(first) is True
        await until(disk.started.is_set)
        stopping = asyncio.create_task(env.access.stop())
        try:
            await asyncio.sleep(0)
            assert env.access.active is False
            assert stopping.done() is False
            disk.release.set()
            await asyncio.wait_for(stopping, 1)
            assert records.load_records(env.path) == []
            assert len(disk.history) == 2
        finally:
            disk.release.set()
            stopping.cancel()
            await asyncio.wait_for(asyncio.gather(stopping, return_exceptions=True), 1)


@pytest.mark.asyncio
async def test_stop_retries_unsaved_records_without_waiting_for_retry_timer(tmp_path, monkeypatch):
    import phone_pairing as pairing

    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        monkeypatch.setattr(pairing, "RECORDS_RETRY_SECONDS", 60)
        operation = os.replace
        failed = False
        def fail_once(*args):
            nonlocal failed
            if not failed:
                failed = True
                raise OSError("disk failure")
            return operation(*args)
        monkeypatch.setattr(os, "replace", fail_once)
        assert env.access.forget(first) is True
        await until(lambda: not env.access.active)
        assert len(records.load_records(env.path)) == 1
        await asyncio.wait_for(env.access.stop(), 1)
        assert records.load_records(env.path) == []
        assert env.access.state()["suspended"] == ["stopping"]
        assert env.logs == ["phone records not saved: replace records: disk failure"]


@pytest.mark.asyncio
async def test_five_failed_attempts_end_their_sources_turn_in_an_unused_window_and_no_other(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        env.access.failed_attempt(FLOOD)
        window = env.access.open_window()
        assert env.access._window.failures == {}
        for count in range(1, 5):
            assert env.access.pair("wrong", POLL_SECRET, env.certificate, "phone", FLOOD) is pairing.PairRefusal.WRONG_CODE
            assert env.access._window.failures == {FLOOD: count}
        env.access.failed_attempt(FLOOD)
        assert env.access._window.failures == {FLOOD: 5}
        # Its turn is over, the right code included, and a refusal of it counts nothing more; the window stays.
        assert env.access.pair(window["code"], POLL_SECRET, env.certificate, "phone", FLOOD) is (
            pairing.PairRefusal.TOO_MANY_ATTEMPTS)
        assert env.access._window.failures == {FLOOD: 5}
        assert env.access.state()["window"] == {"code": window["code"], "closes_in": 300, "used": False}
        # Another source pairs in the same window, and once its code is used nothing counts.
        offer = env.access.pair(window["code"], POLL_SECRET, env.certificate, "phone", OWNER)
        assert isinstance(offer, pairing.PairOffer)
        before = env.access.state()
        for _ in range(6):
            env.access.failed_attempt(FLOOD)
            env.access.failed_attempt(OWNER)
        assert env.access.state() == before
        assert env.access._window.failures == {FLOOD: 5}
        # The count is the window's: the next one gives every source its five again.
        env.access.open_window()
        assert env.access._window.failures == {}
        assert env.access.pair("wrong", POLL_SECRET, env.certificate, "phone", FLOOD) is pairing.PairRefusal.WRONG_CODE


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["window-closed", "suspended", "already-allowed"])
async def test_allow_requires_a_pending_eligible_request_in_its_active_window(tmp_path, monkeypatch, change):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        _, offer = redeem(env)
        if change == "window-closed":
            env.access._window = pairing.Closed()
        elif change == "suspended":
            env.access.suspend("identity unavailable")
        else:
            disk.armed = True
            assert env.access.allow(offer.pending) is True
        before = env.access.state()
        assert env.access.allow(offer.pending) is False
        assert env.access.state() == before


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["pending", "allowed"])
async def test_suspension_closes_the_window_and_expires_unwritten_requests(tmp_path, monkeypatch, stage):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        _, offer = redeem(env)
        if stage == "allowed":
            assert env.access.allow(offer.pending) is True
        env.access.suspend("identity unavailable")
        assert env.access.state() == {"window": None, "requests": [], "phones": [], "suspended": ["identity unavailable"]}
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("expired")
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert records.load_records(env.path) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["suspend", "resume", "forget", "generation", "window-closed", "deadline"])
async def test_queued_allow_rechecks_before_starting_its_record_write(tmp_path, monkeypatch, change):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        first = await confirmed_phone(env)
        monkeypatch.setattr(pairing, "LAST_SEEN_WRITE_SECONDS", 0)
        disk.armed = True
        env.clock.wall += 1
        env.access.seen(first)
        await until(disk.started.is_set)
        _, offer = redeem(env)
        assert env.access.allow(offer.pending) is True
        generation = env.access.generation
        if change == "forget":
            assert env.access.forget(first) is True
        elif change in ("suspend", "resume"):
            env.access.suspend("identity unavailable")
            assert env.access.generation == generation + 1
            env.access.suspend("identity unavailable")
            assert env.access.generation == generation + 1
            if change == "resume":
                env.access.resume("identity unavailable")
                assert env.access.active is True
        elif change == "generation":
            env.access._generation += 1
        elif change == "window-closed":
            env.access._window = pairing.Closed()
        else:
            env.clock.mono += 120
        disk.release.set()
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("expired")
        expected = [] if change == "forget" else [first]
        assert [record.pairing_id for record in records.load_records(env.path)] == expected
        assert [item.pairing_id for item in env.access.pairings()] == expected
        assert len(disk.history) == (4 if change == "forget" else 3)
        assert all(record.certificate != env.certificate for snapshot in disk.history for record in snapshot)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["deadline", "forget", "suspend", "generation", "window-closed"])
async def test_allow_that_lands_after_its_check_fails_is_rewritten_before_resume(tmp_path, monkeypatch, change):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        first = await confirmed_phone(env)
        _, offer = redeem(env)
        certificate = env.certificate
        disk.armed = True
        assert env.access.allow(offer.pending) is True
        await until(disk.started.is_set)
        if change == "deadline":
            env.clock.mono += 120
        elif change == "forget":
            assert env.access.forget(first) is True
        elif change == "suspend":
            env.access.suspend("identity unavailable")
        elif change == "generation":
            env.access._generation += 1
        else:
            env.access._window = pairing.Closed()
        monkeypatch.setattr(pairing, "RECORDS_RETRY_SECONDS", 60)
        disk.release.set()
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("failed")
        assert env.access.pairings() == ([] if change == "forget" else [records.load_records(env.path)[0].pairing])
        if change != "forget":
            assert env.access.state()["suspended"] == (["identity unavailable", "records not saved"] if change == "suspend" else ["records not saved"])
            assert certificate in [record.certificate for record in records.load_records(env.path)]
            env.access._queue_write()
            await asyncio.wait_for(env.access._queue.join(), 1)
        assert [record.pairing_id for record in records.load_records(env.path)] == ([] if change == "forget" else [first])
        assert env.access.state()["suspended"] == (["identity unavailable"] if change == "suspend" else [])
        assert certificate not in [record.certificate for record in records.load_records(env.path)]
        failed_pairing = disk.history[1][-1].pairing_id
        assert [[record.pairing_id for record in snapshot] for snapshot in disk.history] == [
            [first], [first, failed_pairing], [] if change == "forget" else [first]]


@pytest.mark.asyncio
async def test_failed_allow_write_ends_failed_and_retries_without_the_certificate(tmp_path, monkeypatch):
    failed = False
    def write(path, contents):
        nonlocal failed
        if not failed:
            failed = True
            path.parent.chmod(0o500)
            try:
                result = records.write_records(path, contents)
            finally:
                path.parent.chmod(0o700)
            assert isinstance(result, records.NotWritten)
            return result
        return records.write_records(path, contents)
    async with access_at(tmp_path, monkeypatch, write) as env:
        monkeypatch.setattr(pairing, "RECORDS_RETRY_SECONDS", 60)
        code, offer = redeem(env)
        assert env.access.allow(offer.pending) is True
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("failed")
        assert env.access.state() == {"window": None, "requests": [], "phones": [], "suspended": ["records not saved"]}
        assert env.access.pairings() == []
        assert records.load_records(env.path) == []
        assert len(env.logs) == 1
        assert env.logs[0].startswith("phone records not saved: create temporary file: [Errno 13] Permission denied:")
        assert all(secret not in "\n".join(env.logs) for secret in (code, POLL_SECRET, env.certificate.pem))
        env.access._queue_write()
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert env.access.active is True
        assert records.load_records(env.path) == []


@pytest.mark.asyncio
async def test_live_certificates_exclude_pending_writes_and_forgotten_pairings(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        assert env.access.certificates() == []
        first = await confirmed_phone(env)
        first_pem = env.certificate.pem
        assert env.access.certificates() == [first_pem]
        env.clock.wall += 1
        _, offer = redeem(env)
        second_pem = env.certificate.pem
        disk.armed = True
        assert env.access.allow(offer.pending) is True
        await until(disk.started.is_set)
        assert env.access.certificates() == [first_pem]
        disk.release.set()
        assert await asyncio.wait_for(env.access.poll(poll_request(offer)), 1) == pairing.PollState("paired")
        assert env.access.certificates() == [first_pem, second_pem]
        disk.started.clear()
        disk.release.clear()
        disk.armed = True
        assert env.access.forget(first) is True
        assert env.access.certificates() == [second_pem]
        await until(disk.started.is_set)
        assert len(records.load_records(env.path)) == 2
        disk.release.set()
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert env.access.certificates() == [second_pem]


@pytest.mark.asyncio
@pytest.mark.parametrize("transition", ["close-window", "window-expiry", "deny", "request-expiry", "suspend", "forget", "stop", "close"])
async def test_window_hooks_run_after_the_loop_turns_for_each_transition(tmp_path, monkeypatch, transition):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env) if transition == "forget" else None
        events = []
        env.access.watch(lambda: events.append(("window", env.access.state()["window"] is not None)),
                         lambda: events.append(("pairings", len(env.access.certificates()))))
        if transition in ("deny", "request-expiry"):
            _, offer = redeem(env)
        else:
            env.access.open_window()
        assert events == []
        await asyncio.sleep(0)
        assert events == [("window", True)]
        events.clear()
        if transition == "close-window":
            env.access.close_window()
        elif transition in ("window-expiry", "request-expiry"):
            env.clock.mono += 300 if transition == "window-expiry" else 120
            env.access.state()
        elif transition == "deny":
            assert env.access.deny(offer.pending) is True
        elif transition == "suspend":
            env.access.suspend("identity unavailable")
        elif transition == "forget":
            assert env.access.forget(first) is True
        else:
            task = asyncio.create_task(env.access.stop() if transition == "stop" else env.access.close())
            assert events == []
            await asyncio.wait_for(task, 1)
        if transition not in ("stop", "close"):
            assert events == []
        await asyncio.sleep(0)
        assert events == ([("pairings", 0), ("window", False)] if transition == "forget" else [("window", False)])
        assert env.access.state()["window"] is None


@pytest.mark.asyncio
async def test_pairing_hook_runs_only_after_the_certificate_lands(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        events = []
        env.access.watch(lambda: events.append(("window", env.access.state()["window"] is not None)),
                         lambda: events.append(("pairings", env.access.certificates())))
        _, offer = redeem(env)
        assert events == []
        await asyncio.sleep(0)
        assert events == [("window", True)]
        events.clear()
        disk.armed = True
        assert env.access.allow(offer.pending) is True
        assert events == []
        await until(disk.started.is_set)
        assert events == []
        disk.release.set()
        assert await asyncio.wait_for(env.access.poll(poll_request(offer)), 1) == pairing.PollState("paired")
        await asyncio.sleep(0)
        assert events == [("pairings", [env.certificate.pem]), ("window", False)]


@pytest.mark.asyncio
async def test_an_allowed_request_behind_a_stalled_write_expires_at_its_deadline(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        earlier = await confirmed_phone(env)
        disk.armed = True
        assert env.access.forget(earlier) is True
        await until(disk.started.is_set)
        _, offer = redeem(env)
        assert env.access.allow(offer.pending) is True
        env.clock.mono += 120
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("expired")
        env.clock.mono += 60
        disk.release.set()
        await asyncio.wait_for(env.access._queue.join(), 1)
        assert env.access.pairings() == []
        assert await env.access.poll(poll_request(offer)) == pairing.PollState("expired")
        env.clock.mono += 60
        assert await env.access.poll(poll_request(offer)) is pairing.PollRefusal.NOT_THIS_REQUEST
        assert env.logs == []


@pytest.mark.asyncio
async def test_no_window_opens_and_no_pair_is_accepted_while_suspended(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        env.access.suspend("identity unavailable")
        assert env.access.open_window() is None
        assert env.access.pair("any-code", POLL_SECRET, env.certificate, "phone", OWNER) is pairing.PairRefusal.NO_WINDOW
        assert env.access.state() == {"window": None, "requests": [], "phones": [], "suspended": ["identity unavailable"]}
        env.access.resume("identity unavailable")
        assert env.access.open_window() is not None


@pytest.mark.asyncio
async def test_a_state_change_the_request_machine_does_not_allow_raises_and_changes_nothing(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        _, offer = redeem(env)
        assert env.access.deny(offer.pending) is True
        request = env.access._requests[offer.pending]
        with pytest.raises(ValueError) as refused:
            env.access._transition(request, pairing.RequestState.ALLOWED)
        assert str(refused.value) == "a request cannot go from denied to allowed"
        assert request.state is pairing.RequestState.DENIED


class RefusingDiskGate(DiskGate):
    """A disk that holds the armed write, then refuses every write."""

    def __call__(self, path, contents):
        if self.armed:
            self.armed = False
            self.started.set()
            if not self.release.wait(2):
                raise RuntimeError("test did not release disk write")
        self.history.append(list(contents))
        return records.NotWritten("disk full")


async def stop_with_an_allow_in_flight(env, disk, offer, stops):
    disk.armed = True
    assert env.access.allow(offer.pending) is True
    await until(disk.started.is_set)
    stopping = [asyncio.create_task(env.access.stop()) for _ in range(stops)]
    await until(lambda: env.access._stopping)
    disk.release.set()
    await asyncio.wait_for(asyncio.gather(*stopping), 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("stops", [1, 2])
async def test_a_stop_rewrites_the_records_without_an_allow_whose_write_was_in_flight(tmp_path, monkeypatch, stops):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        _, offer = redeem(env)
        await stop_with_an_allow_in_flight(env, disk, offer, stops)
        assert await asyncio.wait_for(env.access.poll(poll_request(offer)), 1) == pairing.PollState("failed")
        assert [len(written) for written in disk.history] == [1, 0]
        assert env.access.state()["suspended"] == ["stopping"]
        next_lock = records.take_lock(tmp_path / "phones-next-start.lock")
        assert isinstance(next_lock, records.HeldLock)
        reopened = records.open_records(next_lock, env.path, env.clock.wall)
        next_lock.release()
        assert isinstance(reopened, records.OpenedRecords)
        assert reopened.records == []


@pytest.mark.asyncio
async def test_a_stop_tries_one_rewrite_and_gives_up_when_the_disk_refuses_it(tmp_path, monkeypatch):
    disk = RefusingDiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        _, offer = redeem(env)
        await stop_with_an_allow_in_flight(env, disk, offer, 1)
        assert await asyncio.wait_for(env.access.poll(poll_request(offer)), 1) == pairing.PollState("failed")
        assert [len(written) for written in disk.history] == [1, 0]
        assert env.access.state()["suspended"] == ["stopping", "records not saved"]


@pytest.mark.asyncio
async def test_a_request_past_its_deadline_ends_as_its_write_in_flight_decides(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        _, offer = redeem(env)
        disk.armed = True
        assert env.access.allow(offer.pending) is True
        await until(disk.started.is_set)
        env.clock.mono += 130
        assert env.access.state()["requests"] == [
            {"pending": offer.pending, "number": offer.number, "label": "phone", "state": "allowed"}]
        disk.release.set()
        await until(lambda: len(disk.history) == 1)
        assert await asyncio.wait_for(env.access.poll(poll_request(offer)), 1) == pairing.PollState("failed")
        assert env.access._writer.done() is False
        assert env.access.state()["suspended"] == ["records not saved"]
