# ABOUTME: A phone's Enter alone reaches a Claude prompt only while the pane, read again, takes it; else a 409 says why.
# ABOUTME: The pane may disagree with the last idle frame. Replies, tiles, the page and other agents skip the read.
import asyncio
import json
import os
import socket
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import phone_photo
import sidebar
from stand_in_agent import agent_on_a_terminal
from test_phone_listener import JSON, exchange, json_answer
from test_phone_photo import CLAUDE, ClosedPane, Pane, agent, photo_ports

pytestmark = pytest.mark.asyncio
ASKING = "w0t0p6:asking"


def log_lines():
    log = Path(sidebar.STATUS_DIR, "daemon.log")
    return [line.split(" ", 2)[2] for line in log.read_text().splitlines()] if log.exists() else []


async def phone_prompt(env, session, text="\n", refusal=None):
    """Keep the dispatched task so the assertions run after typing or refusal, even when the reply comes first. The reply
    is 200, or with `refusal` the 409 that says why the session takes no prompt now and that nothing was typed."""
    actions = []

    def dispatch(session_id, verb, value, asker):
        task = asker.dispatch(env.bridge.act(session_id, verb, value, asker))
        actions.append(task)
        return task

    env.app.action_fn = dispatch
    body = json.dumps({"session_id": session, "verb": "prompt", "text": text}).encode()
    answer = (200, {"ok": True}) if refusal is None else (
        409, {"error": refusal, "code": "takes_no_prompt", "typed": 0})
    assert await exchange(env, body=body, headers=JSON) == json_answer(*answer, compact=False)
    action, = actions
    await asyncio.wait_for(action, 5)


@pytest.mark.parametrize("text", ["\n", "\r"], ids=["newline", "return"])
async def test_a_dialog_opened_since_the_idle_frame_gets_no_enter(photo_ports, capsys, text):
    async with photo_ports() as env:
        await phone_prompt(env, ASKING, text, refusal="it is waiting on you")
        assert env.typed == []
        assert log_lines() == ["prompt refused w0t0p6:a it is waiting on you"]
        assert capsys.readouterr() == ("sidebar: prompt refused w0t0p6:a it is waiting on you\n", "")


async def test_a_program_now_in_front_gets_no_enter(photo_ports, capsys):
    with agent_on_a_terminal(True) as (pid, tty):
        async with photo_ports() as env:
            env.bridge.latest = sidebar.snapshot([agent(0, "claude", tty=tty)], here="this-mac")
            env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", pid)
            await phone_prompt(env, CLAUDE, refusal="sleep is in front")
            assert env.typed == []
            assert log_lines() == ["prompt refused w0t0p0:c sleep is in front"]
            assert capsys.readouterr() == ("sidebar: prompt refused w0t0p0:c sleep is in front\n", "")


async def test_normal_mode_since_the_idle_frame_gets_no_enter(photo_ports, capsys):
    async with photo_ports() as env:
        await phone_prompt(env, "w0t0p7:vim-now", refusal="its prompt is in vim NORMAL mode; press i there first")
        assert env.typed == []
        assert log_lines() == ["prompt refused w0t0p7:v its prompt is in vim NORMAL mode; press i there first"]
        assert capsys.readouterr() == (
            "sidebar: prompt refused w0t0p7:v its prompt is in vim NORMAL mode; press i there first\n", "")


async def test_vim_without_a_reported_mode_gets_no_enter(photo_ports, capsys):
    async with photo_ports() as env:
        env.claude_settings.write_text('{"editorMode": "vim"}')
        Path(sidebar.STATUS_DIR, f"{env.pid}.json").write_text('{"model": {"display_name": "Claude"}}')
        await phone_prompt(env, CLAUDE, refusal="vim mode is on and its prompt's mode is unknown")
        assert env.typed == []
        assert log_lines() == ["prompt refused w0t0p0:c vim mode is on and its prompt's mode is unknown"]
        assert capsys.readouterr() == (
            "sidebar: prompt refused w0t0p0:c vim mode is on and its prompt's mode is unknown\n", "")


async def test_one_enter_reaches_the_prompt_after_one_read(photo_ports, capsys):
    async with photo_ports() as env:
        pane = env.bridge.app.panes[CLAUDE]
        pane.async_get_variable = AsyncMock(wraps=pane.async_get_variable)
        await phone_prompt(env, CLAUDE)
        pane.async_get_variable.assert_awaited_once_with("user.claudeState")
        assert env.typed == [(CLAUDE, "\r")]
        assert log_lines() == []
        assert capsys.readouterr() == ("sidebar: prompt on w0t0p0:claude: ok\n", "")


@pytest.mark.parametrize("status, reason", [
    ("SESSION_NOT_FOUND", "the session has gone"),
    ("MISSING_SCOPE", "the agent's state could not be read"),
])
async def test_enter_logs_a_failed_state_read(photo_ports, capsys, status, reason):
    async with photo_ports() as env:
        env.bridge.app.panes[CLAUDE] = ClosedPane(CLAUDE, env.typed, status)
        await phone_prompt(env, CLAUDE, refusal=reason)
        assert env.typed == []
        assert log_lines() == [f"prompt refused w0t0p0:c {reason}"]
        assert capsys.readouterr() == (f"sidebar: prompt refused w0t0p0:c {reason}\n", "")


async def test_enter_logs_a_changed_terminal_without_photo_advice(photo_ports, capsys):
    async with photo_ports() as env:
        row = sidebar.find_row(env.bridge.latest, CLAUDE)
        row["provider"] = "claude"

        class MovingPane(Pane):
            async def async_get_variable(self, name):
                row["tty"] = "ttys999"
                return await super().async_get_variable(name)

        env.bridge.app.panes[CLAUDE] = MovingPane(CLAUDE, env.typed, "idle", env.pid)
        await phone_prompt(env, CLAUDE, refusal="its terminal changed")
        assert env.typed == []
        assert log_lines() == ["prompt refused w0t0p0:c its terminal changed"]
        assert capsys.readouterr() == ("sidebar: prompt refused w0t0p0:c its terminal changed\n", "")


@pytest.mark.parametrize("session, text, expected", [
    (ASKING, "hello\n", [(ASKING, "hello"), (ASKING, "\r")]),
    (ASKING, "/compact\n", [(ASKING, "/compact"), (ASKING, "\r")]),
    ("w0t0p1:codex", "\n", [("w0t0p1:codex", "\r")]),
    ("w0t0p8:omp", "\n", [("w0t0p8:omp", "\r")]),
], ids=["reply", "tile", "codex", "omp"])
async def test_other_phone_prompts_type_without_a_pane_read(photo_ports, capsys, session, text, expected):
    async with photo_ports() as env:
        pane = env.bridge.app.panes[session]
        pane.async_get_variable = AsyncMock(wraps=pane.async_get_variable)
        await phone_prompt(env, session, text)
        pane.async_get_variable.assert_not_awaited()
        assert env.typed == expected
        assert log_lines() == []
        assert capsys.readouterr() == (f"sidebar: prompt on {session}: ok\n", "")


async def test_the_pages_enter_types_without_a_pane_read(photo_ports, capsys):
    async with photo_ports() as env:
        pane = env.bridge.app.panes[ASKING]
        pane.async_get_variable = AsyncMock(wraps=pane.async_get_variable)
        await env.bridge.act(ASKING, "prompt", "\n", sidebar.FROM_MAC)
        pane.async_get_variable.assert_not_awaited()
        assert env.typed == [(ASKING, "\r")]
        assert log_lines() == []
        assert capsys.readouterr() == ("sidebar: prompt on w0t0p6:asking: ok\n", "")


@pytest.mark.parametrize("size, expected", [
    (262_144, '@"{path}" '),
    (262_145, "\x1b[200~{path}\x1b[201~"),
])
async def test_type_photo_checks_and_types_the_shot_path(tmp_path, photo_home_of_the_test, size, expected):
    from test_phone_photo import Panes, panes_frame

    name = "abcdefghijklmnopqrst.jpg"
    folder = photo_home_of_the_test / "Library/Application Support/agents-sidebar/phone-shots"
    folder.parent.mkdir(mode=0o700)
    folder.mkdir(mode=0o700)
    path = folder / name
    path.write_bytes(bytes(size))
    path.chmod(0o600)
    with agent_on_a_terminal(False) as (pid, tty):
        typed = []
        app = sidebar.Sidebar("token", tmp_path / "page.html", lambda: {}, None)
        bridge = sidebar.Bridge(None, sidebar.Server(app))
        bridge.app = Panes(typed, pid, pid)
        bridge.latest = panes_frame(tty=tty, vim_tty=tty)
        app.photo_fn = bridge.type_photo
        body = json.dumps({"session_id": CLAUDE, "photo": name, "kind": "shot"}).encode()
        assert await app.type_photo(body, sidebar.FROM_MAC) == (200, "application/json", b'{"typed": true}')
        assert typed == [(CLAUDE, expected.format(path=path))]


@pytest.mark.parametrize("kind", ["photo", "SHOT", "", None, True, 1, [], {}])
async def test_type_photo_refuses_every_other_kind(tmp_path, kind):
    app = sidebar.Sidebar("token", tmp_path / "page.html", lambda: {}, None)
    body = json.dumps({"session_id": CLAUDE, "photo": "abcdefghijklmnopqrst.jpg", "kind": kind}).encode()
    assert await app.type_photo(body, sidebar.FROM_MAC) == (400, "application/json", b'{"error": "malformed body"}')


def entry(name, **changes):
    return {"photo": name, "state": "working", "turn": "running", "at": 12, "reason": None, **changes}


def visible(name, **changes):
    return {"photo": name, "state": "working", "at": 12, "reason": None, **changes}


def filed(bridge, entries, conversation="first"):
    sidebar.links.write_file(bridge.links.root, conversation, "shots.json", {"shots": entries})
    return bridge.links.root / conversation / "shots.json"


def shot_bridge(tmp_path, monkeypatch, app, server, rows):
    """The rebuild fixture with the terminal readings supplied by the test and the typing daemon's Server."""
    from test_phone_switch import rebuilt_bridge

    bridge, _ = rebuilt_bridge(SimpleNamespace(root=tmp_path, app=app), monkeypatch)
    bridge.server = server
    bridge.links = sidebar.links.Book(tmp_path / "links")
    sidebar.save_settings({"links": False, "follow_terminal": False}, app.settings_path)

    async def read_sessions():
        bridge.rows = rows
        return rows

    bridge.read_sessions = read_sessions
    return bridge


async def rebuilt(bridge, pane=CLAUDE):
    await bridge.rebuild()
    wire = sidebar.sse_frame(bridge.frame()).decode().removeprefix("data: ")
    assert "NaN" not in wire and "Infinity" not in wire
    frame = json.loads(wire)
    json.dumps(frame, ensure_ascii=False, allow_nan=False).encode()
    row = sidebar.find_row(frame, pane)
    assert row["link_refusal"] == sidebar.LINKS_OFF
    return row


def request_photo(name, shot=True):
    fields = {"session_id": CLAUDE, "photo": name}
    if shot:
        fields["kind"] = "shot"
    return json.dumps(fields).encode()


def new_photo(shot=True):
    parts = phone_photo.SHOT_PARTS if shot else phone_photo.FOLDER_PARTS
    with phone_photo.PhotoFolder(parts=parts) as folder:
        return phone_photo.write_photo(folder, b"photo")


@pytest.fixture
def camera(tmp_path, monkeypatch):
    from test_phone_photo import Panes, panes_frame

    app = sidebar.Sidebar("token", tmp_path / "page.html", lambda: {}, None, settings_path=tmp_path / "settings")
    server = sidebar.Server(app)
    rows = [agent(0, "claude", conversation="first")]
    bridge = shot_bridge(tmp_path, monkeypatch, app, server, rows)
    with agent_on_a_terminal(False) as (pid, tty):
        typing = sidebar.Bridge(None, server)
        typing.latest = panes_frame(tty=tty, vim_tty=tty)
        typing.app = Panes([], pid, pid)
        typing.rows = rows
        app.photo_fn = typing.type_photo
        yield SimpleNamespace(app=app, bridge=bridge, rows=rows, pane=typing.app.panes[CLAUDE])


async def typed(camera, shot=True):
    name = new_photo(shot)
    assert await camera.app.type_photo(request_photo(name, shot), sidebar.FROM_MAC) == (
        200, "application/json", b'{"typed": true}')
    return name


def shot_tools(camera, **fields):
    root = camera.bridge.links.root
    sidebar.links.write_file(root, "first", "shot-tools.json", {"session": "first", **fields})
    return root / "first" / "shot-tools.json"


async def test_shot_replies_follow_ready_and_tools_before_the_first_upload(camera):
    marker = shot_tools(camera, tools=["mcp__agents-sidebar__mark_photo"])
    ready = marker.with_name("ready")
    ready.write_text("first")
    camera.rows.append(agent(6, "asking", conversation="second"))
    camera.rows.append(agent(1, "codex", provider="openai", conversation="first"))
    assert (await rebuilt(camera.bridge))["shot_replies"] is True
    assert sidebar.find_row(camera.bridge.frame(), ASKING)["shot_replies"] is False
    assert "shot_replies" not in sidebar.find_row(camera.bridge.frame(), "w0t0p1:codex")
    os.utime(ready, (1, 1))
    assert (await rebuilt(camera.bridge))["shot_replies"] is True
    assert (await rebuilt(camera.bridge))["shot_replies"] is False
    ready.touch()
    assert (await rebuilt(camera.bridge))["shot_replies"] is True
    marker.write_text("{")
    assert (await rebuilt(camera.bridge))["shot_replies"] is True
    shot_tools(camera, tools=["mcp__agents-sidebar__mark_photo"])
    assert (await rebuilt(camera.bridge))["shot_replies"] is True
    marker.unlink()
    assert (await rebuilt(camera.bridge))["shot_replies"] is True
    assert (await rebuilt(camera.bridge))["shot_replies"] is False


async def test_shot_replies_require_a_marker_even_when_no_tool_is_registered(camera, monkeypatch):
    marker = shot_tools(camera, tools=["mark_photo"])
    marker.with_name("ready").write_text("first")
    assert (await rebuilt(camera.bridge))["shot_replies"] is False
    shot_tools(camera, refused="not registered")
    assert (await rebuilt(camera.bridge))["shot_replies"] is False
    shot_tools(camera, tools=[])
    assert (await rebuilt(camera.bridge))["shot_replies"] is False
    monkeypatch.setattr(sidebar, "SHOT_TOOLS", ())
    assert (await rebuilt(camera.bridge))["shot_replies"] is True
    first = camera.rows.pop()
    await camera.bridge.rebuild()
    camera.rows.append(first)
    marker.unlink()
    assert (await rebuilt(camera.bridge))["shot_replies"] is False
    shot_tools(camera, tools=[], refused="not registered")
    assert (await rebuilt(camera.bridge))["shot_replies"] is False


@pytest.mark.parametrize("name", ["ready", "shot-tools.json"])
async def test_shot_replies_ignore_a_pipe_without_waiting_for_a_writer(camera, name):
    marker = shot_tools(camera, tools=["mcp__agents-sidebar__mark_photo"])
    marker.with_name("ready").write_text("first")
    pipe = marker.with_name(name)
    pipe.unlink()
    os.mkfifo(pipe)
    assert (await asyncio.wait_for(rebuilt(camera.bridge), 3))["shot_replies"] is False


async def test_shot_record_is_per_pane_and_server_with_links_off(camera):
    name = await typed(camera)
    photo = await typed(camera, shot=False)
    camera.rows.append(agent(6, "asking", conversation="second"))
    claims = [entry(name), entry(photo), entry("z" * 20 + ".jpg")]
    filed(camera.bridge, claims)
    filed(camera.bridge, claims, "second")
    assert (await rebuilt(camera.bridge))["shots"] == [visible(name)]
    assert "shots" not in await rebuilt(camera.bridge, ASKING)
    camera.bridge.server = sidebar.Server(camera.app)
    assert "shots" not in await rebuilt(camera.bridge)


async def test_shot_record_keeps_last_16_until_pane_leaves_agents(camera):
    names = [await typed(camera) for _ in range(17)]
    filed(camera.bridge, [entry(name) for name in names])
    assert (await rebuilt(camera.bridge))["shots"] == [visible(name) for name in names[1:]]
    camera.rows[0]["conversation"] = "next"
    assert "shots" not in await rebuilt(camera.bridge)
    filed(camera.bridge, [entry(name) for name in reversed(names)], "next")
    assert (await rebuilt(camera.bridge))["shots"] == [visible(name) for name in names[:0:-1]]
    previous = camera.rows.pop()
    camera.rows.append(dict(previous, auto_name="zsh", job_name="zsh", agent_state=None, provider=None))
    await camera.bridge.rebuild()
    assert [g["name"] for g in camera.bridge.frame()["groups"]] == ["SESSIONS"]
    camera.rows[:] = [previous]
    assert "shots" not in await rebuilt(camera.bridge)


async def test_shot_record_filters_each_entry_before_encoding_the_frame(camera):
    working, queued, stopped, answered = [await typed(camera) for _ in range(4)]
    bad = [None, [], {}, entry("bad"), entry(working, state=[]), entry(working, state="ready"),
           entry(working, reason={}), entry(working, turn=1), visible(working),
           entry(queued, state="queued", turn=1), visible(queued, state="queued")]
    bad.extend(entry(working, at=value) for value in
               [float("nan"), float("inf"), float("inf"), True, -1, 4102444801, 10**400, "1", None])
    path = filed(camera.bridge, bad + [entry(working, at=0), entry(queued, state="queued", at=4102444800),
                                       entry(stopped, state="stopped", reason="a\n\ud800\x7f\x85" + "b" * 130),
                                       entry(answered, state="answered", at=2.5)])
    path.write_text(path.read_text().replace("Infinity", "1e400", 1))
    assert (await rebuilt(camera.bridge))["shots"] == [
        visible(working, at=0), visible(queued, state="queued", at=4102444800),
        visible(stopped, state="stopped", reason="a" + "b" * 119), visible(answered, state="answered", at=2.5)]


async def test_shot_record_survives_unreadable_files_and_ignores_other_providers(camera):
    name = await typed(camera)
    path = filed(camera.bridge, [entry(name)])
    good = path.with_suffix(".saved")
    path.rename(good)
    path.symlink_to(good)
    assert "shots" not in await rebuilt(camera.bridge)
    path.unlink()
    os.mkfifo(path)
    assert "shots" not in await rebuilt(camera.bridge)
    path.unlink()
    for data in (good.read_text() + " " * sidebar.links.MARKER_MAX, "[" * 68000, '{"shots": 1}', '[]'):
        path.write_text(data)
        assert "shots" not in await rebuilt(camera.bridge)
    good.replace(path)
    camera.rows[0]["provider"] = "openai"
    assert "shots" not in await rebuilt(camera.bridge)
    camera.rows[0]["provider"] = "claude"
    assert (await rebuilt(camera.bridge))["shots"] == [visible(name)]


@pytest.mark.parametrize("stage", ["read", "write"])
async def test_shot_record_when_the_lease_ends(camera, stage):
    entered = asyncio.Event()

    async def hold(*args):
        entered.set()
        await asyncio.Event().wait()

    if stage == "read":
        camera.pane.async_get_variable = hold
    else:
        camera.pane.async_send_text = hold
    name = new_photo()
    daemon, gateway = socket.socketpair()
    with daemon, gateway:
        asker = sidebar.FromGateway(daemon, sidebar.HeldTasks(), sidebar.PhoneOnFlag(True),
                                    sidebar.LeaseReader(1024, asyncio.get_running_loop()))
        task = asker.held.hold(asyncio.create_task(camera.app.type_photo(request_photo(name), asker)))
        await asyncio.wait_for(entered.wait(), 3)
        gateway.close()
        sidebar.Server._lease_over(b"", asker)
        await asker.held.drained()
        assert task.cancelled()
    filed(camera.bridge, [entry(name)])
    row = await rebuilt(camera.bridge)
    if stage == "write":
        assert row["shots"] == [visible(name)]
    else:
        assert "shots" not in row


async def test_shot_record_refusals_and_unanswered_write(camera, monkeypatch, capsys):
    import iterm2
    from iterm_fakes import SESSION_NOT_FOUND

    refused = []

    async def refusal(status, reason):
        name = new_photo()
        refused.append(entry(name))
        assert await camera.app.type_photo(request_photo(name), sidebar.FROM_MAC) == (
            status, "application/json", json.dumps({"error": reason}).encode())

    state = camera.pane.claude_state
    camera.pane.claude_state = json.dumps({**json.loads(state), "state": "blocked"})
    await refusal(409, "it is waiting on you")
    camera.pane.claude_state = state
    connection = SimpleNamespace(connection_id="conn", async_send_command=AsyncMock(return_value="%1 1"))
    monkeypatch.setattr(iterm2, "async_get_tmux_connections", AsyncMock(return_value=[connection]))
    camera.rows[0]["tmux_seat"] = sidebar.IntegrationPane("conn", 1)
    sync = "tmux would copy the keys to every pane of its window: synchronize-panes is on"
    await refusal(409, sync)
    del camera.rows[0]["tmux_seat"]
    camera.pane.connection.statuses = [SESSION_NOT_FOUND, "REQUEST_MALFORMED"]
    await refusal(404, "the session has gone")
    await refusal(409, "iTerm2 refused the stroke: REQUEST_MALFORMED")
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.1)
    camera.pane.connection.held = asyncio.Event()
    name = new_photo()
    assert await camera.app.type_photo(request_photo(name), sidebar.FROM_MAC) == (
        504, "application/json", b'{"error": "iTerm2 did not answer the stroke within 0.1 s; look at the pane"}')
    assert capsys.readouterr() == (f"sidebar: typing refused w0t0p0:c {sync}\n"
                                   "sidebar: photo refused w0t0p0:c REQUEST_MALFORMED\n"
                                   "sidebar: typing stopped w0t0p0:c after 0 of 1 keys: iTerm2 did not answer"
                                   " within 0.1 s\n", "")
    filed(camera.bridge, refused + [entry(name)])
    assert (await rebuilt(camera.bridge))["shots"] == [visible(name)]


async def test_shot_upload_reaches_the_rebuilt_row(photo_ports, tmp_path, monkeypatch):
    from test_phone_photo import send, shown

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        reply = await send(env, query=f"session={CLAUDE}&kind=shot")
        path, = phone_photo.photo_folder(phone_photo.SHOT_PARTS).iterdir()
        assert reply == json_answer(200, {"ok": True, "photo": path.name})
        bridge = shot_bridge(tmp_path, monkeypatch, env.app, env.server, [agent(0, "claude", conversation="first")])
        filed(bridge, [entry(path.name)])
        assert (await rebuilt(bridge))["shots"] == [visible(path.name)]


async def shot_reply(camera, body):
    """Run the daemon's lease handler on connected local sockets, including its normal HTTP reply writer."""
    import phone_gateway

    daemon, gateway = socket.socketpair()
    with daemon.dup() as watch:
        loop = asyncio.get_running_loop()
        client, peer = await asyncio.open_connection(sock=gateway)
        reader, writer = await asyncio.open_connection(sock=daemon)
        asker = sidebar.FromGateway(watch, sidebar.HeldTasks(), sidebar.PhoneOnFlag(True), sidebar.LeaseReader(1024, loop))
        request = SimpleNamespace(method="POST", target="/shot-reply", body=body)
        try:
            await camera.bridge.server.serve_lease(request, reader, writer, asker)
            head = await asyncio.wait_for(client.readuntil(b"\r\n\r\n"), 2)
            reply = await asyncio.wait_for(phone_gateway.reply_body(client, head), 2)
            assert reply.content_type == "application/json"
            return reply.status, reply.body
        finally:
            peer.close()
            await peer.wait_closed()
            await writer.wait_closed()


def refusal(status, words):
    return status, json.dumps({"error": words}).encode()


async def test_shot_reply_is_private_and_checks_the_body_and_current_agents(camera):
    camera.app.page_path.write_text("page")
    body = request_photo("a" * 20 + ".jpg", False)
    assert camera.app.route("POST", "/shot-reply", body, sidebar.FROM_MAC) == (
        404, "application/json", b'{"error": "not found"}')
    for bad in (b"[]", b"{", b"{}", b'{"photo":"a"}', b'{"session_id":"x"}', request_photo("a"),
                request_photo("", False), request_photo(1, False), b'{"session_id":false,"photo":"a"}',
                b'{"session_id":"","photo":"a"}'):
        assert await shot_reply(camera, bad) == refusal(400, "malformed body")
    assert await shot_reply(camera, body) == refusal(404, "no such session")


async def test_shot_reply_reads_the_current_turn_only_for_the_pane_that_typed_it(camera):
    name = await typed(camera)
    camera.app.shot_reply_fn = camera.bridge.shot_reply
    camera.rows.append(agent(6, "asking", conversation="second"))
    answered = entry(name, state="answered")
    filed(camera.bridge, [answered], "second")
    filed(camera.bridge, [answered])
    assert (await rebuilt(camera.bridge))["shots"] == [visible(name, state="answered")]
    body = request_photo(name, False)
    assert await shot_reply(camera, body.replace(CLAUDE.encode(), ASKING.encode())) == refusal(404, "no such shot")
    assert await shot_reply(camera, request_photo("../bad", False)) == refusal(404, "no such shot")
    path = camera.bridge.links.root / "first" / f"shot-{name[:-4]}.json"
    pending = refusal(404, "the shot has no answer yet")
    for content in [None, "{", json.dumps({"photo": name, "turn": "old", "text": "old", "cut": False, "marks": []})]:
        if content is not None:
            path.write_text(content)
        assert await shot_reply(camera, body) == pending
    path.write_bytes(b"x" * (sidebar.links.MARKER_MAX + 1))
    assert await shot_reply(camera, body) == refusal(422, "the answer is too long to read")
    path.write_text(json.dumps({"photo": name, "turn": "running", "text": "done", "cut": False, "marks": []}))
    for state in ("working", "queued", "stopped"):
        filed(camera.bridge, [entry(name, state=state)])
        assert await shot_reply(camera, body) == pending
    filed(camera.bridge, [dict(answered, at=True)])
    assert await shot_reply(camera, body) == refusal(404, "no such shot")


async def test_shot_reply_returns_only_clean_text_cut_and_valid_marks(camera):
    name = await typed(camera)
    camera.app.shot_reply_fn = camera.bridge.shot_reply
    filed(camera.bridge, [entry(name, state="answered")])
    await rebuilt(camera.bridge)
    box = {"kind": "box", "x": .5, "y": 0, "w": .5, "h": 1}
    ring = dict(box, kind="ring", label="rim")
    arrow = {"kind": "arrow", "from": [0, 0], "to": [1, .5]}
    label = {"kind": "label", "x": 0, "y": 1, "text": "here"}
    bad = [None, [], {}, dict(box, kind=[]), dict(box, kind="line"), dict(box, x=-.1), dict(box, h=0),
           dict(box, w=.6), dict(box, y=.1), dict(arrow, to=[0]), dict(arrow, **{"from": [0, False]}),
           dict(label, text=""), dict(label, text="x" * 41), dict(box, label=1)]
    bad.extend(dict(box, w=n) for n in (float("nan"), float("inf"), True, 10**400))
    data = {"photo": name, "turn": "running", "text": "ok\n\t\x00\ud800\x7f", "cut": False,
            "marks": bad + [box, dict(ring, label="r\ud800i\u202em"), arrow, label]}
    path = camera.bridge.links.root / "first" / f"shot-{name[:-4]}.json"
    path.write_text(json.dumps(data).replace("Infinity", "1e400"))
    body = request_photo(name, False)
    expected = {"text": "ok\n\t", "cut": False, "marks": [box, ring, arrow, label]}
    assert await shot_reply(camera, body) == (200, json.dumps(expected).encode())
    path.write_text(json.dumps(dict(data, text="x" * 16001, marks=[label] * 17)))
    expected = {"text": "x" * 16000, "cut": True, "marks": [label] * 16}
    assert await shot_reply(camera, body) == (200, json.dumps(expected).encode())
