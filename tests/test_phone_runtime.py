# ABOUTME: The gateway runtime's own duties, beside the switch it moved from: the phone_access setting read from the
# ABOUTME: settings file, what presence says of a pending pairing request, the page's routes, and the stop.
import asyncio
import json
import threading

import pytest

import phone_gateway
import phone_pairing
import phone_records
import phone_runtime
import sidebar
from test_phone_switch import (OFF, OFF_PAGE, page_route, record_for, settled, switch_at, turned_on, window_code,
                               write_records)


@pytest.mark.parametrize(("stored", "read"), [
    (None, False),
    ('{"phone_access": true}', True),
    ('{"phone_access": false, "sound": true}', False),
    ('{"sound": true}', False),
], ids=["no file", "on", "off", "no such key"])
def test_the_setting_is_read_from_the_settings_file_and_off_is_its_default(tmp_path, stored, read):
    path = tmp_path / "settings.json"
    if stored is not None:
        path.write_text(stored)
    assert phone_runtime.read_phone_access(path) is read


@pytest.mark.parametrize(("stored", "reason"), [
    ("{", "{path} is unreadable: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"),
    ("[true]", "{path} holds no settings object"),
    ('{"phone_access": "yes"}', "{path} holds phone_access as 'yes'"),
    ('{"phone_access": 1}', "{path} holds phone_access as 1"),
], ids=["half written", "no object", "a word", "a number"])
def test_a_settings_file_that_cannot_say_is_unread_with_its_reason(tmp_path, stored, reason):
    path = tmp_path / "settings.json"
    path.write_text(stored)
    assert phone_runtime.read_phone_access(path) == phone_runtime.SettingUnread(reason.format(path=path))


@pytest.mark.asyncio
async def test_the_start_and_each_reread_apply_what_the_file_holds_and_an_unreadable_file_reads_off_and_is_logged(
        tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, start=False) as env:
        path = env.app.settings_path
        path.write_text(json.dumps({"phone_access": True}))
        env.switch.start()
        await settled(lambda: env.row()["status"] == "ready")
        env.switch.reread()
        assert env.row()["status"] == "ready"
        path.write_text('{"phone_access": tr')
        env.switch.reread()
        await settled(lambda: env.row() == OFF and env.switch.idle())
        assert env.logs == [f"phone access reads as off: {path} is unreadable: Expecting value: line 1 column 18 (char 17)"]
        env.logs.clear()
        path.write_text(json.dumps({"phone_access": True}))
        env.switch.reread()
        await settled(lambda: env.row()["status"] == "ready")
        path.unlink()
        env.switch.reread()
        await settled(lambda: env.row() == OFF and env.switch.idle())
        assert env.logs == []


@pytest.mark.asyncio
async def test_presence_hears_a_pending_request_by_label_and_number_and_never_the_windows_code(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        assert env.switch.state() == phone_gateway.GatewayState("2026.11.10", 0, None)
        await turned_on(env)
        await settled(lambda: env.row()["window"] is not None)
        assert env.switch.state() == phone_gateway.GatewayState("2026.11.10", env.switch.rev, None)
        access, code = env.switch.access, window_code(env)
        offer = access.pair(code, "s" * 22, record_for(env).record.certificate, "Work iPhone", "127.0.0.1")
        pending = {"label": "Work iPhone", "number": offer.number}
        # Presence hears each change a turn of the loop or more after the row made it, so it is waited for.
        await settled(lambda: env.presence.current() == sidebar.PresenceState("2026.11.10", 1, env.switch.rev, pending))
        assert code not in phone_gateway.presence_message(env.switch.state()).decode()
        # The request stays allowed, and its notice gone, for as long as its records write takes.
        started, release = threading.Event(), threading.Event()

        def held_write(path, records):
            started.set()
            release.wait(5)
            return phone_records.write_records(path, records)

        access.write_fn = held_write
        assert access.allow(offer.pending) is True
        await settled(started.is_set)
        await settled(lambda: env.presence.current().pending is None)
        assert env.row()["window"]["request"]["state"] == "allowed"
        release.set()
        await settled(lambda: env.row()["phones"] != [])
        await settled(lambda: env.presence.current() == sidebar.PresenceState("2026.11.10", 1, env.switch.rev, None))


JSON = "application/json"


@pytest.mark.asyncio
async def test_the_pages_routes_refuse_an_unknown_name_and_a_malformed_body_and_pair_nothing(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        phones = env.row()["phones"]
        for action in ("allow", "deny", "forget"):
            key = "pairing" if action == "forget" else "pending"
            error = "no such phone" if action == "forget" else "no such request"
            assert page_route(env, "POST", "/phone/" + action, json.dumps({key: "unknown"}).encode()) == (
                409, JSON, json.dumps({"error": error}).encode())
            for body in (b"[]", json.dumps({key: 1}).encode(), json.dumps({key: None}).encode(), b"", b"[" * 100000):
                assert page_route(env, "POST", "/phone/" + action, body) == (
                    400, JSON, b'{"error": "malformed body"}')
        assert env.row()["phones"] == phones


@pytest.mark.asyncio
async def test_pair_from_the_page_is_answered_409_while_no_window_can_open_and_opens_one_once_it_can(
        tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        access = env.switch.access
        assert access.pairing_window() is None
        access.suspend(phone_pairing.SuspendCause.RECORDS_NOT_SAVED)
        assert page_route(env, "POST", "/phone/pair") == (409, JSON, b'{"error": "phone access is not ready"}')
        assert access.pairing_window() is None
        access.resume(phone_pairing.SuspendCause.RECORDS_NOT_SAVED)
        status, content_type, body = page_route(env, "POST", "/phone/pair")
        opened = json.loads(body)
        assert (status, content_type, set(opened), opened["closes_in"]) == (200, JSON, {"code", "closes_in"}, 300)
        assert access.pairing_window()["code"] == opened["code"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/phone/pair", "/phone/allow", "/phone/deny", "/phone/forget"])
async def test_the_pages_pairing_routes_answer_not_ready_while_phone_access_is_off(tmp_path, monkeypatch, path):
    async with switch_at(tmp_path, monkeypatch) as env:
        assert page_route(env, "POST", path, b'{"pending": "x", "pairing": "x"}') == (
            503, JSON, b'{"error": "phone access is not ready"}')
        assert page_route(env, "GET", "/phone") == (200, JSON, json.dumps(OFF_PAGE).encode())


@pytest.mark.asyncio
async def test_the_stop_closes_the_ports_waits_for_a_records_write_under_way_and_then_lets_the_lock_go(
        tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        await turned_on(env)
        panel, access = env.switch.ports.panel_port, env.switch.access
        started, release = threading.Event(), threading.Event()

        def held_write(path, records):
            started.set()
            release.wait(5)
            return phone_records.write_records(path, records)

        access.write_fn = held_write
        assert access.forget(one.record.pairing_id) is True
        await settled(started.is_set)
        stopping = asyncio.ensure_future(env.switch.stop())
        await asyncio.sleep(0.2)
        assert stopping.done() is False
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        assert access.state()["suspended"] == [phone_pairing.SuspendCause.STOPPING]
        assert isinstance(phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE), phone_records.LockHeld)
        assert len(phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE)) == 1
        release.set()
        await asyncio.wait_for(stopping, 5)
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
        lock = phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE)
        assert isinstance(lock, phone_records.HeldLock)
        lock.release()
        assert env.logs == []
        env.switch._stopping = False
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
