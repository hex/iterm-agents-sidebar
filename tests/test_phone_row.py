# ABOUTME: Checks what PhoneAccess tells the Settings row: the window, its last outcome and each phone.
# ABOUTME: Drives the real owner and records file; the clock and disk are the only things held still.
import asyncio
import os

import pytest

import phone_pairing as pairing
import phone_records as records
from test_phone_pairing import DiskGate, access_at, confirmed_phone, redeem, until


@pytest.mark.asyncio
async def test_the_window_shows_its_code_its_wall_clock_close_and_the_request_it_holds(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        assert env.access.pairing_window() is None
        code = env.access.open_window()["code"]
        assert env.access.pairing_window() == {"code": code, "closes_at": 10000300, "request": None}
        env.clock.mono += 30
        offer = env.access.pair(code, "s" * 22, env.certificate, "Work iPhone", "127.0.0.1")
        assert env.access.pairing_window() == {"code": code, "closes_at": 10000120, "request": {
            "pending": offer.pending, "label": "Work iPhone", "number": offer.number, "state": "pending"}}
        disk.armed = True
        assert env.access.allow(offer.pending) is True
        await until(disk.started.is_set)
        assert env.access.pairing_window()["request"]["state"] == "allowed"
        disk.release.set()
        await until(lambda: env.access.pairings() != [])
        assert env.access.pairing_window() is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("end", "why"), [("deny", "denied"), ("window-expiry", "expired"),
                                          ("request-expiry", "expired"), ("write-fails", "not_saved"),
                                          ("paired", None)])
async def test_the_last_window_says_how_it_ended_until_another_opens(tmp_path, monkeypatch, end, why):
    async with access_at(tmp_path, monkeypatch) as env:
        assert env.access.ended() is None
        if end == "window-expiry":
            env.access.open_window()
            env.clock.mono += 300
        else:
            _, offer = redeem(env)
            assert env.access.ended() is None
            if end == "deny":
                assert env.access.deny(offer.pending) is True
            elif end == "request-expiry":
                env.clock.mono += 120
            else:
                if end == "write-fails":
                    def refuse(*args):
                        raise OSError("disk failure")
                    monkeypatch.setattr(os, "replace", refuse)
                    monkeypatch.setattr(pairing, "RECORDS_RETRY_SECONDS", 60)
                assert env.access.allow(offer.pending) is True
                await asyncio.wait_for(env.access.settle(), 1)
        assert env.access.state()["window"] is None
        assert env.access.ended() == why
        env.access.resume(pairing.SuspendCause.RECORDS_NOT_SAVED)
        env.access.open_window()
        assert env.access.ended() is None


@pytest.mark.asyncio
async def test_a_phone_is_verified_and_shows_when_it_was_seen_only_after_its_first_request(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        env.clock.wall += 5
        second = await confirmed_phone(env)
        assert env.access.phones() == [
            {"pairing": first, "label": "phone", "last_seen": None, "verified": False, "forgetting": False},
            {"pairing": second, "label": "phone", "last_seen": None, "verified": False, "forgetting": False}]
        env.access.seen(second)
        assert env.access.phones()[1] == {"pairing": second, "label": "phone", "last_seen": 10000005,
                                          "verified": True, "forgetting": False}
        env.clock.wall += 1
        env.access.seen(first)
        assert env.access.phones()[0]["last_seen"] == 10000006
        assert env.access.phones()[0]["verified"] is True


@pytest.mark.asyncio
async def test_a_record_seen_before_this_run_reads_verified(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        env.clock.wall += 60
        record = env.access._records[first]
        assert records.write_records(env.path, [records.Record(first, record.certificate, record.label, record.created,
                                                               record.created + 30)]) == records.Landed()
        opened = records.open_records(env.access.opened.lock, env.path, env.clock.wall)
        restarted = pairing.PhoneAccess(opened, env.logs.append)
        try:
            assert restarted.phones() == [{"pairing": first, "label": "phone", "last_seen": 10000030,
                                           "verified": True, "forgetting": False}]
        finally:
            await restarted.close()


@pytest.mark.asyncio
async def test_a_forget_shows_when_its_write_first_failed_and_records_not_saved_says_since(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        monkeypatch.setattr(pairing, "RECORDS_RETRY_SECONDS", 0.02)
        operation = os.replace
        failures = []
        def fail_twice(*args):
            if len(failures) < 2:
                failures.append(env.clock.wall)
                env.clock.wall += 7
                raise OSError("disk failure")
            return operation(*args)
        monkeypatch.setattr(os, "replace", fail_twice)
        env.clock.wall += 3
        assert env.access.forget(first) is True
        assert env.access.phones()[0]["forgetting"] is False
        await until(lambda: len(failures) == 1 and not env.access.active)
        assert env.access.phones()[0]["forgetting"] == 10000010
        assert env.access.suspended_since(pairing.SuspendCause.RECORDS_NOT_SAVED) == 10000010
        await until(lambda: len(failures) == 2)
        assert env.access.phones()[0]["forgetting"] == 10000010
        await until(lambda: env.access.active)
        assert env.access.phones() == []
        assert env.access.suspended_since(pairing.SuspendCause.RECORDS_NOT_SAVED) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["open", "pair", "allow", "deny", "forget", "suspend", "resume", "seen"])
async def test_every_change_the_row_shows_is_announced_after_the_loop_turns(tmp_path, monkeypatch, change):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env) if change in ("forget", "seen") else None
        if change in ("allow", "deny"):
            _, offer = redeem(env)
        if change == "resume":
            env.access.suspend(pairing.SuspendCause.RECORDS_NOT_SAVED)
        if change == "pair":
            code = env.access.open_window()["code"]
        await asyncio.sleep(0)
        changes = []
        env.access.on_change(lambda: changes.append(change))
        if change == "open":
            env.access.open_window()
        elif change == "pair":
            env.access.pair(code, "s" * 22, env.certificate, "phone", "127.0.0.1")
        elif change == "allow":
            assert env.access.allow(offer.pending) is True
        elif change == "deny":
            assert env.access.deny(offer.pending) is True
        elif change == "forget":
            assert env.access.forget(first) is True
        elif change == "suspend":
            env.access.suspend(pairing.SuspendCause.RECORDS_NOT_SAVED)
        elif change == "resume":
            env.access.resume(pairing.SuspendCause.RECORDS_NOT_SAVED)
        else:
            env.clock.wall += 1
            env.access.seen(first)
        assert changes == []
        await asyncio.sleep(0)
        assert changes != []
        await asyncio.wait_for(env.access.settle(), 1)


@pytest.mark.asyncio
async def test_settle_waits_for_every_queued_write(tmp_path, monkeypatch):
    disk = DiskGate()
    async with access_at(tmp_path, monkeypatch, disk) as env:
        first = await confirmed_phone(env)
        disk.armed = True
        assert env.access.forget(first) is True
        settling = asyncio.create_task(env.access.settle())
        await until(disk.started.is_set)
        await asyncio.sleep(0.01)
        assert settling.done() is False
        disk.release.set()
        await asyncio.wait_for(settling, 1)
        assert records.load_records(env.path) == []
