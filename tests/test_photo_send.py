# ABOUTME: Sends phone photos over the panel port and checks the prompt's keys and verdict on a stand-in pane.
import asyncio
import json
import os
import time
from urllib.parse import urlencode

import pytest

import phone_photo
import phone_ports
import sidebar
from phone_gateway import Reply
from test_answer_route import CheckingPane, KEPT_FRESH, check_marker, claude_session
from test_phone_photo import CLAUDE, json_answer, kept, photo_ports, send, shown, until


def test_photo_words():
    assert phone_photo.check_words("🎵" * 500) is None
    for words in [None, 1, "", "/run", "🎵" * 500 + "a", "\ud800", "a\n", "\x00", "\x1f", "\x7f", "\x80", "\x9f"]:
        assert phone_photo.check_words(words)


def query(**fields):
    return urlencode({"session": CLAUDE, "send": 1, **fields})


@pytest.mark.asyncio
async def test_photo_query(photo_ports):
    assert phone_ports.photo_session("/photo?" + query()).words == ""
    assert phone_ports.photo_session("/photo?" + query(words="a + 🎵")).words == "a + 🎵"
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        for extra in ["words=x", "send=", "send=0", "send=true", "kind=shot&send=1", "kind=shot&words=x",
                      "send=1&send=1", "send=1&words=", "send=1&words=%FF", "send=1&words=%2Frun",
                      "send=1&words=%0D", "send=1&words=%ZZ", "send=1&words=" + "a" * 2001]:
            assert (await send(env, query=urlencode({"session": CLAUDE}) + "&" + extra)).startswith(b"HTTP/1.1 400")
        assert not kept() and not env.typed


@pytest.mark.asyncio
async def test_only_the_requested_photo_answer_is_accepted(photo_ports):
    async with photo_ports() as env:
        async def answer(payload, sending):
            reply = Reply(200, "application/json", json.dumps(payload).encode())
            return await env.ports._typed_answer("photo", reply, phone_photo.FOLDER_PARTS, sending)

        assert await answer({"typed": True}, False) == (200, b'{"ok":true}')
        held = {"typed": False, "sent": "turn end"}
        assert await answer(held, True) == (200, b'{"ok":true,"sent":"turn end"}')
        assert (await answer(held, False))[0] == 503
        for invalid in [dict(held, typed=0), dict(held, sent="now"), dict(held, reason="extra")]:
            assert (await answer(invalid, True))[0] == 503
        for fields in [{"sent": "now"}, {"sent": "turn end"}, {"sent": "no", "reason": "held"}]:
            payload = {"typed": True, **fields}
            status, body = await answer(payload, True)
            assert status == 200 and json.loads(body) == {"ok": True, **fields}
            assert (await answer(payload, False))[0] == 503
        for fields in [{}, {"sent": "no"}, {"sent": "later"}, {"sent": "now", "reason": ""},
                       {"sent": "no", "reason": 1}, {"sent": "now", "typed": 1}, {"sent": "now", "extra": 0}]:
            assert (await answer({"typed": True, **fields}, True))[0] == 503


@pytest.mark.asyncio
async def test_daemon_checks_the_send_fields(photo_ports):
    async with photo_ports() as env:
        for extra in [{"send": 1}, {"send": False}, {"words": "x"}, {"send": True, "kind": "shot"},
                      {"send": True, "other": 1}, *({"send": True, "words": value}
                                                   for value in [False, "", "/run", "\n", "é" * 1001])]:
            body = json.dumps({"session_id": CLAUDE, "photo": "test", **extra}).encode()
            assert (await env.app.type_photo(body, sidebar.FROM_MAC))[0] == 400
        assert not env.typed


class ReportingPane(CheckingPane):
    """Reports photo edits and the empty prompt before the checked Enter's verdict."""

    def report(self, draft, photos):
        (self.folder / "photo-box.json").write_text(json.dumps({"photos": photos}))
        (self.folder / "draft.json").write_text(json.dumps({"draft": draft}))

    async def async_send_text(self, text, suppress_broadcast=False):
        if text == sidebar.QUEUED_ENTER:
            self.report(False, False)
        await super().async_send_text(text, suppress_broadcast)
        if text != sidebar.QUEUED_ENTER:
            self.report(True, text.startswith('@"'))


def box(env, state="idle", photos=True, *, report_edits=False):
    live = env.bridge.app.panes[CLAUDE]
    folder = claude_session(env.bridge, "photo", report=json.dumps({"draft": state == "idle"}))
    env.bridge.rows[0]["session_id"] = CLAUDE
    check_marker(folder, KEPT_FRESH)
    (folder / "photo-box.json").write_text(json.dumps({"photos": photos}))
    kind = ReportingPane if report_edits else CheckingPane
    pane = env.bridge.app.panes[CLAUDE] = kind(CLAUDE, env.typed, folder, {"sent": True})
    if report_edits:
        pane.report(False, False)
    pane.async_get_variable = live.async_get_variable
    row = sidebar.find_row(env.bridge.latest, CLAUDE)
    row["state"] = state
    return row, folder, pane, live


@pytest.mark.asyncio
@pytest.mark.parametrize("fields", [{}, {"words": "a + 🎵"}])
async def test_idle_photo_has_a_checked_enter(photo_ports, fields):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, _ = box(env, report_edits=True)
        assert await send(env, query=query(**fields)) == json_answer(200, {"ok": True, "sent": "now"})
        words = fields.get("words", "")
        assert pane.seen[1:] == ([(words, words)] if words else []) + [(sidebar.QUEUED_ENTER, words)]
        assert not (folder / "send.json").exists()
        assert "a + 🎵" not in str(env.logs)


@pytest.mark.asyncio
async def test_an_idle_send_does_not_submit_a_shot_already_in_the_prompt(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, _, pane, _ = box(env, report_edits=True)
        reply = await send(env, query=urlencode({"session": CLAUDE, "kind": "shot"}))
        shot, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
        assert reply == json_answer(200, {"ok": True, "photo": shot.name})
        assert await send(env, query=query(words="hello")) == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the prompt already held photos that were not sent"})
        name, = kept()
        assert pane.seen == [(phone_photo.stroke(shot.name, phone_photo.SHOT_PARTS), None),
                             (phone_photo.stroke(name), None)]


@pytest.mark.asyncio
async def test_a_shot_report_arriving_during_the_pane_check_prevents_enter(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, _, pane, live = box(env, report_edits=True)
        report = pane.report
        delayed = []
        pane.report = lambda draft, photos: delayed.append((draft, photos))
        reply = await send(env, query=urlencode({"session": CLAUDE, "kind": "shot"}))
        shot, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
        assert reply == json_answer(200, {"ok": True, "photo": shot.name})
        assert delayed == [(True, True)]
        pane.report = report

        async def slow_read(name):
            if delayed:
                # Release the shot report during the pane read, even on a slow test host.
                await asyncio.sleep(0.01)
                pane.report(*delayed.pop())
            return await live.async_get_variable(name)

        pane.async_get_variable = slow_read
        assert await send(env, query=query(words="hello")) == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the prompt already held photos that were not sent"})
        name, = kept()
        assert pane.seen == [(phone_photo.stroke(shot.name, phone_photo.SHOT_PARTS), None),
                             (phone_photo.stroke(name), None)]


@pytest.mark.asyncio
async def test_an_idle_send_types_no_enter_when_the_deciding_read_cannot_check(photo_ports, monkeypatch):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, _, pane, _ = box(env, report_edits=True)
        reply = await send(env, query=urlencode({"session": CLAUDE, "kind": "shot"}))
        shot, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
        assert reply == json_answer(200, {"ok": True, "photo": shot.name})
        read = env.bridge.photo_box
        readings = []

        def read_box(sid, conversation):
            if len(readings) == 1:
                # The check marker reads torn for the read right before the stroke only.
                with monkeypatch.context() as torn:
                    torn.setattr(sidebar.links, "checks_sends", lambda *args: False)
                    readings.append(read(sid, conversation))
            else:
                readings.append(read(sid, conversation))
            return readings[-1]

        monkeypatch.setattr(env.bridge, "photo_box", read_box)
        assert await send(env, query=query(words="hello")) == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the Mac could not check the prompt"})
        assert readings == ["photos", "unchecked"]
        name, = kept()
        assert pane.seen == [(phone_photo.stroke(shot.name, phone_photo.SHOT_PARTS), None),
                             (phone_photo.stroke(name), None)]


@pytest.mark.asyncio
async def test_an_idle_send_reads_the_empty_box_after_the_marker_returns(photo_ports, monkeypatch):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, live = box(env, report_edits=True)
        check_marker(folder, 60)
        read = env.bridge.photo_box
        events = []

        def read_box(sid, conversation):
            state = read(sid, conversation)
            if not pane.seen:
                events.append(state)
                if state == "unchecked":
                    check_marker(folder, KEPT_FRESH)
            return state

        async def read_pane(name):
            if not pane.seen:
                events.append("pane")
            return await live.async_get_variable(name)

        monkeypatch.setattr(env.bridge, "photo_box", read_box)
        pane.async_get_variable = read_pane
        assert await send(env, query=query(words="hi")) == json_answer(200, {"ok": True, "sent": "now"})
        assert events[0] == "unchecked" and events[-2:] == ["pane", "empty"]
        name, = kept()
        assert pane.seen == [(phone_photo.stroke(name), None), ("hi", "hi"), (sidebar.QUEUED_ENTER, "hi")]


@pytest.mark.asyncio
async def test_a_prompt_can_finish_while_a_photo_waits_for_the_box(photo_ports, monkeypatch, capsys):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, _ = box(env, report_edits=True)
        check_marker(folder, 60)
        read = env.bridge.photo_box
        waiting = asyncio.Event()

        def read_box(sid, conversation):
            state = read(sid, conversation)
            if state == "unchecked":
                waiting.set()
            return state

        monkeypatch.setattr(env.bridge, "photo_box", read_box)
        sending = asyncio.create_task(send(env, query=query(words="hello"), seconds=10))
        await until(waiting.is_set)
        answer = await env.bridge.act(CLAUDE, "prompt", "draft", sidebar.FROM_MAC)
        assert not sending.done() and pane.seen == [("draft", None)]
        assert answer is None
        check_marker(folder, KEPT_FRESH)
        assert await sending == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the prompt holds text typed at the Mac"})
        assert capsys.readouterr().out == "sidebar: page connected\nsidebar: prompt on w0t0p0:claude: ok\n"
        env.lives = 0  # its connect line is read above


@pytest.mark.asyncio
async def test_two_idle_sends_each_submit_their_own_photo_once(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, _ = box(env, report_edits=True)
        strokes = []
        for words in ("one", "two"):
            before = set(kept())
            assert await send(env, query=query(words=words)) == json_answer(200, {"ok": True, "sent": "now"})
            name, = set(kept()) - before
            strokes.extend([(phone_photo.stroke(name), None), (words, words), (sidebar.QUEUED_ENTER, words)])
            assert pane.seen == strokes
            assert json.loads((folder / "draft.json").read_text()) == {"draft": False}
            assert json.loads((folder / "photo-box.json").read_text()) == {"photos": False}


@pytest.mark.asyncio
async def test_mac_text_stays_in_the_box(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        box(env, photos=False)
        assert await send(env, query=query(words="hold"), seconds=10) == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the prompt holds text typed at the Mac"})
        assert len(env.typed) == len(kept()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("age", [None, 10], ids=["missing", "stale"])
async def test_an_unchecked_photo_is_not_reported_as_mac_text(photo_ports, monkeypatch, age):
    monkeypatch.setattr(sidebar, "PHOTO_BOX_SECONDS", 0.05)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, _, _ = box(env)
        check_marker(folder, age)
        assert await send(env, query=query(words="hi"), seconds=10) == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the Mac could not check the prompt"})
        assert len(env.typed) == len(kept()) == 1
        assert not (folder / "send.json").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["before upload", "under the answer lock"])
async def test_a_photo_without_a_running_plugin_cannot_be_checked(photo_ports, monkeypatch, when):
    monkeypatch.setattr(sidebar, "PHOTO_BOX_SECONDS", 0.05)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, live = box(env, report_edits=True)
        stale = time.time() - 60
        if when == "before upload":
            os.utime(folder / "ready", (stale, stale))
        else:
            async def read_state(name):
                if pane.seen:
                    os.utime(folder / "ready", (stale, stale))
                return await live.async_get_variable(name)

            pane.async_get_variable = read_state
        assert await send(env, query=query(words="hi"), seconds=10) == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the Mac could not check the prompt"})
        assert len(env.typed) == len(kept()) == 1
        assert not (folder / "send.json").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("marker", ["checks-sends", "ready"])
@pytest.mark.parametrize("returns, reason", [
    (True, "the prompt already held photos that were not sent"),
    (False, "the Mac could not check the prompt"),
])
async def test_an_idle_send_waits_for_the_box_before_adding_to_a_shot(photo_ports, monkeypatch, marker, returns, reason):
    if not returns:
        monkeypatch.setattr(sidebar, "PHOTO_BOX_SECONDS", 0.05)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, _ = box(env, report_edits=True)
        reply = await send(env, query=urlencode({"session": CLAUDE, "kind": "shot"}))
        shot, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
        assert reply == json_answer(200, {"ok": True, "photo": shot.name})
        stale = time.time() - 60
        os.utime(folder / marker, (stale, stale))
        read = env.bridge.photo_box
        readings = []

        def read_box(sid, conversation):
            state = read(sid, conversation)
            readings.append((len(pane.seen), state))
            if returns and len(readings) == 1:
                os.utime(folder / marker, None)
            return state

        monkeypatch.setattr(env.bridge, "photo_box", read_box)
        assert await send(env, query=query(words="hello"), seconds=10) == json_answer(
            200, {"ok": True, "sent": "no", "reason": reason})
        assert readings[0] == (1, "unchecked" if marker == "checks-sends" else "unknown")
        assert len(readings) >= 2 and readings[1][0] == 1
        name, = kept()
        assert pane.seen == [(phone_photo.stroke(shot.name, phone_photo.SHOT_PARTS), None),
                             (phone_photo.stroke(name), None)]


@pytest.mark.asyncio
@pytest.mark.parametrize("marker", ["checks-sends", "ready"])
async def test_an_idle_photo_waits_for_the_marker_to_return(photo_ports, marker):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, _ = box(env, report_edits=True)
        report = pane.report

        def lose_marker(draft, photos):
            report(draft, photos)
            if photos:
                stale = time.time() - 60
                os.utime(folder / marker, (stale, stale))

        pane.report = lose_marker
        sending = asyncio.create_task(send(env, query=query(words="hi"), seconds=10))
        await until(lambda: len(pane.seen) == 1)
        done, _ = await asyncio.wait({sending}, timeout=2 * sidebar.SEND_POLL_SECONDS)
        assert not done and len(pane.seen) == 1
        os.utime(folder / marker, None)
        assert await sending == json_answer(200, {"ok": True, "sent": "now"})
        assert pane.seen[1:] == [("hi", "hi"), (sidebar.QUEUED_ENTER, "hi")]


@pytest.mark.asyncio
@pytest.mark.parametrize("second", [False, True])
async def test_held_photos_send_once_at_idle(photo_ports, second):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, live = box(env, "working")
        waiting = json_answer(200, {"ok": True, "sent": "turn end"})
        assert await send(env, query=query(words="one")) == waiting
        pending = env.bridge.photo_sends[CLAUDE]
        assert pending.pairing == "pairing-0"
        first, = kept()
        strokes = [(phone_photo.stroke(first), None)]
        if second:
            assert await send(env, query=query(words="two")) == waiting
            await until(lambda: env.ports._forwarding["pairing-0"] == 1)
            other, = set(kept()) - {first}
            strokes.append((phone_photo.stroke(other), None))
        assert not pane.seen
        row["state"] = "blocked"
        env.bridge.step_photo_sends([row])
        assert row["photo_send"] == {"state": "waiting"}
        assert env.bridge.draft_refusal(row, pane, CLAUDE, pending, "answer") is None
        row["state"] = "idle"
        live.claude_state = json.dumps({"state": "working", "pid": env.pid, "ts": time.time()})
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        assert not pane.seen
        live.claude_state = json.dumps({"state": "idle", "pid": env.pid})
        env.bridge.step_photo_sends([row])
        env.bridge.step_photo_sends([row])
        await until(lambda: len(pane.seen) == len(strokes))
        (folder / "draft.json").write_text('{"draft":true}')
        await until(lambda: not env.bridge.photo_send_tasks)
        words = "one two" if second else "one"
        assert pane.seen == strokes + [(words, words), (sidebar.QUEUED_ENTER, words)]
        env.bridge.step_photo_sends([row])
        assert "photo_send" not in row
        await until(lambda: not env.ports._forwarding)


@pytest.mark.asyncio
@pytest.mark.parametrize("shot", [False, True])
async def test_a_held_send_never_submits_a_photo_put_in_the_prompt(photo_ports, shot):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, _ = box(env, "working")
        assert await send(env, query=query(words="one")) == json_answer(200, {"ok": True, "sent": "turn end"})
        held, = kept()
        fields = {"session": CLAUDE}
        if shot:
            fields["kind"] = "shot"
        reply = await send(env, query=urlencode(fields))
        if shot:
            path, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
            assert reply == json_answer(200, {"ok": True, "photo": path.name})
            stroke = phone_photo.stroke(path.name, phone_photo.SHOT_PARTS)
        else:
            assert reply == json_answer(200, {"ok": True})
            name, = set(kept()) - {held}
            stroke = phone_photo.stroke(name)
        assert pane.seen == [(stroke, None)]
        (folder / "draft.json").write_text('{"draft":true}')
        row["state"] = "idle"
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        assert pane.seen == [(stroke, None), (phone_photo.stroke(held), None)]
        assert env.bridge.photo_sends[CLAUDE].reason == "the prompt already held photos that were not sent"


@pytest.mark.asyncio
async def test_a_held_send_follows_a_shot_that_left_the_prompt(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, _ = box(env, "working")
        assert await send(env, query=query(words="one")) == json_answer(200, {"ok": True, "sent": "turn end"})
        held, = kept()
        reply = await send(env, query=urlencode({"session": CLAUDE, "kind": "shot"}))
        shot, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
        assert reply == json_answer(200, {"ok": True, "photo": shot.name})
        placed = (phone_photo.stroke(shot.name, phone_photo.SHOT_PARTS), None)
        assert pane.seen == [placed]

        # The idle rebuild sees the empty report from before the shot until the mod files the clear.
        row["state"] = "idle"
        env.bridge.step_photo_sends([row])
        await asyncio.sleep(2 * sidebar.SEND_POLL_SECONDS)
        assert pane.seen == [placed]
        (folder / "photo-box.json").write_text('{"photos":false}')
        (folder / "draft.json").write_text('{"draft":false}')
        await until(lambda: len(pane.seen) == 2)
        (folder / "photo-box.json").write_text('{"photos":true}')
        (folder / "draft.json").write_text('{"draft":true}')
        await until(lambda: not env.bridge.photo_send_tasks)
        assert pane.seen == [placed, (phone_photo.stroke(held), None), ("one", "one"), (sidebar.QUEUED_ENTER, "one")]
        assert CLAUDE not in env.bridge.photo_sends


@pytest.mark.asyncio
@pytest.mark.parametrize("second", [False, True])
async def test_a_turn_after_the_first_held_photo_resumes_without_retyping_it(photo_ports, second):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, live = box(env, "working")
        waiting = json_answer(200, {"ok": True, "sent": "turn end"})
        assert await send(env, query=query(words="one")) == waiting
        first, = kept()
        strokes = [(phone_photo.stroke(first), None)]
        if second:
            assert await send(env, query=query(words="two")) == waiting
            other, = set(kept()) - {first}
            strokes.append((phone_photo.stroke(other), None))

        async def state_after_first(name):
            if pane.seen:
                return json.dumps({"state": "working", "pid": env.pid, "ts": time.time()})
            return await live.async_get_variable(name)

        pane.async_get_variable = state_after_first
        row["state"] = "idle"
        env.bridge.step_photo_sends([row])
        await until(lambda: len(pane.seen) == 1)
        (folder / "draft.json").write_text('{"draft":true}')
        await until(lambda: not env.bridge.photo_send_tasks)
        pending = env.bridge.photo_sends[CLAUDE]
        assert isinstance(pending, sidebar.PendingPhotoSend) and pending.in_prompt
        assert pending.photos == ([(other, phone_photo.FOLDER_PARTS)] if second else [])
        assert pane.seen == strokes[:1]
        pane.async_get_variable = live.async_get_variable
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        words = "one two" if second else "one"
        assert pane.seen == strokes + [(words, words), (sidebar.QUEUED_ENTER, words)]
        assert CLAUDE not in env.bridge.photo_sends
        await until(lambda: not env.ports._forwarding)


@pytest.mark.asyncio
@pytest.mark.parametrize("before, reason", [
    ("shot", "the prompt already held photos that were not sent"),
    ("draft", "the prompt holds text typed at the Mac"),
])
@pytest.mark.parametrize("after_first", [False, True], ids=["before-first", "after-first"])
async def test_an_interrupted_hold_ends_when_the_box_refuses_submission(photo_ports, before, reason, after_first):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, live = box(env, "working", photos=before == "shot")
        strokes = []
        if before == "shot":
            reply = await send(env, query=urlencode({"session": CLAUDE, "kind": "shot"}))
            shot, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
            assert reply == json_answer(200, {"ok": True, "photo": shot.name})
            strokes.append((phone_photo.stroke(shot.name, phone_photo.SHOT_PARTS), None))
        (folder / "draft.json").write_text('{"draft":true}')
        waiting = json_answer(200, {"ok": True, "sent": "turn end"})
        assert await send(env, query=query(words="one")) == waiting
        first, = kept()
        assert await send(env, query=query(words="two")) == waiting
        second, = set(kept()) - {first}
        assert pane.seen == strokes
        if after_first:
            strokes.append((phone_photo.stroke(first), None))

        async def state_at_interruption(name):
            if pane.seen == strokes:
                return json.dumps({"state": "working", "pid": env.pid, "ts": time.time()})
            return await live.async_get_variable(name)

        pane.async_get_variable = state_at_interruption
        row["state"] = "idle"
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        assert pane.seen == strokes
        result = env.bridge.photo_sends[CLAUDE]
        pane.async_get_variable = live.async_get_variable
        if after_first:
            assert isinstance(result, sidebar.PhotoSendNotSent) and result.reason == reason
            (folder / "photo-box.json").write_text('{"photos":true}')
            env.bridge.step_photo_sends([row])
            await until(lambda: not env.bridge.photo_send_tasks)
            assert pane.seen == strokes
            assert env.bridge.photo_sends[CLAUDE].reason == reason
            assert row["photo_send"] == {"state": "not sent", "reason": reason}
        else:
            assert isinstance(result, sidebar.PendingPhotoSend) and not result.in_prompt
            assert result.photos == [(first, phone_photo.FOLDER_PARTS), (second, phone_photo.FOLDER_PARTS)]
            (folder / "photo-box.json").write_text('{"photos":false}')
            (folder / "draft.json").write_text('{"draft":false}')
            env.bridge.step_photo_sends([row])
            await until(lambda: len(pane.seen) == len(strokes) + 2)
            (folder / "photo-box.json").write_text('{"photos":true}')
            (folder / "draft.json").write_text('{"draft":true}')
            await until(lambda: not env.bridge.photo_send_tasks)
            assert pane.seen == strokes + [(phone_photo.stroke(first), None), (phone_photo.stroke(second), None),
                                           ("one two", "one two"), (sidebar.QUEUED_ENTER, "one two")]
            assert CLAUDE not in env.bridge.photo_sends
        assert set(kept()) == {first, second}
        await until(lambda: not env.ports._forwarding)


@pytest.mark.asyncio
async def test_a_busy_first_stroke_with_an_empty_prompt_keeps_the_hold(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, live = box(env, "working")
        assert await send(env, query=query(words="one")) == json_answer(200, {"ok": True, "sent": "turn end"})
        name, = kept()
        row["state"] = "idle"
        idle = live.claude_state
        live.claude_state = json.dumps({"state": "working", "pid": env.pid, "ts": time.time()})
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        pending = env.bridge.photo_sends[CLAUDE]
        assert isinstance(pending, sidebar.PendingPhotoSend) and not pending.in_prompt
        assert pending.photos == [(name, phone_photo.FOLDER_PARTS)]
        assert not pane.seen

        live.claude_state = idle
        env.bridge.step_photo_sends([row])
        await until(lambda: len(pane.seen) == 1)
        (folder / "draft.json").write_text('{"draft":true}')
        await until(lambda: not env.bridge.photo_send_tasks)
        assert pane.seen == [(phone_photo.stroke(name), None), ("one", "one"), (sidebar.QUEUED_ENTER, "one")]
        assert CLAUDE not in env.bridge.photo_sends
        await until(lambda: not env.ports._forwarding)


@pytest.mark.asyncio
async def test_a_shot_added_to_mac_text_needs_no_new_draft_report(photo_ports, monkeypatch):
    monkeypatch.setattr(sidebar, "PHOTO_BOX_SECONDS", 60)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, _ = box(env, "working", photos=False)
        assert await send(env, query=query(words="one")) == json_answer(200, {"ok": True, "sent": "turn end"})
        held, = kept()
        (folder / "draft.json").write_text('{"draft":true}')
        reply = await send(env, query=urlencode({"session": CLAUDE, "kind": "shot"}))
        shot, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
        assert reply == json_answer(200, {"ok": True, "photo": shot.name})
        row["state"] = "idle"
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        assert env.bridge.photo_sends[CLAUDE].reason == "the prompt holds text typed at the Mac"
        assert pane.seen == [(phone_photo.stroke(shot.name, phone_photo.SHOT_PARTS), None),
                             (phone_photo.stroke(held), None)]


@pytest.mark.asyncio
async def test_a_quiet_working_claim_holds_at_arrival_and_at_submit(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, live = box(env, "unknown")
        idle = live.claude_state
        quiet = json.dumps({"state": "working", "pid": env.pid, "ts": time.time() - 400})
        assert sidebar.parse_state(quiet) == "unknown"
        live.claude_state = quiet
        waiting = json_answer(200, {"ok": True, "sent": "turn end"})
        assert await send(env, query=query(words="one")) == waiting
        assert not pane.seen
        row["state"] = "idle"
        live.claude_state = idle
        env.bridge.step_photo_sends([row])
        await until(lambda: len(pane.seen) == 1)
        (folder / "draft.json").write_text('{"draft":true}')
        await until(lambda: not env.bridge.photo_send_tasks)
        assert pane.seen[1:] == [("one", "one"), (sidebar.QUEUED_ENTER, "one")]

        (folder / "draft.json").write_text('{"draft":false}')
        sending = asyncio.create_task(send(env, query=query(words="two"), seconds=10))
        await until(lambda: len(pane.seen) == 4)
        live.claude_state = quiet
        (folder / "draft.json").write_text('{"draft":true}')
        assert await sending == waiting
        assert len(pane.seen) == 4
        live.claude_state = idle
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        assert pane.seen[4:] == [("two", "two"), (sidebar.QUEUED_ENTER, "two")]
        assert CLAUDE not in env.bridge.photo_sends


@pytest.mark.asyncio
@pytest.mark.parametrize("marker", ["checks-sends", "ready"])
async def test_a_held_photo_survives_a_late_report(photo_ports, marker):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, _ = box(env, "working")
        assert await send(env, query=query(words="one")) == json_answer(200, {"ok": True, "sent": "turn end"})
        env.bridge.step_photo_sends([row])
        stale = time.time() - 60
        os.utime(folder / marker, (stale, stale))
        env.bridge.step_photo_sends([row])
        assert isinstance(env.bridge.photo_sends[CLAUDE], sidebar.PendingPhotoSend)
        assert row["photo_send"] == {"state": "waiting"}
        assert not pane.seen
        row["state"] = "idle"
        env.bridge.step_photo_sends([row])
        await asyncio.sleep(2 * sidebar.SEND_POLL_SECONDS)
        assert not pane.seen
        os.utime(folder / marker, None)
        await until(lambda: len(pane.seen) == 1)
        (folder / "draft.json").write_text('{"draft":true}')
        await until(lambda: not env.bridge.photo_send_tasks)
        assert pane.seen[1:] == [("one", "one"), (sidebar.QUEUED_ENTER, "one")]
        assert CLAUDE not in env.bridge.photo_sends


@pytest.mark.asyncio
async def test_an_empty_box_before_the_first_photo_report_waits_until_idle(photo_ports, monkeypatch):
    monkeypatch.setattr(sidebar, "PHOTO_BOX_SECONDS", 0.05)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, pane, _ = box(env, "working")
        (folder / "draft.json").write_text('{"draft":false}')
        assert await send(env, query=query()) == json_answer(200, {"ok": True, "sent": "turn end"})
        assert not pane.seen
        env.bridge.step_photo_sends([row])
        assert row["photo_send"] == {"state": "waiting"}
        row["state"] = "idle"
        env.bridge.step_photo_sends([row])
        await until(lambda: not env.bridge.photo_send_tasks)
        assert env.bridge.photo_sends[CLAUDE].reason == sidebar.PHOTO_BOX_TIMEOUT
        assert len(pane.seen) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("change, reason", [
    ("draft", "the prompt holds text typed at the Mac"),
    ("gone", "the session has gone"),
    ("exited", "the agent has exited"),
    ("forget", "phone access changed"),
])
async def test_a_held_send_can_be_stopped(photo_ports, change, reason):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        row, folder, _, _ = box(env, "working")
        assert await send(env, query=query(words="one")) == json_answer(200, {"ok": True, "sent": "turn end"})
        env.bridge.step_photo_sends([row])
        if change == "draft":
            (folder / "photo-box.json").write_text('{"photos":false}')
            (folder / "draft.json").write_text('{"draft":true}')
            env.bridge.step_photo_sends([row])
            assert row["photo_send"] == {"state": "waiting"} and not env.typed
            row["state"] = "idle"
        elif change == "forget":
            assert env.access.forget("pairing-0")
        elif change == "exited":
            row["state"] = "exited"
        env.bridge.step_photo_sends([] if change == "gone" else [row])
        await until(lambda: not env.bridge.photo_send_tasks)
        failure = env.bridge.photo_sends[CLAUDE]
        assert failure.reason == reason
        env.bridge.step_photo_sends([row])
        assert row["photo_send"] == {"state": "not sent", "reason": reason}
        failure.at -= 600
        env.bridge.step_photo_sends([row])
        assert "photo_send" not in row
        name, = kept()
        assert env.typed == ([(CLAUDE, phone_photo.stroke(name))] if change == "draft" else [])


@pytest.mark.asyncio
async def test_photo_submit_cannot_fall_back_to_a_plain_enter(photo_ports):
    async with photo_ports() as env:
        _, folder, pane, _ = box(env)
        (folder / "draft.json").unlink()
        refused = await env.bridge.type_prompt(pane, CLAUDE, ["text", "\r"], sidebar.PhotoSubmit(sidebar.FROM_MAC))
        assert refused.reason == "the Mac could not check the prompt"
        assert not env.typed


@pytest.mark.asyncio
async def test_missing_photo_report_times_out_without_typing_words(photo_ports, monkeypatch):
    monkeypatch.setattr(sidebar, "PHOTO_BOX_SECONDS", 0.05)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        _, folder, pane, _ = box(env, report_edits=True)

        def lose_report(draft, photos):
            (folder / "draft.json").unlink()

        pane.report = lose_report
        assert await send(env, query=query(words="hold")) == json_answer(
            200, {"ok": True, "sent": "no", "reason": "the Mac did not find the photo in the prompt within 5 s"})
        assert len(env.typed) == len(kept()) == 1


@pytest.mark.asyncio
async def test_another_photo_waits_while_the_box_report_catches_up(photo_ports):
    async with photo_ports(paired=2) as env:
        for identity in env.phones:
            await shown(env, identity)
        _, folder, pane, _ = box(env)
        (folder / "draft.json").write_text('{"draft":false}')
        first = asyncio.create_task(send(env, query=query(words="first"), seconds=10))
        await until(lambda: len(pane.seen) == 1)
        second = asyncio.create_task(send(env, identity=env.phones[1], seconds=10))
        await until(lambda: len(kept()) == 2)
        (folder / "draft.json").write_text('{"draft":true}')
        assert await first == json_answer(200, {"ok": True, "sent": "now"})
        assert await second == json_answer(200, {"ok": True})
        assert pane.seen[1:3] == [("first", "first"), (sidebar.QUEUED_ENTER, "first")]
        assert len(pane.seen) == 4
