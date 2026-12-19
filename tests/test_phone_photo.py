# ABOUTME: Sends photos through the gateway's real panel port over loopback TLS to the real daemon link: the file kept,
# ABOUTME: the one stroke a stand-in pane receives, each refusal's words, and which refusals take the file with them.
import asyncio
import errno
import json
import os
import stat
import subprocess
import tempfile
import threading
import time
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

import iterm2.rpc
import pytest

import phone_photo
import phone_ports
import sidebar
from iterm_fakes import SESSION_NOT_FOUND, TakesKeys
from test_integration import server_message
from test_phone_listener import LIVE_HEADERS, connect, daemon_gone, json_answer, running_ports, wire
from stand_in_agent import agent_on_a_terminal
from test_phone_pairing import until

PHOTOS = Path(__file__).resolve().parent.parent / "phone-app" / "Tests" / "Fixtures" / "photos"
PHOTO = (PHOTOS / "baseline.jpg").read_bytes()
CLAUDE = "w0t0p0:claude"


def agent(pane, name, state="idle", **more):
    """One agent pane as the Bridge hands it to snapshot()."""
    return {"session_id": f"w0t0p{pane}:{name}", "window_id": "w0", "tab_id": "t0", "window_index": 1,
            "tab_index": 1, "pane_index": pane, "path": f"/tmp/{name}", "auto_name": f"✳ {name}",
            "job_name": "node", "agent_state": state, "provider": "claude", **more}


def panes_frame(**ttys):
    """The panel's own snapshot of these panes, so the rows carry the fields the real one gives each kind of agent;
    with `tty` and `vim_tty`, the agents' terminals as the daemon's rebuild reads them, vim-now's on `vim_tty`."""
    on = {"tty": ttys["tty"]} if ttys else {}
    vim_on = {"tty": ttys["vim_tty"]} if ttys else {}
    return sidebar.snapshot([
        agent(0, "claude", **on),
        agent(1, "codex", provider="openai", **on),
        agent(2, "remote", host="build-box", **on),
        agent(3, "waiting", "blocked", **on),
        agent(4, "normal", vim="NORMAL", **on),
        agent(5, "closed", **on),
        agent(6, "asking", **on),
        agent(7, "vim-now", **vim_on),
        agent(8, "omp", provider="omp", **on),
        {"session_id": "w0t1p0:shell", "window_id": "w0", "tab_id": "t1", "window_index": 1, "tab_index": 2,
         "pane_index": 0, "path": "/tmp/shell", "auto_name": "zsh", "job_name": "zsh"},
    ], here="this-mac")


#: What the phone is shown: the terminals are the daemon's alone.
FRAME = panes_frame()


def test_the_frame_is_the_panels_own_shape():
    rows = {group["name"]: {row["session_id"]: row for row in group["rows"]} for group in FRAME["groups"]}
    assert sorted(rows) == ["AGENTS", "SESSIONS"]
    assert list(rows["SESSIONS"]) == ["w0t1p0:shell"]
    assert "provider" not in rows["AGENTS"][CLAUDE]
    assert rows["AGENTS"]["w0t0p1:codex"]["provider"] == "openai"
    assert rows["AGENTS"]["w0t0p8:omp"]["provider"] == "omp"
    assert rows["AGENTS"]["w0t0p2:remote"]["host"] == "build-box"
    assert rows["AGENTS"]["w0t0p3:waiting"]["state"] == "blocked"
    assert rows["AGENTS"]["w0t0p4:normal"]["vim"] == "NORMAL"


class Pane(TakesKeys):
    """One iTerm2 session that records each write, and answers its claudeState as `state` says; a stroke reaches it
    through iterm2.rpc."""

    def __init__(self, session_id, typed, state, pid):
        self.session_id, self.typed = session_id, typed
        self.claude_state = json.dumps({"state": state, "pid": pid})

    async def async_send_text(self, text, suppress_broadcast=False):
        self.typed.append((self.session_id, text))

    async def async_get_variable(self, name):
        assert name == "user.claudeState", name
        return self.claude_state


class Panes:
    """One stand-in pane for each row of FRAME but closed: its claudeState names `pid`, and vim-now's `vim_pid`."""

    def __init__(self, typed, pid, vim_pid):
        self.panes = {row["session_id"]: Pane(row["session_id"], typed, row.get("state", "idle"), pid)
                      for group in FRAME["groups"] for row in group["rows"] if row["session_id"] != "w0t0p5:closed"}
        self.panes["w0t0p6:asking"] = Pane("w0t0p6:asking", typed, "blocked", pid)
        self.panes["w0t0p7:vim-now"] = Pane("w0t0p7:vim-now", typed, "idle", vim_pid)

    def get_session_by_id(self, session_id):
        return self.panes.get(session_id)


@pytest.fixture
def photo_ports(tmp_path, capsys, monkeypatch):
    """running_ports, with the daemon's real Bridge typing into stand-in panes and the phone shown FRAME. Two
    stand-in agents hold terminals of their own, `env.pid` for every pane and `env.vim_pid` for vim-now, whose
    statusline payload says NORMAL, and the daemon's last rebuild names their terminals. Claude Code's user settings
    are `env.claude_settings`, which no test has until it writes one."""
    claude_settings = tmp_path / "claude-settings.json"
    monkeypatch.setattr(sidebar, "CLAUDE_SETTINGS", str(claude_settings))
    @asynccontextmanager
    async def started(**kwargs):
        with ExitStack() as agents:
            pid, tty = agents.enter_context(agent_on_a_terminal(False))
            vim_pid, vim_tty = agents.enter_context(agent_on_a_terminal(False))
            async with running_ports(tmp_path, capsys, **kwargs) as env:
                env.typed, env.pid, env.vim_pid, env.claude_settings = [], pid, vim_pid, claude_settings
                env.app.snapshot_fn = lambda: FRAME
                env.bridge = sidebar.Bridge(None, env.server)
                env.bridge.app = Panes(env.typed, pid, vim_pid)
                env.bridge.latest = panes_frame(tty=tty, vim_tty=vim_tty)
                env.app.photo_fn = env.bridge.type_photo
                Path(sidebar.STATUS_DIR, f"{vim_pid}.json").write_text(json.dumps({"vim": {"mode": "NORMAL"}}))
                yield env
    return started


async def shown(env, identity):
    """A phone's /live, read through the daemon's first snapshot, FRAME, and its heartbeat."""
    reader, writer = await connect(env, identity)
    writer.write(wire("GET", "/live", headers=LIVE_HEADERS))
    await writer.drain()
    assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)).startswith(b"HTTP/1.1 101 ")
    assert json.loads((await server_message(reader))[1].removeprefix(b"data: ")) == FRAME
    assert (await server_message(reader))[1].startswith(b"event: heartbeat\n")
    env.lives += 1
    await until(lambda: env.ports.pending == 0)
    return reader, writer


def photo_head(session=CLAUDE, length=len(PHOTO), content_type="image/jpeg", query=None):
    target = "/photo?" + (urlencode({"session": session}) if query is None else query)
    return wire("POST", target, b"", [("Content-Type", content_type)], declared=length)


async def send(env, body=PHOTO, identity=None, seconds=5, **head):
    reader, writer = await connect(env, identity or env.phones[0])
    writer.write(photo_head(length=len(body), **head) + body)
    await writer.drain()
    return await asyncio.wait_for(reader.read(), seconds)


def kept():
    """{name: bytes} of the photo folder, which a test's own home holds."""
    folder = phone_photo.photo_folder()
    return {name: (folder / name).read_bytes() for name in os.listdir(folder)} if folder.exists() else {}


@pytest.mark.asyncio
async def test_a_photo_lands_once_byte_for_byte_and_its_quoted_path_is_typed_in_one_stroke(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        assert await send(env) == json_answer(200, {"ok": True})
        [(name, body)] = kept().items()
        assert body == PHOTO
        folder = phone_photo.photo_folder()
        assert stat.S_IMODE(os.lstat(folder / name).st_mode) == 0o600
        assert stat.S_IMODE(os.lstat(folder).st_mode) == 0o700
        assert env.typed == [(CLAUDE, f'@"{folder}/{name}" ')]
        assert env.logs == [f"phone photo {name}: {len(PHOTO)} bytes for {CLAUDE[:8]}"]


@pytest.mark.asyncio
async def test_a_photo_goes_in_after_the_prompt_or_answer_typing_into_its_pane(photo_ports):
    """One prompt, answer or photo at a time per pane: a photo sent while a prompt holds the pane waits for it, so it
    lands after the prompt's Enter and the prompt reads the box as it was typed."""
    async with photo_ports() as env:
        with phone_photo.PhotoFolder() as folder:
            name = phone_photo.write_photo(folder, PHOTO)
        async with env.bridge.answer_locks.setdefault(CLAUDE, asyncio.Lock()):
            photo = asyncio.ensure_future(env.bridge.type_photo(CLAUDE, name, sidebar.FROM_MAC))
            done, _ = await asyncio.wait([photo], timeout=2)
            assert (done, env.typed) == (set(), [])
        assert await photo == (200, {"typed": True})
        assert env.typed == [(CLAUDE, f'@"{phone_photo.photo_folder() / name}" ')]


@pytest.mark.asyncio
@pytest.mark.parametrize("size, stroke", [
    (262_144, '@"{path}" '),
    (262_145, "\x1b[200~{path}\x1b[201~"),
], ids=["at the mention cap", "past it"])
async def test_a_photo_claude_code_attaches_from_a_mention_is_typed_as_one_and_a_larger_one_is_pasted(photo_ports, size,
                                                                                                      stroke):
    """Claude Code attaches the file of an @ mention only up to 256 KiB; a larger photo goes in as a bracketed paste
    of its path alone, which Claude Code turns into an image as it arrives."""
    async with photo_ports() as env:
        with phone_photo.PhotoFolder() as folder:
            name = phone_photo.write_photo(folder, bytes(size))
        assert await env.bridge.type_photo(CLAUDE, name, sidebar.FROM_MAC) == (200, {"typed": True})
        assert env.typed == [(CLAUDE, stroke.format(path=phone_photo.photo_folder() / name))]


@pytest.mark.asyncio
@pytest.mark.parametrize("head, body, status, reason", [
    ({"content_type": "image/png"}, PHOTO, 415, "expected image/jpeg"),
    ({"content_type": "application/json"}, PHOTO, 415, "expected image/jpeg"),
    ({"length": phone_photo.MAX_BYTES + 1}, b"", 413, "body too large"),
    ({}, b"", 400, "no photo"),
    ({"query": ""}, PHOTO, 400, "malformed session"),
    ({"query": f"session={CLAUDE}&session={CLAUDE}"}, PHOTO, 400, "malformed session"),
    ({"query": f"session={CLAUDE}&other=1"}, PHOTO, 400, "malformed session"),
    ({"query": "session=" + "a" * 257}, PHOTO, 400, "malformed session"),
    ({"session": "w0t0p9:unknown"}, PHOTO, 404, "no such session"),
    ({"session": "w0t1p0:shell"}, PHOTO, 404, "no such session"),
    ({}, (PHOTOS / "exif-app1.jpg").read_bytes(), 422, "the photo carries metadata (APP1)"),
    ({}, b"\x89PNG\r\n\x1a\n" + bytes(64), 422, "not a JPEG"),
], ids=["png type", "json type", "over 3 MiB", "empty", "no query", "two sessions", "another field", "long session",
        "unknown session", "shell row", "exif", "png body"])
async def test_a_refusal_before_the_daemon_has_its_words_and_keeps_no_file(photo_ports, head, body, status, reason):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        reader, writer = await connect(env, env.phones[0])
        writer.write(photo_head(**{"length": len(body), **head}) + body)
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 5) == json_answer(status, {"error": reason})
        assert kept() == {}
        assert env.typed == []


@pytest.mark.asyncio
async def test_a_session_is_named_only_from_the_last_snapshot_relayed_to_that_phone(photo_ports):
    async with photo_ports(paired=2) as env:
        assert await send(env) == json_answer(404, {"error": "no such session"})
        await shown(env, env.phones[1])
        assert await send(env) == json_answer(404, {"error": "no such session"})
        assert kept() == {} and env.typed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("session, status, reason", [
    ("w0t0p1:codex", 409, "a photo reaches only a Claude Code session"),
    ("w0t0p8:omp", 409, "a photo reaches only a Claude Code session"),
    ("w0t0p2:remote", 409, "the photo stays on this Mac; build-box cannot read it"),
    ("w0t0p3:waiting", 409, "it is waiting on you"),
    ("w0t0p4:normal", 409, "its prompt is in vim NORMAL mode; press i there first"),
    ("w0t0p5:closed", 404, "the session has gone"),
    ("w0t0p6:asking", 409, "it is waiting on you"),
    ("w0t0p7:vim-now", 409, "its prompt is in vim NORMAL mode; press i there first"),
])
async def test_the_daemons_refusal_reaches_the_phone_and_the_file_goes(photo_ports, session, status, reason):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        assert await send(env, session=session) == json_answer(status, {"error": reason})
        assert kept() == {}
        assert env.typed == []


@pytest.mark.asyncio
async def test_a_refused_photo_is_deleted_though_the_upload_ends_while_the_folder_is_busy(photo_ports, monkeypatch):
    """Once the daemon has refused, the photo's delete waits its turn on the folder's worker; a forget that ends the
    upload meanwhile leaves the delete to run, so the photo does not wait 7 days for the sweep."""
    worker = phone_ports.PHOTO_FOLDER_WORKER
    busy, queued = threading.Event(), []
    real_submit = worker.submit

    def recorded(job, *args):
        queued.append(job)
        return real_submit(job, *args)
    monkeypatch.setattr(worker, "submit", recorded)
    async with photo_ports() as env:
        await shown(env, env.phones[0])

        async def refused_while_busy(session_id, name, asker):
            answer = await env.bridge.type_photo(session_id, name, asker)
            real_submit(busy.wait, 5)
            return answer
        env.app.photo_fn = refused_while_busy
        reader, writer = await connect(env, env.phones[0])
        writer.write(photo_head(session="w0t0p3:waiting") + PHOTO)
        await writer.drain()
        await until(lambda: phone_ports.drop_photo in queued)
        assert env.access.forget("pairing-0") is True
        assert await asyncio.wait_for(reader.read(), 5) == b""
        busy.set()
        await asyncio.wrap_future(real_submit(lambda: None))
        assert kept() == {} and env.typed == []


@pytest.mark.asyncio
async def test_a_refused_photo_the_gateway_cannot_delete_still_gets_the_daemons_words(photo_ports):
    """The folder turned unsafe between the write and the daemon's refusal: the delete is refused and logged, the
    photo stays for the sweep, and the phone hears why the daemon refused."""
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        folder = phone_photo.photo_folder()

        async def refused_then_unsafe(session_id, name, asker):
            answer = await env.bridge.type_photo(session_id, name, asker)
            os.chmod(folder, 0o755)
            return answer
        env.app.photo_fn = refused_then_unsafe
        assert await send(env, session="w0t0p3:waiting") == json_answer(409, {"error": "it is waiting on you"})
        [name] = kept()
        assert env.logs[-1] == f"phone photo {name} not deleted: {folder} has mode 0755, not 0700"
        assert env.typed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("front, answer", [
    (True, json_answer(409, {"error": "sleep is in front"})),
    (False, json_answer(200, {"ok": True})),
], ids=["another program", "the agent"])
async def test_the_terminals_foreground_is_read_again_right_before_the_stroke(photo_ports, front, answer):
    """The last rebuild saw the agent in front of its terminal; by the stroke another program may hold the
    terminal's foreground, and the path would go to it."""
    with agent_on_a_terminal(front) as (pid, tty):
        async with photo_ports() as env:
            await shown(env, env.phones[0])
            env.bridge.latest = sidebar.snapshot([agent(0, "claude", tty=tty)], here="this-mac")
            env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", pid)
            assert await send(env) == answer
            assert len(env.typed) == (0 if front else 1)
            assert len(kept()) == (0 if front else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("missing, reason", [
    ("listing", "the terminal could not be read"),
    ("state", "the agent's state could not be read"),
    ("terminal", "the agent is not on its terminal"),
    ("row's terminal", "the agent's terminal is not known"),
], ids=["no listing", "no state", "another terminal", "no terminal on the row"])
async def test_a_stroke_needs_every_fact_that_the_agent_holds_its_terminal(photo_ports, monkeypatch, missing, reason):
    """The path is typed only on evidence: the agent's pid from its claudeState, listed by ps on the row's terminal,
    in that terminal's foreground group. A ps that failed, a claudeState cleared, or the pid on another terminal
    proves none of that, nor does a row that names no terminal."""
    with agent_on_a_terminal(False) as (pid, tty), agent_on_a_terminal(False) as (_, other_tty):
        async with photo_ports() as env:
            await shown(env, env.phones[0])
            on = {"terminal": {"tty": other_tty}, "row's terminal": {}}.get(missing, {"tty": tty})
            env.bridge.latest = sidebar.snapshot([agent(0, "claude", **on)], here="this-mac")
            env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", pid)
            if missing == "listing":
                monkeypatch.setattr(sidebar, "read_tty_listing", lambda tty: "")
            if missing == "state":
                env.bridge.app.panes[CLAUDE].claude_state = None
            assert await send(env) == json_answer(409, {"error": reason})
            assert env.typed == [] and kept() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("change, answer", [
    ("a dialog", json_answer(409, {"error": "it is waiting on you"})),
    ("the row gone", json_answer(404, {"error": "the session has gone"})),
    ("another terminal", json_answer(409, {"error": "its terminal changed; send the photo again"})),
], ids=["a dialog", "the row gone", "another terminal"])
async def test_what_changes_while_the_terminal_is_read_stops_the_stroke(photo_ports, monkeypatch, change, answer):
    """Reading the terminal's processes takes up to 5 s; a permission prompt may open, a rebuild may drop the row or
    find the session on another terminal in that time, and the stroke must hear of it."""
    with agent_on_a_terminal(False) as (pid, tty):
        async with photo_ports() as env:
            await shown(env, env.phones[0])
            env.bridge.latest = sidebar.snapshot([agent(0, "claude", tty=tty)], here="this-mac")
            pane = env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", pid)
            real = sidebar.read_tty_listing

            def changing(read_tty):
                listing = real(read_tty)
                if change == "a dialog":
                    pane.claude_state = json.dumps({"state": "blocked", "pid": pid})
                elif change == "the row gone":
                    env.bridge.latest = sidebar.snapshot([], here="this-mac")
                else:
                    env.bridge.latest = sidebar.snapshot([agent(0, "claude", tty="ttys999")], here="this-mac")
                return listing
            monkeypatch.setattr(sidebar, "read_tty_listing", changing)
            assert await send(env) == answer
            assert env.typed == [] and kept() == {}


class ClosedPane(Pane):
    """A pane whose state iTerm2 cannot read: `status` is the VariableResponse status iTerm2 answers."""

    def __init__(self, session_id, typed, status):
        super().__init__(session_id, typed, "idle", 0)
        self.status = status

    async def async_get_variable(self, name):
        raise iterm2.rpc.RPCException(self.status)


@pytest.mark.asyncio
@pytest.mark.parametrize("status, answer", [
    ("SESSION_NOT_FOUND", json_answer(404, {"error": "the session has gone"})),
    ("MISSING_SCOPE", json_answer(409, {"error": "the agent's state could not be read"})),
], ids=["a closed pane", "another failed read"])
async def test_a_state_iterm2_cannot_read_refuses_and_takes_the_file(photo_ports, status, answer):
    """A pane closed while its terminal is read: iTerm2 answers the state's read with an error, and the phone hears
    the refusal, so the gateway deletes the photo instead of keeping it for the sweep."""
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        env.bridge.app.panes[CLAUDE] = ClosedPane(CLAUDE, env.typed, status)
        assert await send(env) == answer
        assert env.typed == [] and kept() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("reply, answer, logged", [
    (SESSION_NOT_FOUND, json_answer(404, {"error": "the session has gone"}), ""),
    ("REQUEST_MALFORMED", json_answer(409, {"error": "iTerm2 refused the stroke: REQUEST_MALFORMED"}),
     "sidebar: photo refused w0t0p0:c REQUEST_MALFORMED\n"),
], ids=["a pane closed before the stroke", "a write iTerm2 turned away"])
async def test_a_stroke_iterm2_refuses_types_nothing_and_takes_the_file(photo_ports, capsys, reply, answer, logged):
    """iTerm2 answers the stroke's write without typing it: the pane closed after its state was read, or iTerm2
    turned the write away. The phone hears why, and the gateway deletes the photo."""
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        env.bridge.app.panes[CLAUDE].connection.statuses = [reply]
        assert await send(env) == answer
        assert env.typed == [] and kept() == {}
        assert capsys.readouterr().out == "sidebar: page connected\n" + logged
        env.lives = 0  # its connect line is read above


@pytest.mark.asyncio
async def test_a_stroke_iterm2_does_not_answer_keeps_the_file_for_the_sweep(photo_ports, monkeypatch, capsys):
    """The stroke's write went out and iTerm2's reply never came, so the path may be in the prompt: the photo stays
    for the sweep, and the phone hears what it hears when the daemon does not answer in time."""
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.2)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        env.bridge.app.panes[CLAUDE].connection.held = asyncio.Event()
        assert await send(env) == json_answer(504, {"error": "the panel did not answer"})
        [(name, body)] = kept().items()
        assert body == PHOTO
        assert env.typed == [(CLAUDE, f'@"{phone_photo.photo_folder()}/{name}" ')]
        assert env.logs[-1] == (f"phone photo {name}: the daemon says iTerm2 did not answer the stroke within 0.2 s;"
                                " look at the pane; kept for the sweep")
        assert capsys.readouterr().out == ("sidebar: page connected\n"
                                           "sidebar: typing stopped w0t0p0:c after 0 of 1 keys: iTerm2 did not answer"
                                           " within 0.2 s\n")
        env.lives = 0  # its connect line is read above


@pytest.mark.asyncio
async def test_an_agent_that_exited_since_the_last_rebuild_gets_no_stroke(photo_ports):
    """Its claudeState still names it, but its process is gone: the pane is a shell, which would run the path."""
    gone = subprocess.Popen(["/usr/bin/true"])
    gone.wait()
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", gone.pid)
        assert await send(env) == json_answer(409, {"error": "the agent has exited"})
        assert env.typed == [] and kept() == {}


@pytest.mark.asyncio
async def test_a_normal_mode_payload_older_than_the_sessions_process_is_another_sessions_and_types(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        stale = Path(sidebar.STATUS_DIR, f"{env.pid}.json")
        stale.write_text(json.dumps({"vim": {"mode": "NORMAL"}}))
        two_minutes_ago = time.time() - 120
        os.utime(stale, (two_minutes_ago, two_minutes_ago))
        assert await send(env) == json_answer(200, {"ok": True})
        assert len(env.typed) == 1


@pytest.mark.asyncio
async def test_an_agent_started_since_the_last_rebuild_in_vim_normal_mode_gets_no_stroke(photo_ports):
    """The last rebuild's process table has no start for an agent started on the terminal since, as one restarted
    there would be; its statusline payload, written after it started, says NORMAL, and the path would run as vim
    commands."""
    with agent_on_a_terminal(False) as (pid, tty):
        async with photo_ports() as env:
            await shown(env, env.phones[0])
            env.bridge.latest = sidebar.snapshot([agent(0, "claude", tty=tty)], here="this-mac")
            env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", pid)
            Path(sidebar.STATUS_DIR, f"{pid}.json").write_text(json.dumps({"vim": {"mode": "NORMAL"}}))
            assert await send(env) == json_answer(409, {"error": "its prompt is in vim NORMAL mode; press i there first"})
            assert env.typed == [] and kept() == {}


@pytest.mark.asyncio
async def test_an_agent_whose_start_its_terminal_listing_cannot_give_gets_no_stroke(photo_ports, monkeypatch):
    """Without the agent's start, no statusline payload can be told for its own, so its vim mode is unknown."""
    with agent_on_a_terminal(False) as (pid, tty):
        async with photo_ports() as env:
            await shown(env, env.phones[0])
            env.bridge.latest = sidebar.snapshot([agent(0, "claude", tty=tty)], here="this-mac")
            env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", pid)
            real, garbled = sidebar.read_tty_listing, []

            def unstamped(read_tty):
                lines = []
                for line in real(read_tty).splitlines():
                    parts = line.split(None, sidebar.PROCESS_FIELDS)
                    if parts and parts[0] == str(pid):
                        parts[sidebar.LSTART] = ["Xxx", "Xxx", "99", "99:99:99", "9999"]
                        line = " ".join(parts)
                        garbled.append(pid)
                    lines.append(line)
                return "\n".join(lines) + "\n"
            monkeypatch.setattr(sidebar, "read_tty_listing", unstamped)
            assert await send(env) == json_answer(409, {"error": "the agent's start time could not be read"})
            assert garbled == [pid]
            assert env.typed == [] and kept() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("settings, answer", [
    ('{"editorMode": "vim"}', json_answer(409, {"error": "vim mode is on and its prompt's mode is unknown"})),
    ('{"editorMode": "normal"}', json_answer(200, {"ok": True})),
    (None, json_answer(200, {"ok": True})),
    ('{"editorMode": ', json_answer(409, {"error": "Claude Code's settings could not be read"})),
], ids=["vim mode on", "vim mode off", "no settings file", "settings that do not parse"])
async def test_with_no_payload_naming_its_vim_mode_claude_codes_settings_decide(photo_ports, settings, answer):
    """No statusline payload of the agent's own process (the bridge not installed, or no render since it started)
    says which vim mode its prompt is in. With vim mode on in Claude Code's settings, the prompt may be in NORMAL
    mode and the path would run as vim commands; with it off, or no settings written, which is Claude Code's
    default, there is no vim mode; settings that cannot be read prove neither."""
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        if settings is not None:
            env.claude_settings.write_text(settings)
        assert await send(env) == answer
        typed = answer == json_answer(200, {"ok": True})
        assert len(env.typed) == (1 if typed else 0)
        assert len(kept()) == (1 if typed else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("program", ["-zsh", "/usr/bin/vim"], ids=["a login shell", "another program"])
async def test_a_pid_claude_code_left_and_another_program_took_gets_no_stroke(photo_ports, program):
    """Claude Code exited without clearing its pane's state and a later program on that terminal got the same pid:
    the pid is listed on the row's terminal, in front, started before the stroke, but it is not Claude Code."""
    with agent_on_a_terminal(False, program) as (pid, tty):
        async with photo_ports() as env:
            await shown(env, env.phones[0])
            env.bridge.latest = sidebar.snapshot([agent(0, "claude", tty=tty)], here="this-mac")
            env.bridge.app.panes[CLAUDE] = Pane(CLAUDE, env.typed, "idle", pid)
            assert await send(env) == json_answer(409, {"error": "the agent's process is not Claude Code"})
            assert env.typed == [] and kept() == {}


@pytest.mark.asyncio
async def test_a_photo_folder_of_mode_0755_refuses_with_500_and_writes_nothing(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        folder = phone_photo.photo_folder()
        folder.mkdir(parents=True)
        os.chmod(folder.parent, 0o700)
        os.chmod(folder, 0o755)
        assert await send(env) == json_answer(500, {"error": "the Mac's photo folder is not safe to write"})
        assert os.listdir(folder) == [] and env.typed == []
        assert env.logs == [f"phone photo refused: the photo folder is not safe to write: {folder} has mode 0755, "
                            "not 0700"]


def photos_in_the_folder(count):
    """Fills the photo folder with `count` of the Mac's photos, one byte each, taken now."""
    with phone_photo.PhotoFolder() as folder:
        for _ in range(count):
            phone_photo.write_photo(folder, b"x")


@pytest.mark.asyncio
async def test_a_folder_holding_two_thousand_photos_answers_507_and_writes_nothing(photo_ports):
    """Far under its bytes, a folder of tiny photos is full by their count: each is a file to list and stat."""
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        photos_in_the_folder(1999)
        assert await send(env) == json_answer(200, {"ok": True})
        assert await send(env) == json_answer(507, {"error": "the Mac's photo folder is full"})
        assert len(kept()) == 2000 and len(env.typed) == 1


@pytest.mark.asyncio
async def test_two_phones_at_the_folders_last_place_get_one_place_between_them(photo_ports):
    """The count of the folder and the write it allows go together, so two uploads never both take the last
    place."""
    async with photo_ports(paired=2) as env:
        await shown(env, env.phones[0])
        await shown(env, env.phones[1])
        photos_in_the_folder(1999)
        answers = await asyncio.gather(send(env), send(env, identity=env.phones[1]))
        assert sorted(answers) == sorted([json_answer(200, {"ok": True}),
                                          json_answer(507, {"error": "the Mac's photo folder is full"})])
        assert len(kept()) == 2000 and len(env.typed) == 1


class Held:
    """One step of a photo's way, from `module`, made slow: it waits for `release`, at most 5 s, before it runs."""

    def __init__(self, monkeypatch, module, name):
        self.entered, self.release, self.left = threading.Event(), threading.Event(), threading.Event()
        real = getattr(module, name)

        def slow(*args, **kwargs):
            self.entered.set()
            self.release.wait(5)
            try:
                return real(*args, **kwargs)
            finally:
                self.left.set()
        monkeypatch.setattr(module, name, slow)


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["check_jpeg", "sweep", "write_photo"])
async def test_the_gateway_answers_other_requests_while_a_photos_slow_step_runs(photo_ports, monkeypatch, step):
    """Checking 3 MiB of JPEG, sweeping the folder and writing the photo take time; on the gateway's loop they would
    hold every phone's requests, terminals and /live relays until they end."""
    held = Held(monkeypatch, phone_photo, step)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        first = asyncio.ensure_future(send(env, seconds=10))
        await until(held.entered.is_set)
        assert await send(env) == json_answer(409, {"error": "this phone is already sending a photo"})
        assert not held.left.is_set()
        held.release.set()
        assert await first == json_answer(200, {"ok": True})
        assert len(kept()) == 1 and len(env.typed) == 1


@pytest.mark.asyncio
async def test_a_forget_while_the_photo_is_written_types_nothing_and_keeps_no_file(photo_ports, monkeypatch):
    """The write runs off the loop and outlives the upload a forget cancels; the file it made goes once it ends."""
    held = Held(monkeypatch, phone_photo, "write_photo")
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        reader, writer = await connect(env, env.phones[0])
        writer.write(photo_head() + PHOTO)
        await writer.drain()
        await until(held.entered.is_set)
        assert env.access.forget("pairing-0") is True
        held.release.set()
        assert await asyncio.wait_for(reader.read(), 5) == b""
        await until(lambda: held.left.is_set() and os.listdir(phone_photo.photo_folder()) == [])
        assert env.typed == []


@pytest.mark.asyncio
async def test_a_folder_holding_its_limit_answers_507_and_writes_nothing(photo_ports, monkeypatch):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        assert await send(env) == json_answer(200, {"ok": True})
        monkeypatch.setattr(phone_photo, "FOLDER_LIMIT", 2 * len(PHOTO) - 1)
        assert await send(env) == json_answer(507, {"error": "the Mac's photo folder is full"})
        assert len(kept()) == 1 and len(env.typed) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["forget", "suspend"])
async def test_a_revocation_while_the_body_is_half_sent_answers_changed_and_keeps_no_file(photo_ports, revocation):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        reader, writer = await connect(env, env.phones[0])
        writer.write(photo_head() + PHOTO[:len(PHOTO) // 2])
        await writer.drain()
        await until(lambda: env.ports._photos == {"pairing-0"})
        if revocation == "forget":
            assert env.access.forget("pairing-0") is True
        else:
            env.access.suspend("test suspension")
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(503, {"error": "phone access changed"})
        assert kept() == {} and env.typed == []
        await until(lambda: env.ports._photos == set())


@pytest.mark.asyncio
async def test_a_second_photo_while_the_first_ones_body_is_held_back_is_refused_409(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        reader, writer = await connect(env, env.phones[0])
        writer.write(photo_head() + PHOTO[:100])
        await writer.drain()
        await until(lambda: env.ports._photos == {"pairing-0"})
        assert await send(env) == json_answer(409, {"error": "this phone is already sending a photo"})
        writer.write(PHOTO[100:])
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 5) == json_answer(200, {"ok": True})
        assert len(kept()) == 1 and len(env.typed) == 1


@pytest.mark.asyncio
async def test_a_phone_asking_for_the_daemons_photo_typing_itself_is_refused_404(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        reader, writer = await connect(env, env.phones[0])
        body = json.dumps({"session_id": CLAUDE, "photo": "a" * 20 + ".jpg"}).encode()
        writer.write(wire("POST", "/type-photo", body, [("Content-Type", "application/json")]))
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(404, {"error": "not found"})
        assert env.typed == []


@pytest.mark.asyncio
async def test_a_daemon_that_does_not_answer_in_time_gets_504_and_the_file_stays_for_the_sweep(photo_ports,
                                                                                            monkeypatch):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        held = asyncio.Event()

        async def hung(session_id, name, asker):
            await held.wait()
        env.app.photo_fn = hung
        monkeypatch.setattr(phone_ports, "PHOTO_TYPE_SECONDS", 0.2)
        assert await send(env) == json_answer(504, {"error": "the panel did not answer"})
        [(name, body)] = kept().items()
        assert body == PHOTO and env.typed == []
        assert env.logs[-1] == f"phone photo {name}: no answer from the daemon within 0.2 s; kept for the sweep"
        held.set()


@pytest.mark.asyncio
async def test_the_gateways_sweep_runs_at_once_logs_a_stranger_once_and_ends_at_stop():
    with phone_photo.PhotoFolder() as folder:
        old, fresh = phone_photo.write_photo(folder, PHOTO), phone_photo.write_photo(folder, PHOTO)
    stranger = f"left-{os.getpid()}-{id(PHOTO)}.txt"
    eight_days = time.time() - 8 * 86400
    os.utime(phone_photo.photo_folder() / old, (eight_days, eight_days))
    (phone_photo.photo_folder() / stranger).write_text("not a photo")
    logs, stop = [], asyncio.Event()
    stop.set()
    await asyncio.wait_for(phone_ports.photo_sweeps(logs.append, stop), 2)
    await asyncio.wait_for(phone_ports.photo_sweeps(logs.append, stop), 2)
    assert sorted(os.listdir(phone_photo.photo_folder())) == sorted([fresh, stranger])
    assert logs == [f"phone photo folder: left {stranger!r}, which is not one of the Mac's photos"]


@pytest.mark.asyncio
async def test_the_gateways_sweep_says_why_an_unsafe_folder_was_not_swept_and_makes_no_folder():
    logs, stop = [], asyncio.Event()
    stop.set()
    await asyncio.wait_for(phone_ports.photo_sweeps(logs.append, stop), 2)
    assert logs == [] and not phone_photo.photo_folder().exists()
    phone_photo.photo_folder().mkdir(parents=True)
    os.chmod(phone_photo.photo_folder().parent, 0o700)
    os.chmod(phone_photo.photo_folder(), 0o755)
    await asyncio.wait_for(phone_ports.photo_sweeps(logs.append, stop), 2)
    assert logs == [f"phone photo folder not swept: {phone_photo.photo_folder()} has mode 0755, not 0700"]


@pytest.mark.asyncio
async def test_with_the_daemon_gone_a_photo_is_answered_503_and_no_file_stays(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        daemon_gone(env)
        assert await send(env) == json_answer(503, {"error": "the panel is not running"})
        assert kept() == {} and env.typed == []


@pytest.mark.asyncio
async def test_a_lease_the_daemon_ends_after_the_send_is_answered_503_and_the_file_stays(photo_ports):
    async def dying(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.close()

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        daemon_gone(env)
        stand_in = await asyncio.start_unix_server(dying, str(env.folder / "daemon.sock"))
        try:
            assert await send(env) == json_answer(503, {"error": "the panel stopped answering"})
        finally:
            stand_in.close()
            await stand_in.wait_closed()
        [(name, body)] = kept().items()
        assert body == PHOTO and env.typed == []
        assert env.logs[-1] == f"phone photo {name}: the lease ended before the daemon answered; kept for the sweep"


@pytest.mark.asyncio
async def test_a_phone_at_its_forward_limit_is_answered_503_and_no_file_is_written(photo_ports, monkeypatch):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        monkeypatch.setattr(phone_ports, "PHONE_FORWARD_LIMIT", 0)
        assert await send(env) == json_answer(503, {"error": "too many requests from this phone"})
        assert kept() == {} and env.typed == []


@pytest.mark.asyncio
async def test_a_write_the_disk_fails_otherwise_than_full_is_answered_500(photo_ports, monkeypatch):
    def failing(folder, body):
        raise OSError(errno.EIO, "Input/output error")
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        monkeypatch.setattr(phone_photo, "write_photo", failing)
        assert await send(env) == json_answer(500, {"error": "the photo could not be written"})
        assert kept() == {} and env.typed == []
        assert env.logs[-1] == "phone photo not written: [Errno 5] Input/output error"


@pytest.mark.asyncio
async def test_a_forget_while_the_daemon_types_keeps_the_file_the_daemon_was_sent(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        asked, held = asyncio.Event(), asyncio.Event()

        async def hung(session_id, name, asker):
            asked.set()
            await held.wait()
        env.app.photo_fn = hung
        reader, writer = await connect(env, env.phones[0])
        writer.write(photo_head() + PHOTO)
        await writer.drain()
        await asyncio.wait_for(asked.wait(), 5)
        assert env.access.forget("pairing-0") is True
        # The forgotten phone's connection closes with no answer; the daemon was sent the name, so the file stays.
        assert await asyncio.wait_for(reader.read(), 5) == b""
        [(name, body)] = kept().items()
        assert body == PHOTO and env.typed == []
        held.set()


@pytest.mark.asyncio
async def test_the_gateways_stop_while_a_body_is_half_sent_answers_nothing_and_keeps_no_file(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        reader, writer = await connect(env, env.phones[0])
        writer.write(photo_head() + PHOTO[:len(PHOTO) // 2])
        await writer.drain()
        await until(lambda: env.ports._photos == {"pairing-0"})
        await asyncio.wait_for(env.ports.stop(), 2)
        assert await asyncio.wait_for(reader.read(), 2) == b""
        assert kept() == {} and env.typed == []


@pytest.mark.asyncio
async def test_the_daemon_types_only_a_photo_the_folder_holds(photo_ports):
    async with photo_ports() as env:
        with phone_photo.PhotoFolder():
            pass
        assert await env.bridge.type_photo(CLAUDE, "a" * 20 + ".jpg", sidebar.FROM_MAC) == (
            409, {"error": "no such photo"})
        assert env.typed == []


def test_the_page_never_reaches_the_daemons_photo_typing(tmp_path):
    app = sidebar.Sidebar("token", tmp_path / "page.html", lambda: FRAME, lambda *args: None,
                          settings_path=tmp_path / "settings.json")
    body = json.dumps({"session_id": CLAUDE, "photo": "a" * 20 + ".jpg"}).encode()
    assert app.route("POST", "/type-photo", body, sidebar.FROM_MAC) == (
        404, "application/json", b'{"error": "not found"}')


@pytest.fixture
def two_mib_volume(monkeypatch):
    """The photo folder's home on a 2 MiB disk image the test attaches, and detaches at its end. Attaching a disk
    image is for a workhorse, never a laptop under endpoint security, so the run asks for it by name."""
    if os.environ.get("AGENTS_SIDEBAR_DISK_IMAGE_TESTS") != "1":
        pytest.skip("attaches a disk image: set AGENTS_SIDEBAR_DISK_IMAGE_TESTS=1 on a workhorse")
    folder = Path(tempfile.mkdtemp(prefix="photo-volume-"))
    image, mount = folder / "small.dmg", folder / "mount"
    subprocess.run(["hdiutil", "create", "-size", "2m", "-fs", "HFS+", "-volname", "photos", "-quiet", str(image)],
                   check=True)
    mount.mkdir()
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-quiet", "-mountpoint", str(mount), str(image)], check=True)
    try:
        (mount / "Library" / "Application Support").mkdir(parents=True)
        monkeypatch.setattr(phone_photo, "HOME", mount)
        yield mount
    finally:
        subprocess.run(["hdiutil", "detach", "-quiet", str(mount)], check=True)
        image.unlink()
        mount.rmdir()
        folder.rmdir()


@pytest.mark.asyncio
async def test_a_full_volume_answers_507_and_leaves_no_partial_file(photo_ports, two_mib_volume):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        large = PHOTO[:-2] + bytes(2_500_000) + b"\xff\xd9"
        assert phone_photo.check_jpeg(large) is None
        assert await send(env, large, seconds=20) == json_answer(507, {"error": "the Mac's disk is full"})
        assert kept() == {} and env.typed == []
        assert env.logs[-1].startswith("phone photo not written: [Errno 28] No space left on device")
