"""Tests for request handling: auth, SSE framing, action dispatch."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import http_wire
import links
import ports
from sidebar import Sidebar

TOKEN = "lQuxAh5DplagEnuB_cy5XepFMk2v6-7m"  # shape of a real secrets.token_urlsafe(24)


def build(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("<h1>sidebar</h1>")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda session_id, verb, text, asker: None)


def test_wrong_token_is_refused(tmp_path):
    """The daemon binds 127.0.0.1, but any local process can reach that port.
    The token is the only thing separating this sidebar from a local
    "focus any terminal and type into it" API.
    """
    status, _, _ = build(tmp_path).handle("GET", "/?token=wrong", b"")
    assert status == 403


def test_correct_token_serves_the_page(tmp_path):
    status, content_type, body = build(tmp_path).handle("GET", f"/?token={TOKEN}", b"")
    assert (status, content_type) == (200, "text/html; charset=utf-8")
    assert b"<h1>sidebar</h1>" in body


def test_missing_token_is_refused(tmp_path):
    """No token at all, not merely a wrong one."""
    assert build(tmp_path).handle("GET", "/", b"")[0] == 403


def record(tmp_path, snapshot=None):
    calls = []
    page = tmp_path / "page.html"
    page.write_text("x")
    server = Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: snapshot or {"groups": []},
                     action_fn=lambda session_id, verb, text, asker: calls.append((session_id, verb, text)))
    return server, calls


def test_focus_verb_dispatches(tmp_path):
    server, calls = record(tmp_path)
    status, _, _ = server.handle(
        "POST", f"/action?token={TOKEN}",
        b'{"session_id": "D515C9B9-0424-4EAF-8F38-19C1957C266E", "verb": "focus"}')
    assert status == 200
    assert calls == [("D515C9B9-0424-4EAF-8F38-19C1957C266E", "focus", None)]


@pytest.mark.asyncio
async def test_send_verb_carries_its_text(tmp_path):
    server, calls = record_landed(tmp_path)
    status, _, _ = await server.handle("POST", f"/action?token={TOKEN}",
                                       b'{"session_id": "abc", "verb": "send", "text": "ls\\n"}')
    assert status == 200
    assert calls == [("abc", "send", "ls\n")]


def snapshot_of(state):
    """A snapshot listing one agent row, "abc", in that state."""
    return {"groups": [{"name": "AGENTS", "rows": [{"session_id": "abc", "state": state}]}]}


def test_a_prompt_to_a_session_waiting_on_you_is_refused_with_the_reason(tmp_path):
    """Checked against the last rebuild before anything is typed, so the
    page can say why on the card."""
    server, calls = record(tmp_path, snapshot_of("blocked"))
    status, _, body = server.handle("POST", f"/action?token={TOKEN}",
                                    b'{"session_id": "abc", "verb": "prompt", "text": "/compact\\n"}')
    assert (status, json.loads(body)) == (409, {"error": "it is waiting on you"})
    assert calls == []


def record_landed(tmp_path, snapshot=None):
    server, calls = record(tmp_path, snapshot)
    recording = server.action_fn
    # The daemon's dispatch hands the route the action's task; this one has ended with every key typed.
    landed = asyncio.get_running_loop().create_future()
    landed.set_result(None)
    server.action_fn = lambda *args: recording(*args) or landed
    return server, calls


@pytest.mark.asyncio
async def test_a_prompt_to_an_idle_session_carries_its_text(tmp_path):
    server, calls = record_landed(tmp_path, snapshot_of("idle"))
    status, _, _ = await server.handle("POST", f"/action?token={TOKEN}",
                                       b'{"session_id": "abc", "verb": "prompt", "text": "/compact\\n"}')
    assert status == 200
    assert calls == [("abc", "prompt", "/compact\n")]


def test_a_prompt_to_a_pane_whose_agent_has_left_is_refused(tmp_path):
    """Once its agent exits the pane is a plain shell, listed under SESSIONS,
    and the shell would run the text as a command."""
    snapshot = {"groups": [{"name": "AGENTS", "rows": []},
                           {"name": "SESSIONS", "rows": [{"session_id": "abc", "label": "zsh"}]}]}
    server, calls = record(tmp_path, snapshot)
    status, _, body = server.handle("POST", f"/action?token={TOKEN}",
                                    b'{"session_id": "abc", "verb": "prompt", "text": "/compact\\n"}')
    assert (status, json.loads(body)) == (409, {"error": "no agent runs there"})
    assert calls == []


@pytest.mark.asyncio
async def test_a_prompt_to_an_agent_that_has_reported_no_state_yet_carries_its_text(tmp_path):
    """An agent before its first report is an AGENTS row with no state."""
    server, calls = record_landed(tmp_path, {"groups": [{"name": "AGENTS", "rows": [{"session_id": "abc"}]}]})
    status, _, _ = await server.handle("POST", f"/action?token={TOKEN}",
                                       b'{"session_id": "abc", "verb": "prompt", "text": "/compact\\n"}')
    assert status == 200
    assert calls == [("abc", "prompt", "/compact\n")]


def test_a_prompt_without_text_is_refused_and_dispatches_nothing(tmp_path):
    server, calls = record(tmp_path, snapshot_of("idle"))
    status, _, body = server.handle("POST", f"/action?token={TOKEN}",
                                    b'{"session_id": "abc", "verb": "prompt"}')
    assert (status, json.loads(body)) == (400, {"error": "a prompt needs its text"})
    assert calls == []


def test_close_verb_dispatches(tmp_path):
    server, calls = record(tmp_path)
    status, _, _ = server.handle("POST", f"/action?token={TOKEN}",
                                 b'{"session_id": "abc", "verb": "close"}')
    assert status == 200
    assert calls == [("abc", "close", None)]


@pytest.mark.parametrize("verb, text", [("notify", "blocked"), ("sound", "done"),
                                        ("bring", None), ("return", None)])
def test_alerts_are_the_daemons_to_decide_so_a_page_cannot_ask_for_one(tmp_path, verb, text):
    """A page that fell behind announced a backlog of old moments at once, and
    each window's page had its own copy of the settings. The daemon now reads
    the sessions and decides; a page asking still (one open from before the
    change) is refused."""
    server, calls = record(tmp_path)
    body = {"session_id": "abc", "verb": verb, "text": text}
    status, _, _ = server.handle("POST", f"/action?token={TOKEN}", json.dumps(body).encode())
    assert status == 400
    assert calls == []


def test_answer_verb_carries_the_pick_and_its_question(tmp_path):
    async def answered():
        server, calls = record_landed(tmp_path)
        reply = server.handle("POST", f"/action?token={TOKEN}",
                              b'{"session_id": "abc", "verb": "answer", "text": "{\\"pick\\": 2, \\"question\\": \\"Q?\\"}"}')
        # As Server.answer reads it: an answer's reply comes once its keys are typed.
        status, _, _ = await reply if asyncio.iscoroutine(reply) else reply
        return status, calls

    status, calls = asyncio.run(answered())
    assert status == 200
    assert calls == [("abc", "answer", '{"pick": 2, "question": "Q?"}')]


def test_unknown_verb_is_refused_and_dispatches_nothing(tmp_path):
    """There is a short fixed list of verbs. Anything else is refused rather than passed
    through -- the action_fn reaches the live iTerm2 API.
    """
    server, calls = record(tmp_path)
    status, _, _ = server.handle("POST", f"/action?token={TOKEN}",
                                 b'{"session_id": "abc", "verb": "split"}')
    assert status == 400
    assert calls == []


@pytest.mark.parametrize("body", [
    b'["send"]',
    b'{"session_id": ["abc"], "verb": "send", "text": "ls"}',
    b'{"session_id": "", "verb": "focus"}',
    b'{"session_id": "abc", "verb": "send", "text": {"keys": "ls"}}',
])
def test_an_action_whose_parts_are_not_strings_is_refused(tmp_path, body):
    """A list for a session id would reach the daemon's per-session tables as a key."""
    server, calls = record(tmp_path)
    status, _, _ = server.handle("POST", f"/action?token={TOKEN}", body)
    assert status == 400
    assert calls == []


def test_sse_frame_is_one_data_line_terminated_by_a_blank_line(tmp_path):
    from http_wire import sse_frame
    assert sse_frame({"groups": []}) == b'data: {"groups": []}\n\n'


def test_sse_frame_survives_a_newline_in_the_payload(tmp_path):
    """A literal newline inside data would split one frame into two and
    desynchronise the stream. A session label can contain anything a directory
    name can, so this is reachable, not theoretical.
    """
    from http_wire import sse_frame
    frame = sse_frame({"label": "two\nlines"})
    assert frame.count(b"\n\n") == 1
    assert frame.endswith(b"\n\n")
    assert b"two\nlines" not in frame


def test_heartbeat_is_a_distinct_event(tmp_path):
    """The page counts heartbeats to decide when to paint everything STALE, so
    it must not confuse one with a snapshot.
    """
    from sidebar import heartbeat_frame
    assert heartbeat_frame(True).startswith(b"event: heartbeat\n")
    assert not heartbeat_frame(True).startswith(b"data:")


def test_parse_request_reads_the_request_line_and_content_length():
    from http_wire import parse_request
    raw = (b"POST /action?token=x HTTP/1.1\r\n"
           b"Host: 127.0.0.1:62155\r\n"
           b"Content-Length: 17\r\n\r\n")
    assert parse_request(raw) == ("POST", "/action?token=x", 17)


def test_parse_request_defaults_to_no_body():
    from http_wire import parse_request
    assert parse_request(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n") == ("GET", "/", 0)


def test_parse_request_survives_a_garbage_first_line():
    """WebKit is not the only thing that can reach this port. A malformed
    request must not take the daemon down with an unhandled exception.
    """
    from http_wire import parse_request
    assert parse_request(b"\x16\x03\x01garbage\r\n\r\n") == (None, None, 0)


@pytest.mark.parametrize(("headers", "expected"), [
    (b"Content-Length: +5\r\n", http_wire.DeclaredLengthRefusal.MALFORMED),
    (b"Content-Length: -5\r\n", http_wire.DeclaredLengthRefusal.MALFORMED),
    (b"Content-Length: 12abc\r\n", http_wire.DeclaredLengthRefusal.MALFORMED),
    (b"Content-Length: \r\n", http_wire.DeclaredLengthRefusal.MALFORMED),
    (b"Content-Length: 0\r\ncontent-length: 0\r\n", http_wire.DeclaredLengthRefusal.MALFORMED),
    (b"Content-Length: 65537\r\n", http_wire.DeclaredLengthRefusal.TOO_LARGE),
    (b"Content-Length: " + b"9" * 5000 + b"\r\n", http_wire.DeclaredLengthRefusal.TOO_LARGE),
    (b"Content-Length: 65536\r\n", 65536),
    (b"Content-Length: " + b"0" * 5000 + b"65536\r\n", 65536),
], ids=["plus", "negative", "suffix", "empty", "duplicate", "too-large", "many-nines", "limit", "leading-zeros"])
def test_parse_request_classifies_the_declared_length(headers, expected):
    head = b"POST /action HTTP/1.1\r\n" + headers + b"\r\n"

    assert http_wire.parse_request(head) == ("POST", "/action", expected)


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [16384, 16385])
async def test_request_head_boundary(size):
    prefix = b"GET /settings HTTP/1.1\r\nX-Pad: "
    head = prefix + b"x" * (size - len(prefix) - 4) + b"\r\n\r\n"
    reader = asyncio.StreamReader(limit=16384)
    reader.feed_data(head)
    reader.feed_eof()

    result = await http_wire.read_request(reader)

    if size == 16384:
        assert result == http_wire.Request("GET", "/settings", head, b"")
    else:
        assert result == http_wire.RequestClosed()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [65536, 65537])
async def test_request_body_boundary(size):
    head = f"POST /action HTTP/1.1\r\nContent-Length: {size}\r\n\r\n".encode()
    reader = asyncio.StreamReader(limit=16384)
    reader.feed_data(head)
    body = bytes(range(256)) * 256
    if size == 65536:
        reader.feed_data(body)
        reader.feed_eof()

    result = await asyncio.wait_for(http_wire.read_request(reader), timeout=1)

    if size == 65536:
        assert result == http_wire.Request("POST", "/action", head, body)
    else:
        assert result == http_wire.RequestRefused(b"HTTP/1.1 413 Content Too Large\r\nContent-Length: 0\r\n\r\n")
        reader.feed_data(b"unread body")
        reader.feed_eof()
        assert await reader.read() == b"unread body"


@pytest.mark.asyncio
@pytest.mark.parametrize("headers", [
    b"Content-Length: -5\r\n",
    b"Content-Length: 12abc\r\n",
    b"Content-Length: +5\r\n",
    b"Content-Length: \r\n",
    b"Content-Length: 0\r\ncontent-length: 0\r\n",
    b"Content-Length: \xb2\r\n",
])
async def test_request_refuses_invalid_content_length(headers):
    reader = asyncio.StreamReader(limit=16384)
    reader.feed_data(b"POST /action HTTP/1.1\r\n" + headers + b"\r\n")
    reader.feed_eof()

    result = await http_wire.read_request(reader)

    assert result == http_wire.RequestRefused(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")


@pytest.mark.asyncio
@pytest.mark.parametrize("data", [
    b"GET /settings HTTP/1.1\r\nHost: x\r\n",
    b"POST /action HTTP/1.1\r\nContent-Length: 5\r\n\r\nx",
])
async def test_request_deadlines_close_without_an_answer(monkeypatch, data):
    monkeypatch.setattr(http_wire, "REQUEST_SECONDS", 0.2)
    reader = asyncio.StreamReader(limit=16384)
    reader.feed_data(data)

    result = await asyncio.wait_for(http_wire.read_request(reader), timeout=1)

    assert result == http_wire.RequestClosed()


@pytest.mark.asyncio
async def test_request_body_eof_closes_without_an_answer():
    reader = asyncio.StreamReader(limit=16384)
    reader.feed_data(b"POST /action HTTP/1.1\r\nContent-Length: 5\r\n\r\nx")
    reader.feed_eof()

    result = await http_wire.read_request(reader)

    assert result == http_wire.RequestClosed()


@pytest.mark.asyncio
@pytest.mark.parametrize("oversized", [True, False])
async def test_request_lengths_with_many_digits(oversized):
    value = b"9" * 5000 if oversized else b"0" * 5000 + b"65536"
    head = b"POST /action HTTP/1.1\r\nContent-Length: " + value + b"\r\n\r\n"
    reader = asyncio.StreamReader(limit=16384)
    reader.feed_data(head)
    body = b"x" * 65536
    if not oversized:
        reader.feed_data(body)
    reader.feed_eof()

    result = await http_wire.read_request(reader)

    if oversized:
        assert result == http_wire.RequestRefused(b"HTTP/1.1 413 Content Too Large\r\nContent-Length: 0\r\n\r\n")
    else:
        assert result == http_wire.Request("POST", "/action", head, body)


def test_a_heartbeat_says_whether_the_data_behind_it_is_fresh():
    """The heartbeat proves the socket is alive. On its own that is exactly the
    plausible-old-data failure this panel exists to avoid: a stalled iTerm
    refresh kept every row and permission badge looking current forever, while
    poll() only printed the error. The frame now carries the verdict.
    """
    from sidebar import heartbeat_frame
    assert heartbeat_frame(True) == b'event: heartbeat\ndata: {"fresh": true}\n\n'
    assert heartbeat_frame(False) == b'event: heartbeat\ndata: {"fresh": false}\n\n'


def test_data_is_not_fresh_before_the_first_successful_rebuild():
    """Startup with a failing iTerm2: nothing has ever been read, so the panel
    must say so rather than show an empty list as though it were the truth.
    """
    from sidebar import rebuild_is_fresh
    assert rebuild_is_fresh(None, 100.0) is False


def test_data_is_fresh_while_rebuilds_keep_landing():
    from sidebar import rebuild_is_fresh, POLL_SECONDS
    assert rebuild_is_fresh(100.0, 100.0) is True
    assert rebuild_is_fresh(100.0, 100.0 + POLL_SECONDS) is True


def test_data_goes_unfresh_once_rebuilds_stop_landing():
    """Three poll intervals with nothing succeeding. Two consecutive failures
    are a stall, not a blip -- one is within the noise of a busy iTerm2.
    """
    from sidebar import rebuild_is_fresh, POLL_SECONDS
    assert rebuild_is_fresh(100.0, 100.0 + POLL_SECONDS * 3 + 0.1) is False


def accounts_server(tmp_path, result=None):
    calls = []
    page = tmp_path / "page.html"
    page.write_text("x")

    def accounts_fn(op, request, check):
        calls.append((op, request.get("account_id")))
        if isinstance(result, Exception):
            raise result
        return result

    server = Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                     action_fn=lambda *a: None, accounts_fn=accounts_fn)
    return server, calls


def test_adding_the_live_account_dispatches_and_reports_its_name(tmp_path):
    server, calls = accounts_server(tmp_path, result={"id": "acct-1", "name": "Account 1"})
    status, _, body = server.handle("POST", f"/accounts?token={TOKEN}", b'{"op": "add"}')
    assert (status, json.loads(body)) == (200, {"ok": True, "account": {"id": "acct-1", "name": "Account 1"}})
    assert calls == [("add", None)]


def test_an_account_op_outside_the_allowlist_never_reaches_the_handler(tmp_path):
    server, calls = accounts_server(tmp_path)
    status, _, _ = server.handle("POST", f"/accounts?token={TOKEN}", b'{"op": "delete"}')
    assert status == 400
    assert calls == []


def test_a_refused_add_says_why(tmp_path):
    server, _ = accounts_server(tmp_path, result=ValueError("no login in Claude Code's config"))
    status, _, body = server.handle("POST", f"/accounts?token={TOKEN}", b'{"op": "add"}')
    assert (status, json.loads(body)) == (409, {"error": "no login in Claude Code's config"})


def test_account_ops_need_the_token(tmp_path):
    server, calls = accounts_server(tmp_path)
    assert server.handle("POST", "/accounts", b'{"op": "add"}')[0] == 403
    assert calls == []


def test_switching_names_the_account_to_switch_to(tmp_path):
    server, calls = accounts_server(tmp_path, result={"id": "acct-2", "name": "home"})
    status, _, _ = server.handle("POST", f"/accounts?token={TOKEN}", b'{"op": "switch", "account_id": "acct-2"}')
    assert status == 200
    assert calls == [("switch", "acct-2")]


def test_a_switch_without_an_account_never_reaches_the_handler(tmp_path):
    server, calls = accounts_server(tmp_path)
    assert server.handle("POST", f"/accounts?token={TOKEN}", b'{"op": "switch"}')[0] == 400
    assert calls == []


def test_a_refused_switch_says_why(tmp_path):
    from accounts import SwitchRefused
    server, _ = accounts_server(tmp_path, result=SwitchRefused("Claude Code is refreshing, try again"))
    status, _, body = server.handle("POST", f"/accounts?token={TOKEN}", b'{"op": "switch", "account_id": "acct-2"}')
    assert (status, json.loads(body)) == (409, {"error": "Claude Code is refreshing, try again"})


def test_renaming_passes_the_account_and_its_nickname(tmp_path):
    server, calls = accounts_server(tmp_path, result={"id": "acct-2", "name": "home"})
    status, _, _ = server.handle("POST", f"/accounts?token={TOKEN}",
                                 b'{"op": "rename", "account_id": "acct-2", "alias": "home"}')
    assert status == 200
    assert calls == [("rename", "acct-2")]


@pytest.mark.parametrize("body", [b'{"op": "rename", "alias": "home"}',
                                  b'{"op": "rename", "account_id": "acct-2"}',
                                  b'{"op": "rename", "account_id": "acct-2", "alias": 7}'])
def test_a_rename_without_an_account_or_a_text_nickname_never_reaches_the_handler(tmp_path, body):
    server, calls = accounts_server(tmp_path)
    assert server.handle("POST", f"/accounts?token={TOKEN}", body)[0] == 400
    assert calls == []


def update_server(tmp_path, result):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, update_fn=lambda check: result)


def test_an_update_that_took_says_so(tmp_path):
    status, _, body = update_server(tmp_path, (True, "")).handle("POST", f"/update?token={TOKEN}", b"")
    assert (status, json.loads(body)) == (200, {"ok": True})


def test_an_update_that_failed_carries_the_text_the_panel_shows(tmp_path):
    server = update_server(tmp_path, (False, "fatal: Not possible to fast-forward, aborting.\n"))
    status, _, body = server.handle("POST", f"/update?token={TOKEN}", b"")
    assert (status, json.loads(body)) == (409, {"error": "fatal: Not possible to fast-forward, aborting.\n"})


def test_an_update_needs_the_token(tmp_path):
    assert update_server(tmp_path, (True, "")).handle("POST", "/update", b"")[0] == 403


def test_a_daemon_without_an_updater_refuses_the_request(tmp_path):
    assert build(tmp_path).handle("POST", f"/update?token={TOKEN}", b"")[0] == 400


def context_server(tmp_path, read):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, context_fn=read)


def test_a_context_read_answers_with_the_breakdown_of_the_session_asked_for(tmp_path):
    asked = []
    breakdown = {"used": 36_600, "window": 1_000_000, "categories": [{"name": "Messages", "tokens": 10}]}
    server = context_server(tmp_path, lambda session_id: asked.append(session_id) or breakdown)
    status, _, body = server.handle("POST", f"/context?token={TOKEN}", b'{"session_id": "abc"}')
    assert (status, json.loads(body), asked) == (200, {"ok": True, "context": breakdown}, ["abc"])


def test_a_refused_context_read_carries_the_reason(tmp_path):
    import context_usage

    def refuse(session_id):
        raise context_usage.Refused("already reading this session's context")
    status, _, body = context_server(tmp_path, refuse).handle(
        "POST", f"/context?token={TOKEN}", b'{"session_id": "abc"}')
    assert (status, json.loads(body)) == (409, {"error": "already reading this session's context"})


@pytest.mark.parametrize("body", [b"not json", b"{}", b'{"session_id": 7}', b'["abc"]'])
def test_a_context_read_without_a_session_never_reaches_the_reader(tmp_path, body):
    asked = []
    server = context_server(tmp_path, asked.append)
    assert server.handle("POST", f"/context?token={TOKEN}", body)[0] == 400
    assert asked == []


def test_a_context_read_needs_the_token(tmp_path):
    assert context_server(tmp_path, lambda session_id: {}).handle("POST", "/context", b'{"session_id": "abc"}')[0] == 403


def statusline_server(tmp_path, install):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, statusline_fn=install)


def test_installing_the_statusline_bridge_says_so(tmp_path):
    calls = []
    server = statusline_server(tmp_path, lambda: calls.append("install") or "cs-statusline")
    status, _, body = server.handle("POST", f"/statusline?token={TOKEN}", b"")
    assert (status, json.loads(body), calls) == (200, {"ok": True}, ["install"])


def test_a_refused_statusline_install_carries_the_reason(tmp_path):
    def refuse():
        raise ValueError("/Users/x/.claude/settings.json is not valid JSON; left unchanged")
    status, _, body = statusline_server(tmp_path, refuse).handle("POST", f"/statusline?token={TOKEN}", b"")
    assert (status, json.loads(body)) == (
        409, {"error": "/Users/x/.claude/settings.json is not valid JSON; left unchanged"})


def test_a_statusline_install_needs_the_token(tmp_path):
    assert statusline_server(tmp_path, lambda: "").handle("POST", "/statusline", b"")[0] == 403


def tab_status_server(tmp_path, hand_over):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, hand_over_fn=hand_over)


def test_handing_the_tab_status_over_says_how_many_hooks_went(tmp_path):
    calls = []
    server = tab_status_server(tmp_path, lambda: calls.append("hand over") or 10)
    status, _, body = server.handle("POST", f"/tab-status?token={TOKEN}", b"")
    assert (status, json.loads(body), calls) == (200, {"ok": True, "removed": 10}, ["hand over"])


def test_a_refused_hand_over_carries_the_reason(tmp_path):
    def refuse():
        raise ValueError("/Users/x/.claude/settings.json is not valid JSON; left unchanged")
    status, _, body = tab_status_server(tmp_path, refuse).handle("POST", f"/tab-status?token={TOKEN}", b"")
    assert (status, json.loads(body)) == (
        409, {"error": "/Users/x/.claude/settings.json is not valid JSON; left unchanged"})


def test_a_hand_over_needs_the_token_and_a_daemon_that_can(tmp_path):
    assert tab_status_server(tmp_path, lambda: 1).handle("POST", "/tab-status", b"")[0] == 403
    status, _, body = statusline_server(tmp_path, lambda: "").handle("POST", f"/tab-status?token={TOKEN}", b"")
    assert (status, json.loads(body)) == (400, {"error": "this daemon cannot hand the tab status over"})


def test_the_bridge_is_offered_only_while_missing_and_not_declined():
    from sidebar import statusline_offer
    assert statusline_offer("missing", {"offer_statusline": True}) is True
    assert statusline_offer("missing", {"offer_statusline": False}) is False
    assert statusline_offer("installed", {"offer_statusline": True}) is False
    # A settings.json that is not JSON cannot be installed into; offering
    # a button that can only refuse would be noise.
    assert statusline_offer("unreadable", {"offer_statusline": True}) is False


def test_a_paint_the_page_failed_is_logged_as_one_clipped_line(tmp_path):
    """A render that throws leaves the panel showing an old frame, and the
    WKWebView console cannot be read; the page posts the error, and the
    daemon log holds it on one line however the stack was broken."""
    page = tmp_path / "page.html"
    page.write_text("<h1>sidebar</h1>")
    logged = []
    sidebar = Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                      action_fn=lambda session_id, verb, text, asker: None, log_fn=logged.append)
    stack = "TypeError: picked is undefined\n    at answerRows (page.html:2563)\n" + "x" * 900
    status, _, _ = sidebar.handle("POST", f"/page-error?token={TOKEN}",
                                  json.dumps({"error": stack}).encode())
    assert status == 200
    assert logged == [("TypeError: picked is undefined | at answerRows (page.html:2563) | " + "x" * 900)[:500]]


@pytest.mark.parametrize("body", [b"not json", b'["a list"]', b'{"error": 7}', b'{}'])
def test_a_malformed_page_error_is_refused_and_not_logged(tmp_path, body):
    page = tmp_path / "page.html"
    page.write_text("<h1>sidebar</h1>")
    logged = []
    sidebar = Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                      action_fn=lambda session_id, verb, text, asker: None, log_fn=logged.append)
    status, _, payload = sidebar.handle("POST", f"/page-error?token={TOKEN}", body)
    assert (status, json.loads(payload), logged) == (400, {"error": "a page error needs an error string"}, [])


def link_server(tmp_path, link):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, link_fn=link)


def test_a_link_route_hands_from_and_to_to_the_bridge(tmp_path):
    seen = []
    server = link_server(tmp_path, lambda source, target: seen.append((source, target)) or {"id": "L"})
    status, _, body = server.handle("POST", f"/link?token={TOKEN}", b'{"from": "p1", "to": "p2"}')
    assert (status, json.loads(body), seen) == (200, {"ok": True, "link": {"id": "L"}}, [("p1", "p2")])


@pytest.mark.parametrize("body", [b"[]", b'{"from": "p1"}', b'{"from": 1, "to": "p2"}', b"not json"])
def test_a_malformed_link_is_refused_400(tmp_path, body):
    server = link_server(tmp_path, lambda s, t: pytest.fail("should not be called"))
    status, _, out = server.handle("POST", f"/link?token={TOKEN}", body)
    assert (status, json.loads(out)) == (400, {"error": "a link needs from and to"})


def test_a_refused_link_is_409_with_the_reason(tmp_path):
    def link(source, target):
        raise links.Refused("“alpha”: it is waiting on you")
    status, _, out = link_server(tmp_path, link).handle("POST", f"/link?token={TOKEN}", b'{"from": "p1", "to": "p2"}')
    assert (status, json.loads(out)) == (409, {"error": "“alpha”: it is waiting on you"})


def test_a_link_without_the_token_is_forbidden(tmp_path):
    status, _, _ = link_server(tmp_path, lambda s, t: {}).handle("POST", "/link?token=wrong", b'{"from": "p1", "to": "p2"}')
    assert status == 403


def test_a_rebuild_registers_the_panel_again(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("x")
    rebuilds = []
    server = Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                     action_fn=lambda *a: None, rebuild_fn=lambda: rebuilds.append("again"))
    status, _, body = server.handle("POST", f"/rebuild?token={TOKEN}", b"")
    assert (status, json.loads(body), rebuilds) == (200, {"ok": True}, ["again"])


def test_a_daemon_with_no_panel_to_rebuild_says_so(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("x")
    server = Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                     action_fn=lambda *a: None)
    status, _, body = server.handle("POST", f"/rebuild?token={TOKEN}", b"")
    assert (status, json.loads(body)) == (400, {"error": "this daemon cannot rebuild the panel"})


def github_server(tmp_path, open_page):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, github_fn=lambda page, check: open_page(page))


@pytest.mark.parametrize("page", ["releases", "repository"])
def test_opening_a_github_page_says_so(tmp_path, page):
    calls = []
    server = github_server(tmp_path, calls.append)
    status, _, body = server.handle("POST", f"/github?token={TOKEN}", json.dumps({"page": page}).encode())
    assert (status, json.loads(body), calls) == (200, {"ok": True}, [page])


@pytest.mark.parametrize("body", [b"not json", b"{}", b'{"page": "issues"}', b'{"page": 7}', b'["releases"]'])
def test_a_github_page_the_daemon_does_not_know_never_reaches_the_opener(tmp_path, body):
    calls = []
    assert github_server(tmp_path, calls.append).handle("POST", f"/github?token={TOKEN}", body)[0] == 400
    assert calls == []


def test_a_refused_github_page_carries_the_reason(tmp_path):
    import update

    def refuse(page):
        raise update.Refused("this checkout's origin is not on GitHub, so it has no releases page")
    status, _, body = github_server(tmp_path, refuse).handle(
        "POST", f"/github?token={TOKEN}", b'{"page": "releases"}')
    assert (status, json.loads(body)) == (
        409, {"error": "this checkout's origin is not on GitHub, so it has no releases page"})


def test_opening_a_github_page_needs_the_token(tmp_path):
    calls = []
    assert github_server(tmp_path, calls.append).handle("POST", "/github", b'{"page": "releases"}')[0] == 403
    assert calls == []


def test_a_daemon_without_a_github_opener_refuses_the_request(tmp_path):
    assert build(tmp_path).handle("POST", f"/github?token={TOKEN}", b'{"page": "releases"}')[0] == 400


def untie_server(tmp_path, untie):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, untie_fn=untie)


def test_an_untie_route_hands_the_pane_to_the_bridge(tmp_path):
    seen = []
    status, _, body = untie_server(tmp_path, seen.append).handle("POST", f"/untie?token={TOKEN}", b'{"pane": "p1"}')
    assert (status, json.loads(body), seen) == (200, {"ok": True}, ["p1"])


@pytest.mark.parametrize("body", [b"[]", b"{}", b'{"pane": 1}', b"not json"])
def test_a_malformed_untie_is_refused_400(tmp_path, body):
    status, _, out = untie_server(tmp_path, lambda p: pytest.fail("not called")).handle(
        "POST", f"/untie?token={TOKEN}", body)
    assert (status, json.loads(out)) == (400, {"error": "an untie needs a pane"})


def test_an_untie_of_a_card_not_linked_is_409(tmp_path):
    def untie(pane):
        raise links.Refused("that card is not linked")
    status, _, out = untie_server(tmp_path, untie).handle("POST", f"/untie?token={TOKEN}", b'{"pane": "p1"}')
    assert (status, json.loads(out)) == (409, {"error": "that card is not linked"})


def test_an_untie_without_the_token_is_forbidden(tmp_path):
    status, _, _ = untie_server(tmp_path, lambda p: None).handle("POST", "/untie?token=wrong", b'{"pane": "p1"}')
    assert status == 403


def review_server(tmp_path, review):
    page = tmp_path / "page.html"
    page.write_text("x")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda *a: None, review_fn=review)


def test_a_review_route_hands_the_pane_to_the_bridge(tmp_path):
    seen = []
    status, _, body = review_server(tmp_path, seen.append).handle("POST", f"/review?token={TOKEN}", b'{"pane": "p1"}')
    assert (status, json.loads(body), seen) == (200, {"ok": True}, ["p1"])


@pytest.mark.parametrize("body", [b"[]", b"{}", b'{"pane": 1}', b"not json"])
def test_a_malformed_review_is_refused_400(tmp_path, body):
    status, _, out = review_server(tmp_path, lambda p: pytest.fail("not called")).handle(
        "POST", f"/review?token={TOKEN}", body)
    assert (status, json.loads(out)) == (400, {"error": "a review needs a pane"})


def test_a_review_the_partners_refuse_is_409_with_the_reason(tmp_path):
    def review(pane):
        raise links.Refused("“alpha” is working: ask for a review once its turn ends")
    status, _, out = review_server(tmp_path, review).handle("POST", f"/review?token={TOKEN}", b'{"pane": "p1"}')
    assert (status, json.loads(out)) == (409, {"error": "“alpha” is working: ask for a review once its turn ends"})


def test_a_review_without_the_token_is_forbidden(tmp_path):
    seen = []
    status, _, _ = review_server(tmp_path, seen.append).handle("POST", "/review?token=wrong", b'{"pane": "p1"}')
    assert (status, seen) == (403, [])


# History's Sessions tab: GET /past lists what the daemon read, POST /reopen asks it
# to open one row again in a new tab. The row is named by what the list
# said, and the daemon checks it against its own last reading, never the
# page's copy.
def _past(tmp_path, reopened, refusal=None):
    page = tmp_path / "page.html"
    page.write_text("<h1>sidebar</h1>")

    def reopen(kind, path, conversation, asker):
        if refusal:
            raise ValueError(refusal)
        reopened.append((kind, path, conversation))

    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda session_id, verb, text, asker: None,
                   past_fn=lambda: [{"kind": "cs", "name": "demo", "path": "/Users/x/s/demo", "conversation": None,
                                     "title": None, "at": 1}],
                   reopen_fn=reopen)


def test_past_lists_what_the_daemon_read(tmp_path):
    status, _, body = _past(tmp_path, []).handle("GET", f"/past?token={TOKEN}", b"")
    assert status == 200
    assert json.loads(body) == {"rows": [{"kind": "cs", "name": "demo", "path": "/Users/x/s/demo",
                                          "conversation": None, "title": None, "at": 1}]}


def test_reopen_dispatches_a_cs_session_and_a_claude_conversation(tmp_path):
    reopened = []
    sidebar = _past(tmp_path, reopened)
    assert sidebar.handle("POST", f"/reopen?token={TOKEN}", json.dumps(
        {"kind": "cs", "path": "/Users/x/s/demo"}).encode())[0] == 200
    assert sidebar.handle("POST", f"/reopen?token={TOKEN}", json.dumps(
        {"kind": "claude", "path": "/Users/x/w/repo",
         "conversation": "11111111-1111-4111-8111-111111111111"}).encode())[0] == 200
    assert reopened == [("cs", "/Users/x/s/demo", None),
                        ("claude", "/Users/x/w/repo", "11111111-1111-4111-8111-111111111111")]


@pytest.mark.parametrize("body", [
    {"kind": "omp", "path": "/Users/x"},
    {"kind": "claude", "path": "/Users/x", "conversation": "not-a-uuid; rm -rf ~"},
    {"kind": "claude", "path": 7},
    {"kind": "cs"},
])
def test_a_reopen_whose_parts_are_not_what_the_list_gives_is_refused(tmp_path, body):
    reopened = []
    status, _, payload = _past(tmp_path, reopened).handle("POST", f"/reopen?token={TOKEN}", json.dumps(body).encode())
    assert status == 400 and json.loads(payload) == {"error": "unknown row"}
    assert reopened == []


def test_a_reopen_the_daemon_refuses_says_why(tmp_path):
    status, _, payload = _past(tmp_path, [], refusal="not in the last reading").handle(
        "POST", f"/reopen?token={TOKEN}", json.dumps({"kind": "cs", "path": "/Users/x/s/demo"}).encode())
    assert status == 409 and json.loads(payload) == {"error": "not in the last reading"}


# A card's ports: POST /stop-port asks the daemon to SIGTERM one listener's
# holder, POST /open-port to open its page in the browser. A listener is named
# by its pid, port and start, and the daemon checks them against its own
# reading and the process table, never the page's copy.
def _ports(tmp_path, acted, refusal=None):
    page = tmp_path / "page.html"
    page.write_text("<h1>sidebar</h1>")

    def act(verb):
        def run(pid, port, started_at, _asker):
            if refusal:
                raise ports.Refused(refusal)
            acted.append((verb, pid, port, started_at))
        return run

    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda session_id, verb, text: None, stop_port_fn=act("stop"), open_port_fn=act("open"))


@pytest.mark.parametrize("path, verb", [("/stop-port", "stop"), ("/open-port", "open")])
def test_a_port_act_hands_the_daemon_the_listeners_pid_port_and_start(tmp_path, path, verb):
    acted = []
    status, _, body = _ports(tmp_path, acted).handle("POST", f"{path}?token={TOKEN}", json.dumps(
        {"pid": 4100, "port": 5173, "started_at": 1789646400}).encode())
    assert (status, json.loads(body), acted) == (200, {"ok": True}, [(verb, 4100, 5173, 1789646400)])


def test_the_ports_are_no_reading_on_request_any_more(tmp_path):
    """They ride each frame on their card; a GET of the old path is the page like any other."""
    status, content_type, body = _ports(tmp_path, []).handle("GET", f"/ports?token={TOKEN}", b"")
    assert (status, content_type, body) == (200, "text/html; charset=utf-8", b"<h1>sidebar</h1>")


@pytest.mark.parametrize("path", ["/stop-port", "/open-port"])
@pytest.mark.parametrize("body", [
    {"pid": True, "port": 5173, "started_at": 1789646400},
    {"pid": "4100", "port": 5173, "started_at": 1789646400},
    {"pid": 1, "port": 5173, "started_at": 1789646400},
    {"pid": 0, "port": 5173, "started_at": 1789646400},
    {"pid": -1, "port": 5173, "started_at": 1789646400},
    {"pid": 4100, "port": 0, "started_at": 1789646400},
    {"pid": 4100, "port": 65536, "started_at": 1789646400},
    {"pid": 4100, "port": 5173.0, "started_at": 1789646400},
    {"pid": 4100, "port": "5173/../x", "started_at": 1789646400},
    {"pid": 4100, "port": 5173, "started_at": False},
    {"pid": 4100, "port": 5173, "started_at": None},
    {"pid": 4100, "port": 5173},
    [4100, 5173, 1789646400],
])
def test_a_port_act_whose_parts_are_not_what_the_card_gives_is_refused(tmp_path, path, body):
    acted = []
    status, _, payload = _ports(tmp_path, acted).handle("POST", f"{path}?token={TOKEN}", json.dumps(body).encode())
    assert (status, json.loads(payload), acted) == (400, {"error": "unknown listener"}, [])


@pytest.mark.parametrize("path", ["/stop-port", "/open-port"])
def test_a_port_act_the_daemon_refuses_says_why(tmp_path, path):
    status, _, payload = _ports(tmp_path, [], refusal="not in the last reading").handle(
        "POST", f"{path}?token={TOKEN}", json.dumps({"pid": 4100, "port": 5173, "started_at": 1789646400}).encode())
    assert (status, json.loads(payload)) == (409, {"error": "not in the last reading"})


# The activity report: GET /activity?days=N asks the daemon for the last N days, one
# to a month, and a week when the page names none.
def _activity(tmp_path, asked):
    page = tmp_path / "page.html"
    page.write_text("<h1>sidebar</h1>")
    return Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                   action_fn=lambda session_id, verb, text: None,
                   activity_fn=lambda days: asked.append(days) or {"generated_at": 1, "days": []})


@pytest.mark.parametrize("query, days", [("", 7), ("&days=3", 3), ("&days=30", 30), ("&days=31", 30),
                                         ("&days=400", 30), ("&days=0", 1), ("&days=-4", 1)])
def test_activity_reads_the_days_the_page_names_within_one_to_a_month(tmp_path, query, days):
    asked = []
    status, content_type, body = _activity(tmp_path, asked).handle("GET", f"/activity?token={TOKEN}{query}", b"")
    assert (status, content_type, json.loads(body)) == (200, "application/json", {"generated_at": 1, "days": []})
    assert asked == [days]


@pytest.mark.parametrize("query", ["&days=abc", "&days=2.5", "&days=%D9%A3", "&days=7;rm"])
def test_activity_for_days_that_are_not_a_whole_number_is_refused(tmp_path, query):
    asked = []
    status, _, body = _activity(tmp_path, asked).handle("GET", f"/activity?token={TOKEN}{query}", b"")
    assert (status, json.loads(body)) == (400, {"error": "days must be a whole number"})
    assert asked == []


def test_activity_without_the_token_is_forbidden(tmp_path):
    asked = []
    status, _, _ = _activity(tmp_path, asked).handle("GET", "/activity?token=wrong&days=3", b"")
    assert (status, asked) == (403, [])
