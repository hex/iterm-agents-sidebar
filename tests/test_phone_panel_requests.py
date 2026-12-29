# ABOUTME: Binds the phone app's panel requests to page.html and the daemon: each request the app's Swift tests write
# ABOUTME: carries the keys the page sends, is admitted and routed by the daemon, and its answer is written for Swift.
import asyncio
import datetime
import inspect
import json
import os
import re
from pathlib import Path

import pytest

import accounts
import activity
import past
import phone
import phone_pairing
import phone_ports
import sidebar
import taskmaster
import taskmaster_duty
from http_wire import status_line
from page_source import function
from test_phone_pairing import access_at, confirmed_phone

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "page.html").read_text()
FIXTURES = ROOT / "phone-app" / "Tests" / "Fixtures"
#: Written by phone-app/Tests/PhonePairingTests/PanelRequestFixtureTests.swift; WRITE_PANEL_REQUESTS=1 swift test
#: writes them afresh.
REQUESTS = FIXTURES / "panel-requests"
#: Written here, and read by the same Swift tests through each request's read(); WRITE_PANEL_ANSWERS=1 writes them.
ANSWERS = FIXTURES / "panel-answers"
REFUSALS = FIXTURES / "panel-refusals.json"
#: The routes the daemon answers from a worker thread and how long the gateway waits for a forwarded request's answer,
#: which the app's reply limits follow.
REPLY_LIMITS = FIXTURES / "panel-reply-limits.json"
WRITING = os.environ.get("WRITE_PANEL_ANSWERS") == "1"
SESSION = "w0t0p0:SESSION"
SNAPSHOT = {"groups": [{"name": "AGENTS", "rows": [{"session_id": SESSION, "state": "working"}]}]}
#: The moment the daemon reads History and activity at, so their rows and days are the same on every run.
REPORTED_AT = 1789646400
#: Where the History rows' folders read, in place of the test's own temporary folder, so the answer is the same on
#: every run and the app's reopen fixtures can name its rows.
HISTORY_ROOT = "/tmp"
#: Pairing stays on the Mac. The folder list changes through /taskmaster alone.
MAC_ONLY = {"phone_access", "phone_networks", "taskmaster_left"}


def listener(element, event):
    """The text of page.html's `document.getElementById(element).addEventListener(event, ...)` handler."""
    start = PAGE.index(f'document.getElementById("{element}").addEventListener("{event}"')
    return PAGE[start:PAGE.index("\n});\n", start)]


def stringified(source):
    """The keys of each object literal `source` hands JSON.stringify, in order: `{a, b: c}` gives ["a", "b"]."""
    return [[key for key, _ in fields] for fields in stringified_fields(source)]


def stringified_fields(source):
    """Each object literal `source` hands JSON.stringify as (key, the code of its value), in order: `{a, b: "c"}`
    gives [("a", "a"), ("b", '"c"')]."""
    found = []
    for opening in re.finditer(r"JSON\.stringify\(\s*\{", source):
        depth, at = 1, opening.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(source[at], 0)
            at += 1
        parts, depth, part = [], 0, ""
        for character in source[opening.end():at - 1]:
            depth += 1 if character in "([{" else -1 if character in ")]}" else 0
            if character == "," and depth == 0:
                parts.append(part)
                part = ""
            else:
                part += character
        parts.append(part)
        found.append([(part.split(":", 1)[0].strip(), part.split(":", 1)[-1].strip()) for part in parts if part.strip()])
    return found


def literals(fields):
    """The fields whose value is a string literal, with its text: the values the page itself writes."""
    return {key: value[1:-1] for key, value in fields if re.fullmatch(r'"[^"\\]*"', value)}


#: The text of the page's code for each request: the function or handler that sends it.
SOURCES = {
    "readTaskmasterWeek": function(PAGE, "readTaskmasterWeek"), "postTaskmaster": function(PAGE, "postTaskmaster"),
    "refusalLine": function(PAGE, "refusalLine"),
    "act": function(PAGE, "act"), "prompt": function(PAGE, "prompt"), "answerRows": function(PAGE, "answerRows"),
    "tickRows": function(PAGE, "tickRows"), "gateRows": function(PAGE, "gateRows"),
    "addAccount": function(PAGE, "addAccount"), "switchButton": function(PAGE, "switchButton"),
    "renameAccount": function(PAGE, "renameAccount"), "reload": listener("reload", "click"),
    "readContext": function(PAGE, "readContext"), "readPast": function(PAGE, "readPast"),
    "reopenPast": function(PAGE, "reopenPast"), "readActivity": function(PAGE, "readActivity"),
    "sendPortAct": function(PAGE, "sendPortAct"), "postLink": function(PAGE, "postLink"),
    "postUntie": function(PAGE, "postUntie"), "postReview": function(PAGE, "postReview"),
    "openGithub": function(PAGE, "openGithub"), "render": function(PAGE, "render"),
    "takeRelease": function(PAGE, "takeRelease"), "takeOffer": function(PAGE, "takeOffer"),
    "dismissOffer": function(PAGE, "dismissOffer"),
    "rebuild": listener("reload", "contextmenu"), "push": function(PAGE, "push"),
}
#: Fixture -> (method, path, the page code that sends it, the keys of its body the page leaves undefined there, which
#: JSON.stringify leaves out). A settings save's keys are the change the page pushes; the schema test checks those.
SENT = {
    # act(row.session_id, verb) passes no text.
    "action-focus": ("POST", "/action", "act", {"text"}),
    "action-close": ("POST", "/action", "act", {"text"}),
    "action-resume": ("POST", "/action", "act", {"text"}),
    "action-send": ("POST", "/action", "act", set()),
    "action-stash": ("POST", "/action", "refusalLine", set()),
    "action-prompt": ("POST", "/action", "prompt", set()),
    "action-answer-pick": ("POST", "/action", "act", set()),
    "action-answer-set-step": ("POST", "/action", "act", set()),
    "action-answer-ticks": ("POST", "/action", "act", set()),
    "action-answer-submit": ("POST", "/action", "act", set()),
    "action-answer-gate": ("POST", "/action", "act", set()),
    "taskmaster-week": ("GET", "/taskmaster", "readTaskmasterWeek", set()),
    "taskmaster-leave": ("POST", "/taskmaster", "postTaskmaster", set()),
    "taskmaster-go-back": ("POST", "/taskmaster", "postTaskmaster", set()),
    "settings-read": ("GET", "/settings", "push", set()),
    "settings-save-one": ("POST", "/settings", "push", set()),
    "settings-save-hand-order": ("POST", "/settings", "push", set()),
    "settings-save-every-key": ("POST", "/settings", "push", set()),
    "accounts-add": ("POST", "/accounts", "addAccount", set()),
    "accounts-switch": ("POST", "/accounts", "switchButton", set()),
    "accounts-rename": ("POST", "/accounts", "renameAccount", set()),
    "accounts-read": ("POST", "/accounts", "reload", set()),
    "update": ("POST", "/update", "takeRelease", set()),
    "statusline": ("POST", "/statusline", "takeOffer", set()),
    "tab-status": ("POST", "/tab-status", "takeOffer", set()),
    "restore-windows": ("POST", "/closed-windows/restore", "takeOffer", set()),
    "dismiss-windows": ("POST", "/closed-windows/dismiss", "dismissOffer", set()),
    "rebuild": ("POST", "/rebuild", "rebuild", set()),
    "context": ("POST", "/context", "readContext", set()),
    "past": ("GET", "/past", "readPast", set()),
    "activity": ("GET", "/activity?days=7", "readActivity", set()),
    "reopen-cs": ("POST", "/reopen", "reopenPast", set()),
    "reopen-claude": ("POST", "/reopen", "reopenPast", set()),
    "stop-port": ("POST", "/stop-port", "sendPortAct", set()),
    "open-port": ("POST", "/open-port", "sendPortAct", set()),
    "link": ("POST", "/link", "postLink", set()),
    "untie": ("POST", "/untie", "postUntie", set()),
    "review": ("POST", "/review", "postReview", set()),
    "github": ("POST", "/github", "openGithub", set()),
    "page-error": ("POST", "/page-error", "render", set()),
}
#: An answer's text, by fixture: the page code that writes it and the keys it leaves undefined there.
ANSWER_TEXT = {
    # A lone question's step is undefined.
    "action-answer-pick": ("answerRows", {"step"}),
    "action-answer-set-step": ("answerRows", set()),
    "action-answer-ticks": ("tickRows", set()),
    "action-answer-submit": ("answerRows", set()),
    "action-answer-gate": ("gateRows", set()),
}
#: For each answer fixture: the question standing on the card, how many of its steps the card has typed, and the keys
#: sidebar.answer_keys types for the fixture's answer, worked out by hand from Claude Code's picker: Left to a set's
#: first question, Right to its step, a digit per option, Tab after a multi-select's ticks, 1 for Submit, 1 for Yes.
QUESTION = "Which one?"
PICK_ONE = {"question": QUESTION, "options": ["a", "b", "c"]}
PICK_ANY = {"question": "Which ones?", "options": ["a", "b", "c"], "multi": True}
A_SET = {"question": QUESTION, "options": ["a", "b", "c"], "set": [PICK_ONE, PICK_ANY]}
TYPED = {
    "action-answer-pick": ({"question": QUESTION, "options": ["a", "b"]}, None, ["2"]),
    "action-answer-set-step": (A_SET, None, ["\x1b[D", "\x1b[D", "1"]),
    "action-answer-ticks": (A_SET, 1, ["\x1b[D", "\x1b[D", "\x1b[C", "1", "3", "\t"]),
    "action-answer-submit": (A_SET, 2, ["\x1b[C", "\x1b[C", "1"]),
    "action-answer-gate": ({"id": "toolu_01", "tool": "Bash"}, None, ["1"]),
}
#: The panel port's refusals of a request the app never sends: /live's own, and the pairing port's.
NOT_THE_APPS = {(400, "not a WebSocket request"), (409, "this phone already has a live stream")}


def offer_entry(endpoint):
    """The page's one OFFERS entry that posts to `endpoint`, as text."""
    offers = PAGE[PAGE.index("const OFFERS = ["):]
    offers = offers[:offers.index("\n];")]
    entries = [entry for entry in offers.split("\n  {box: ")[1:] if f'endpoint: "{endpoint}"' in entry]
    assert len(entries) == 1, f"{len(entries)} OFFERS entries post to {endpoint}"
    return entries[0]


def fixture(name):
    """-> (method, target, the head as the panel port reads it, the body)."""
    raw = (REQUESTS / f"{name}.http").read_bytes()
    head, _, body = raw.partition(b"\r\n\r\n")
    method, target, _ = head.split(b"\r\n", 1)[0].decode("ascii").split(" ")
    return method, target, head, body


class Written:
    """A connection's writer that keeps what the gateway writes to it."""

    def __init__(self):
        self.bytes = b""

    def write(self, data):
        self.bytes += data

    async def drain(self):
        pass


async def relayed(status, content_type, body):
    """The daemon's answer as the gateway relays it to the phone, written by the gateway's own _reply."""
    writer = Written()
    await phone_ports.PhonePorts._reply(None, writer, status, body, content_type)
    return writer.bytes


def history(folder):
    """The daemon's History reading: past.rows of two transcripts, a cs session's written at REPORTED_AT and another
    folder's conversation written at 1789640000, under `folder`, which reads as HISTORY_ROOT."""
    root = Path(os.path.realpath(folder))
    session, elsewhere, projects = root / "project", root / "work" / "project", root / "projects"
    (session / ".cs").mkdir(parents=True)
    elsewhere.mkdir(parents=True)
    for cwd, conversation, at in ((session, "0c4d1e2f-0000-4000-8000-000000000002", REPORTED_AT),
                                  (elsewhere, "0c4d1e2f-0000-4000-8000-000000000001", 1789640000)):
        transcript = projects / str(cwd).replace("/", "-") / f"{conversation}.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text(json.dumps({"type": "user", "cwd": str(cwd),
                                          "message": {"role": "user", "content": "Fix the build"}}) + "\n")
        os.utime(transcript, (at, at))

    def read():
        rows = past.rows(str(projects), REPORTED_AT, set(), set())
        assert all(row["path"].startswith(f"{root}/") for row in rows), rows
        return [{**row, "path": HISTORY_ROOT + row["path"].removeprefix(str(root))} for row in rows]
    return str(root), read


class AccountOps:
    """The account ops as the daemon's meters answer them, on a store in `folder` holding acct-2. A read is
    read_now on meters with no stored account, so it reads no Keychain item; a rename is rename on the store; add and
    switch answer with rename's account, as their own producers reach the Keychain (no_keychain_or_network)."""

    def __init__(self, folder):
        folder.mkdir()
        accounts.save_store(str(folder / "accounts.json"), [{"id": "acct-2", "accountUuid": "uuid-2"}])
        self.stored = accounts.AccountMeters(str(folder / "accounts.json"), "unused-service",
                                             ("unused-service", "live"), str(folder / "claude.json"))
        self.none = accounts.AccountMeters(str(folder / "none.json"), "unused-service", ("unused-service", "live"),
                                           str(folder / "claude.json"))

    def __call__(self, op, request, check):
        if op == "read":
            return self.none.read_now(REPORTED_AT, check)
        if op == "rename":
            return self.stored.rename(request["account_id"], request["alias"])
        return self.stored.rename("acct-2", "work")


@pytest.fixture(autouse=True)
def no_keychain_or_network(monkeypatch):
    """The account ops here run on files alone: a Keychain item or a network read fails the test."""
    def reached(*args, **kwargs):
        raise AssertionError(f"an account op reached the Keychain or the network: {args}")
    for name in ("_run_security", "request_usage", "request_refresh"):
        monkeypatch.setattr(accounts, name, reached)


def finished(result):
    """An action dispatched and already ended with `result`, as the daemon's own dispatch hands /action one: an
    answer's route reads its result as why the keys were not all typed."""
    future = asyncio.get_running_loop().create_future()
    future.set_result(result)
    return future


def written(path, data):
    """Writes `data` to `path` under WRITE_PANEL_ANSWERS=1; else checks the committed file holds it."""
    if WRITING:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    assert path.read_bytes() == data, f"{path.name} differs: WRITE_PANEL_ANSWERS=1 writes it afresh"


class ReportDuty(taskmaster_duty.Duty):
    """The real activity reading at the fixture's date, with the same stable paths as History."""

    def activity(self, now):
        week = super().activity(REPORTED_AT)
        for session in week["sessions"]:
            if session["folder"] is not None:
                assert session["folder"] == self.folder(SESSION)
                session["folder"] = HISTORY_ROOT + "/project"
        return week


def taskmaster_report(folder):
    project = str(folder / "history/project")
    duty = ReportDuty(record=folder / "decisions", hook_state=folder / "hooks", links_root=folder / "links",
                      settings=lambda: {}, away=lambda: False, standing=lambda pane: None,
                      act=None, changed=lambda: None, show=lambda said: None, log=lambda line: None)
    duty.cards = {SESSION: {"session_id": SESSION, "conversation": "work", "path": project}}
    snapshot = taskmaster.Snapshot("refs/agents-sidebar/taskmaster/sample", "abc", project, "topic", "def", "main", "123")
    chosen = [{"question": "Which approach?", "option": "Small", "sure": 86,
               "effect": "undoable", "reason": "It fits."}]
    duty.record.append(taskmaster.Entry("five", REPORTED_AT - 4.5, "closed", "left", [{"question": "Where?"}],
                                        None, "gone", "Session closed."))
    duty.record.append(taskmaster.Entry("four", REPORTED_AT - 3.5, "work", "typing", chosen, snapshot))
    duty.record.append(taskmaster.Entry("three", REPORTED_AT - 2.5, "work", "left",
                                        [{"question": "Which file?"}, {"question": "Which folder?"}],
                                        None, "set", "Several questions."))
    duty.record.append(taskmaster.Entry("two", REPORTED_AT - 1.5, "work", "left",
                                        [{"question": "Share it?", "option": "Push"}], None, "word", "Owner only."))
    allowed = [chosen[0] | {"effect": "owner", "rule": "You may push feature branches."}]
    duty.record.append(taskmaster.Entry("one", REPORTED_AT - 0.5, "work", "answered", allowed, snapshot))
    with duty.record.path.open("ab") as stream:
        stream.write(b'{"id":\n')
    return duty


class Recorder:
    """A daemon whose every effect records its call and answers as the real one does when it acts."""

    def __init__(self, folder, monkeypatch):
        self.calls = []
        self.settings = folder / "settings.json"
        logs = folder / "logs"
        logs.mkdir()
        sessions, read_history = history(folder / "history")
        monkeypatch.setattr(past, "SESSIONS_ROOT", sessions)
        self.app = sidebar.Sidebar(
            "panel-token-placeholder", folder / "page.html", lambda: SNAPSHOT,
            self.recorded("/action", lambda *args: finished(None)),
            settings_path=self.settings, accounts_fn=self.recorded("/accounts", AccountOps(folder / "accounts")),
            update_fn=self.effect("/update", (True, "")), statusline_fn=self.effect("/statusline"),
            hand_over_fn=self.effect("/tab-status", 3), context_fn=self.effect("/context", {"rows": []}),
            link_fn=self.effect("/link", {"partnership": {"id": "p"}}), github_fn=self.effect("/github"),
            untie_fn=self.effect("/untie"), review_fn=self.effect("/review"), reopen_fn=self.effect("/reopen"),
            stop_port_fn=self.effect("/stop-port"), open_port_fn=self.effect("/open-port"),
            restore_fn=self.effect("/closed-windows/restore", {
                "windows": 1, "window_ids": ["window-0"], "panes": 3, "resumed": 1,
                "shells": [{"path": "/tmp/project", "reason": "typing refused"},
                           {"path": None, "reason": "no shell prompt after 10 s"}],
                "stopped": "phone access changed"}),
            dismiss_fn=self.effect("/closed-windows/dismiss"),
            rebuild_fn=self.effect("/rebuild"), log_fn=self.effect("/page-error"), past_fn=read_history,
            # The report itself, of folders with no logs, at one moment.
            activity_fn=lambda days: activity.report(logs, logs, days, REPORTED_AT, {}, datetime.timezone.utc))

    def effect(self, path, result=None):
        return self.recorded(path, lambda *args: result)

    def recorded(self, path, producer):
        """`producer`, its call recorded."""
        def recorded(*args):
            # An admission check stands for the phone that asked, not for the request's bytes: recorded by type.
            self.calls.append((path, *(type(arg).__name__ if isinstance(arg, sidebar.AdmissionCheck) else arg
                                       for arg in args)))
            return producer(*args)
        return recorded

    def route(self, method, target, body, asker):
        return self.app.route(method, target, body, asker)


def test_every_fixture_the_app_writes_is_a_request_the_page_sends():
    assert sorted(path.stem for path in REQUESTS.glob("*.http")) == sorted(SENT)


def test_the_fixtures_name_every_route_the_phone_may_use_but_its_live_stream():
    assert {(method, target.split("?")[0]) for method, target, _, _ in SENT.values()} == {
        route for route, kind in phone.ROUTES.items() if kind is not phone.RouteKind.LIVE}


def test_the_fixtures_name_every_verb_and_account_op_the_daemon_takes():
    verbs = {json.loads(fixture(name)[3])["verb"] for name in SENT if name.startswith("action-")}
    ops = {json.loads(fixture(name)[3])["op"] for name in SENT if name.startswith("accounts-")}
    assert (verbs, ops) == (set(sidebar.VERBS), set(sidebar.ACCOUNT_OPS))


@pytest.mark.parametrize("name", sorted(SENT))
def test_each_request_carries_the_keys_and_target_the_page_sends(name):
    method, path, source, undefined = SENT[name]
    sent_method, target, _, body = fixture(name)
    assert (sent_method, target) == (method, path)
    code = SOURCES[source]
    # The page's own target, its token aside.
    page_targets = [re.sub(r"[?&]token=\$\{encodeURIComponent\(TOKEN\)\}", "", found)
                    for found in re.findall(r"fetch\(`([^`]+)`", code)]
    if source in ("takeOffer", "dismissOffer"):
        dismiss = source == "dismissOffer"
        entry = offer_entry("/closed-windows/restore" if dismiss else path)
        assert page_targets == (["${offer.dismiss}"] if dismiss else ["${offer.endpoint}"])
        if dismiss:
            assert f'dismiss: "{path}"' in entry
        if "names:" in entry:
            assert "JSON.stringify(named)" in code
            assert "{offer: snapshot.closed_windows.offer}" in entry
            assert json.loads(body) == {"offer": "a" * 64}
        else:
            assert body == b""
        return
    elif source == "sendPortAct":
        assert page_targets == ["${path}"] and f'sendPortAct("{path}"' in PAGE
    else:
        assert path in page_targets
    if method == "GET" or source in ("takeRelease", "rebuild"):
        assert body == b""
        assert "JSON.stringify" not in code or source == "push"
        return
    if source == "push":
        # The change itself is the body; the schema test checks its keys and values.
        change = re.search(r"\bpush\((\w+)\)", code).group(1)
        assert f"body: JSON.stringify({change})" in code
        return
    fields = stringified_fields(code)[0]
    if source == "postTaskmaster":
        assert fields == [("...act", "...act"), ("session", "sessionId")]
        op = {"taskmaster-leave": "leave", "taskmaster-go-back": "go_back"}[name]
        site = PAGE if op == "leave" else function(PAGE, "goBack")
        literal, = re.findall(rf'postTaskmaster\([^,]+,\s*(\{{op: "{op}"[^}}]*\}})', site)
        fields = stringified_fields(f"JSON.stringify({literal})")[0] + fields[1:]
    sent = json.loads(body)
    assert sorted(sent) == sorted({key for key, _ in fields} - undefined)
    assert {key: sent[key] for key in literals(fields)} == literals(fields)
    if source == "act":
        # act(sessionId, verb, text): the verb is each call site's.
        assert re.search(rf'\bact\((?:[^()]|\([^()]*\))*?,\s*"{sent["verb"]}"', PAGE), sent["verb"]
    if name in ANSWER_TEXT:
        answering, left_out = ANSWER_TEXT[name]
        text_fields = stringified_fields(SOURCES[answering])[0]
        text = json.loads(sent["text"])
        assert sorted(text) == sorted({key for key, _ in text_fields} - left_out)
        assert {key: text[key] for key in literals(text_fields)} == literals(text_fields)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(SENT))
async def test_the_daemon_admits_and_routes_each_request_and_its_answer_is_written_for_the_app(
        tmp_path, monkeypatch, name):
    method, target, head, body = fixture(name)
    async with access_at(tmp_path, monkeypatch) as env:
        await confirmed_phone(env)
        pairing = env.access.pairings()[-1]
        admitted = phone.admit_request(phone.Port.PANEL, head, phone.Peer(pairing))
        assert admitted == phone.Admitted(phone.RouteKind.ACTION if method == "POST" else phone.RouteKind.DATA, pairing)
        assert f"Content-Length: {len(body)}".encode() in head.split(b"\r\n")
        asker = phone_pairing.FromPhone(env.access, pairing.pairing_id, env.access.generation)
        (tmp_path / "daemon").mkdir()
        recorder = Recorder(tmp_path / "daemon", monkeypatch)
        if target == "/taskmaster":
            recorder.app.duty = taskmaster_report(tmp_path / "daemon")
        reply = recorder.route(method, target, body, asker)
        # As Server.answer reads it: an answer's reply comes once its keys are typed.
        status, content_type, answer = await reply if asyncio.iscoroutine(reply) else reply
        assert (status, content_type) == (200, "application/json"), answer
        # Each action reached its effect, or saved its settings.
        assert recorder.calls != [] or recorder.settings.exists() or method == "GET"
        written(ANSWERS / f"{name}.http", await relayed(status, content_type, answer))


@pytest.mark.parametrize("name", sorted(TYPED))
def test_each_answer_the_app_sends_types_the_keys_its_question_takes(name):
    standing, typed, keys = TYPED[name]
    answered = None if typed is None else {**standing, "typed": typed}
    assert sidebar.answer_keys(json.loads(fixture(name)[3])["text"], standing, answered) == keys


def test_every_answer_the_app_sends_is_typed():
    assert sorted(TYPED) == sorted(ANSWER_TEXT)


def test_the_submit_step_the_app_sends_is_the_one_the_page_draws_for_a_sets_submit():
    steps = re.findall(r'step: "(\w+)"', function(PAGE, "cardQuestion"))
    assert steps == [json.loads(json.loads(fixture("action-answer-submit")[3])["text"])["step"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("code, reason", [
    ("nothing_to_stash", "no unsent text or photos confirmed in the prompt"),
    ("stash_held", "your earlier stash comes back after your next message"),
    ("not_claude", "only Claude Code can stash a draft"),
])
async def test_stash_refusals_are_written_for_the_app(tmp_path, monkeypatch, code, reason):
    app = Recorder(tmp_path, monkeypatch).app
    app.action_fn = lambda *args: finished(sidebar.AnswerRefused(code, reason))
    method, target, _, body = fixture("action-stash")
    status, content_type, answer = await app.route(method, target, body, sidebar.FROM_MAC)
    assert status == 409 and json.loads(answer)["code"] == code
    written(ANSWERS / "stash" / f"{code}.http", await relayed(status, content_type, answer))


def test_every_answer_written_is_one_the_app_sends_a_request_for():
    assert sorted(path.stem for path in ANSWERS.glob("*.http")) == sorted(SENT)


@pytest.mark.asyncio
async def test_the_save_of_every_setting_a_device_may_save_keeps_each_value_it_names(tmp_path, monkeypatch):
    _, target, head, body = fixture("settings-save-every-key")
    sent = json.loads(body)
    assert set(sent) == set(sidebar.DEFAULT_SETTINGS) - MAC_ONLY
    # Each value differs from the default, so a key the daemon did not keep would leave the sheet different.
    assert [key for key, value in sent.items() if sidebar.DEFAULT_SETTINGS[key] == value] == []
    async with access_at(tmp_path, monkeypatch) as env:
        await confirmed_phone(env)
        pairing = env.access.pairings()[-1]
        asker = phone_pairing.FromPhone(env.access, pairing.pairing_id, env.access.generation)
        (tmp_path / "daemon").mkdir()
        status, _, answer = Recorder(tmp_path / "daemon", monkeypatch).route("POST", target, body, asker)
        assert status == 200
        assert {key: json.loads(answer)[key] for key in sent} == sent
        assert sidebar.load_settings(tmp_path / "daemon" / "settings.json") == {**sidebar.DEFAULT_SETTINGS, **sent}


def test_the_settings_a_device_may_save_are_the_daemons_with_their_types_ranges_and_choices():
    schema = json.loads((FIXTURES / "panel-settings.json").read_text())
    defaults = {key: value for key, value in sidebar.DEFAULT_SETTINGS.items()
                if key not in MAC_ONLY}
    assert sorted(schema["toggles"]) == sorted(key for key, value in defaults.items() if isinstance(value, bool))
    assert {key: tuple(bounds) for key, bounds in schema["whole_numbers"].items()} == {
        key: sidebar.SETTING_RANGES[key] for key, value in defaults.items()
        if isinstance(value, int) and not isinstance(value, bool)}
    assert {key: tuple(bounds) for key, bounds in schema["numbers"].items()} == {
        key: sidebar.SETTING_RANGES[key] for key, value in defaults.items() if isinstance(value, float)}
    assert sorted(schema["name_lists"]) == sorted(key for key, value in defaults.items() if isinstance(value, list))
    assert {key: tuple(values) for key, values in schema["choices"].items()} == {
        key: values for key, values in sidebar.SETTING_CHOICES.items() if key not in MAC_ONLY}
    assert schema["texts"] == sidebar.SETTING_LONGEST
    assert sorted(schema["texts"]) == sorted(key for key, value in defaults.items()
                                             if isinstance(value, str) and key not in sidebar.SETTING_CHOICES)


def worker_routes():
    """The phone's routes the daemon answers from a worker thread, read from the tuple in Server.answer that sends a
    route to asyncio.to_thread."""
    source = inspect.getsource(sidebar.Server.answer)
    paths = set(re.findall(r'"(/[^"]*)"', re.search(r"elif path in \(([^)]*)\)", source).group(1)))
    assert {"/accounts", "/update", "/activity"} <= paths, paths
    return sorted([method, path] for (method, path), kind in phone.ROUTES.items()
                  if path in paths and kind is not phone.RouteKind.LIVE)


def test_the_routes_the_daemon_answers_from_a_worker_and_the_gateways_bound_are_written_for_the_app():
    limits = {"forward_seconds": phone_ports.PHONE_FORWARD_SECONDS, "worker_routes": worker_routes()}
    written(REPLY_LIMITS, (json.dumps(limits, indent=1) + "\n").encode())


def gateway_refusals():
    """(status, reason) of each refusal the gateway gives a request on its panel port, read from its handlers."""
    found = set()
    for handler in (phone_ports.PhonePorts._request, phone_ports.PhonePorts._forward,
                    phone_ports.PhonePorts._unforwarded):
        source = inspect.getsource(handler)
        found |= {(int(status), reason) for status, reason in re.findall(r'_error\((\d+), "([^"]+)"\)', source)}
        found |= {(503, reason) for reason in re.findall(r'reason = "([^"]+)"', source)}
        found |= {(503, reason) for reason in re.findall(r'_reply\(writer, 503, json\.dumps\(\{"error": "([^"]+)"\}', source)}
    return found - NOT_THE_APPS


@pytest.mark.asyncio
async def test_every_refusal_a_request_of_the_app_can_meet_is_written_for_the_app(tmp_path, monkeypatch):
    _, _, head, _ = fixture("action-focus")
    async with access_at(tmp_path, monkeypatch) as env:
        await confirmed_phone(env)
        pairing = env.access.pairings()[-1]
        asker = phone_pairing.FromPhone(env.access, pairing.pairing_id, env.access.generation)
        admission = [
            phone.admit_peer(phone.Port.PANEL, bytes(32), env.access.pairings()),
            phone.admit_request(phone.Port.PANEL, head.replace(b"/action", b"/nowhere"), phone.Peer(pairing)),
            phone.admit_request(phone.Port.PANEL, head.replace(b"Content-Type: application/json\r\n", b""),
                                phone.Peer(pairing)),
        ]
        (tmp_path / "daemon").mkdir()
        daemon = Recorder(tmp_path / "daemon", monkeypatch).route("POST", "/settings", b'{"phone_access":false}', asker)
    refusals = {(refused.status, json.loads(refused.body)["error"]) for refused in admission}
    refusals.add((daemon[0], json.loads(daemon[2])["error"]))
    refusals |= gateway_refusals()
    written(REFUSALS, (json.dumps(sorted([status, reason] for status, reason in refusals), indent=1) + "\n").encode())


@pytest.mark.asyncio
@pytest.mark.parametrize("named", ["phone_access", "phone_networks"])
async def test_a_save_naming_what_only_the_mac_changes_is_refused_to_a_phone(tmp_path, monkeypatch, named):
    """The app cannot build this save (PanelSetting has no case for either key); the daemon refuses it all the same."""
    async with access_at(tmp_path, monkeypatch) as env:
        await confirmed_phone(env)
        pairing = env.access.pairings()[-1]
        asker = phone_pairing.FromPhone(env.access, pairing.pairing_id, env.access.generation)
        schema = json.loads((FIXTURES / "panel-settings.json").read_text())
        assert named not in schema["toggles"] + schema["name_lists"]
        (tmp_path / "daemon").mkdir()
        recorder = Recorder(tmp_path / "daemon", monkeypatch)
        body = json.dumps({named: True, "sound": False}, separators=(",", ":")).encode()
        assert recorder.route("POST", "/settings", body, asker) == (
            403, "application/json", b'{"error": "pairing is managed on the Mac"}')
        assert (recorder.calls, recorder.settings.exists()) == ([], False)


@pytest.mark.asyncio
async def test_the_apps_requests_cross_the_gateway_to_the_daemon_and_a_save_naming_phone_access_is_refused(
        monkeypatch, tmp_path):
    """The app's own bytes, over TLS with a paired certificate, through the gateway as a process and the daemon."""
    from test_gateway_e2e import answered, paired_phone, phone_connect, stack

    async with stack(monkeypatch, tmp_path) as env:
        identity = await paired_phone(env)

        async def sent(raw):
            reader, writer = await phone_connect(env, env.panel, identity)
            writer.write(raw)
            await writer.drain()
            return await answered(reader)

        assert await sent((REQUESTS / "action-focus.http").read_bytes()) == (200, b'{"ok": true}')
        status, saved = await sent((REQUESTS / "settings-save-one.http").read_bytes())
        assert (status, json.loads(saved)["sound"], "phone_networks" in json.loads(saved)) == (200, False, False)
        assert sidebar.load_settings(env.settings)["sound"] is False
        # Built as the app builds a save, which it cannot do for this key.
        _, _, head, _ = fixture("settings-save-one")
        body = b'{"phone_access":false}'
        refused = head.replace(b"Content-Length: 15", f"Content-Length: {len(body)}".encode()) + b"\r\n\r\n" + body
        assert await sent(refused) == (403, b'{"error": "pairing is managed on the Mac"}')
        assert sidebar.load_settings(env.settings)["phone_access"] is True
