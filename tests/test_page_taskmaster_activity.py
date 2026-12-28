# ABOUTME: Drives the taskmaster's activity view in the real panel: WebKit loads page.html from a real daemon, as a
# ABOUTME: Toolbelt does, whose duty answers with a week's decisions and refuses the Go back the test names.
"""Ways the view can go wrong, and the test for each:
- the right-click switches the taskmaster, or the plain click opens the view;
- a decision shows under the wrong session, says it was answered when it was left, or hides why;
- an answer that can no longer be taken back offers Go back, or a refused one says nothing where it was clicked;
- the view stays open beside Settings, or one of its ways out does not close it;
- an empty, damaged or unreadable record looks like a week with no questions."""
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import taskmaster_duty  # noqa: E402
from sidebar import Server, Sidebar  # noqa: E402
from test_page_serenity import probe_path  # noqa: E402,F401
from test_panel_webkit import skip_if_hidden  # noqa: E402

TOKEN = "activity-token-not-a-real-secret"
FRAME = {"taskmaster": {"on": True, "wait": 10, "deciding": None}, "groups": [{"name": "AGENTS", "rows": [
    {"session_id": "a1", "label": "alpha", "state": "idle", "provider": "claude"}]}]}
#: By the machine's own clock, as the page shows them: a Tuesday, and the morning after.
TUESDAY, NOW = (int(datetime(2027, 1, day, hour).timestamp()) for day, hour in ((5, 16), (6, 9)))
WEEK = {"days": 7, "unread": 0, "sessions": [
    {"folder": "/work/one", "pane": "a1", "decisions": [
        {"id": "t5", "at": NOW - 600, "outcome": "answered", "code": None, "reason": None, "pane": "a1", "questions": [
            {"question": "Which <b>name</b>?", "option": "Short (Recommended)", "sure": 91, "effect": "undoable",
             "reason": "It is easier to read."}]},
        {"id": "t4", "at": NOW - 7200, "outcome": "left", "code": "leave", "pane": None,
         "reason": "The model asked to leave this to the owner.", "questions": [
             {"question": "Merge it now?", "option": "Merge (Recommended)", "sure": 66, "effect": "local_merge",
              "reason": "The suite still runs."}]},
        {"id": "t3", "at": TUESDAY + 3600, "outcome": "left", "code": "set", "pane": None,
         "reason": "The agent asked several questions at once.",
         "questions": [{"question": "Which host?"}, {"question": "Which port?"}]}]},
    {"folder": "/work/two", "pane": None, "decisions": [
        {"id": "t2", "at": TUESDAY, "outcome": "answered", "code": None, "reason": None, "pane": None, "questions": [
            {"question": "Keep the log?", "option": "Keep it", "sure": 88, "effect": "undoable", "reason": "It is small."}]},
        {"id": "t1", "at": TUESDAY, "outcome": "left", "code": "word", "pane": None,
         "reason": "The recommended option says “push”.", "questions": [
             {"question": "Send it?", "option": "Push it (Recommended)"}]},
        {"id": "t0", "at": TUESDAY, "outcome": "typing", "code": None, "reason": None, "pane": None, "questions": [
            {"question": "Lost?", "option": "Yes", "sure": 90, "effect": "undoable", "reason": "Safe."}]}]}]}

SCRIPT = """(async () => {
  const post = line => window.webkit.messageHandlers.result.postMessage(line);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async (what, done) => {
    for (let i = 0; !done(); i++) {
      if (i > 150) throw new Error(`${what} never came`);
      await pause(20);
    }
  };
  const q = selector => document.querySelector(selector);
  const icon = q("#taskmaster"), view = () => q("#tm-log");
  const open = () => !view().hidden;
  const rightClick = () => icon.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true}));
  const line = id => q(`#tm-log [data-child-key="${id}"]`);
  const words = el => el && [...el.querySelectorAll(":scope > *")].map(part => part.textContent);
  try {
    await until("the first paint", () => SETTINGS && !icon.disabled && q("#groups li.line.card"));
    Date.now = () => NOW_MS;
    BODY
  } catch (err) {
    post("ERROR " + err.message);
  }
  post("DONE");
})(); undefined;"""


def drive(probe_path, folder, body, week):
    """Loads the panel and runs body, which posts one JSON reading; returns it and the panes and answers gone back on.
    `week` is what the daemon's record holds, or the reason it cannot be read."""
    asked = []

    def activity(_now):
        if isinstance(week, str):
            raise taskmaster_duty.Left("record", week)
        return week

    def go_back(pane, answer):
        asked.append([pane, answer])
        raise taskmaster_duty.Left("gone", "no such answer in this session")

    async def run():
        app = Sidebar(token=TOKEN, page_path=ROOT / "page.html", snapshot_fn=lambda: FRAME, action_fn=lambda *a: None,
                      settings_path=folder / "settings.json")
        app.duty = SimpleNamespace(activity=activity, go_back=go_back)
        port = await Server(app).start()
        script = SCRIPT.replace("BODY", body).replace("NOW_MS", str(NOW * 1000))
        probe = await asyncio.create_subprocess_exec(
            str(probe_path), f"http://127.0.0.1:{port}/?token={TOKEN}", "1", script,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(probe.communicate(), timeout=30)
        finally:
            if probe.returncode is None:
                probe.kill()
                await probe.wait()
        return probe.returncode, out.decode().splitlines(), err.decode()

    code, lines, err = asyncio.run(run())
    assert code == 0, (lines, err[-2000:])
    skip_if_hidden(lines)
    readings = [text for text in lines if text.startswith(("{", "["))]
    assert len(readings) == 1, lines
    settings = folder / "settings.json"
    return json.loads(readings[0]), asked, json.loads(settings.read_text()) if settings.exists() else {}


def test_a_right_click_lists_the_week_by_session_and_each_line_opens_to_why(probe_path, tmp_path):
    seen, asked, saved = drive(probe_path, tmp_path, """
    rightClick();
    await until("the week", () => line("t5"));
    const seen = {cards: [...document.querySelectorAll("#tm-log .set-card")].map(card => [
      ...words(card.querySelector(".set-title")),
      ...[...card.querySelectorAll(".tm-line")].map(at => [at.dataset.outcome, at.querySelector(".tm-what").textContent,
                                                          at.querySelector(".tm-sub").textContent, at.querySelector(".tm-at").textContent])])};
    seen.more = {};
    for (const id of ["t5", "t4", "t3", "t2", "t1"]) {
      line(id).click();
      seen.more[id] = [line(id).getAttribute("aria-expanded"), words(q("#tm-more-" + id))];
    }
    line("t2").click();
    seen.shut = [line("t2").getAttribute("aria-expanded"), q("#tm-more-t2")];
    q("#tm-more-t5 .tm-back").click();
    seen.going = q("#tm-more-t5 .tm-back").textContent;
    await until("the refusal", () => q("#tm-more-t5 .tm-refused"));
    seen.refused = [q("#tm-more-t5 .tm-refused").textContent, q("#tm-more-t5 .tm-back").textContent];
    post(JSON.stringify(seen));
    """, WEEK)
    assert seen["cards"] == [
        ["alpha", "1 answered · 2 left",
         ["answered", "Which <b>name</b>?", "Short · 91%", "08:50"],
         ["left", "Merge it now?", "The model left it to you", "07:00"],
         ["left", "Which host?", "2 questions asked together", "Tue 17:00"]],
        ["two", "1 answered · 1 left · 1 unclear",
         ["answered", "Keep the log?", "Keep it · 88%", "Tue 16:00"],
         ["left", "Send it?", "The recommended option says “push”", "Tue 16:00"],
         ["typing", "Lost?", "The panel stopped while it typed this answer", "Tue 16:00"]]]
    assert seen["more"] == {
        "t5": ["true", ["It is easier to read.", "Go back"]],
        "t4": ["true", ["Recommended: Merge · 66% sure", "The suite still runs."]],
        "t3": ["true", ["Which port?"]],
        "t2": ["true", ["It is small."]],
        "t1": ["true", ["Recommended: Push it"]]}
    assert seen["shut"] == ["false", None]
    assert seen["going"] == "Going back…"
    assert seen["refused"] == ["not sent: no such answer in this session", "Go back"]
    assert asked == [["a1", "t5"]]
    assert "taskmaster" not in saved


def test_every_way_out_closes_the_view_and_settings_takes_its_place(probe_path, tmp_path):
    seen, _, saved = drive(probe_path, tmp_path, """
    const seen = {};
    const ways = {again: rightClick, close: () => q("#tm-log .set-close").click(), scrim: () => q("#scrim").click(),
                  escape: () => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}))};
    for (const [way, leave] of Object.entries(ways)) {
      rightClick();
      await until("the week", () => open() && line("t5"));
      leave();
      await until(`the close by ${way}`, () => !open() && q("#scrim").hidden);
      seen[way] = true;
    }
    rightClick();
    await until("the week", () => open() && line("t5"));
    q("#gear").click();
    await until("the drawer", () => !q("#settings").hidden);
    seen.settings = [open(), q("#scrim").hidden, q("#gear").getAttribute("aria-expanded")];
    rightClick();
    seen.back = [open(), q("#settings").hidden, q("#scrim").hidden, q("#gear").getAttribute("aria-expanded")];
    q("#scrim").click();
    await until("the close", () => !open() && q("#scrim").hidden);
    LATEST.taskmaster.on = false;
    icon.click();
    const saved = async () => (await (await fetch(`/settings?token=${TOKEN}`)).json()).taskmaster;
    for (let i = 0; !await saved(); i++) { if (i > 150) throw new Error("the save never came"); await pause(20); }
    seen.switched = open();
    post(JSON.stringify(seen));
    """, WEEK)
    assert seen == {"again": True, "close": True, "scrim": True, "escape": True, "settings": [False, False, "true"],
                    "back": [True, True, False, "false"], "switched": False}
    assert saved["taskmaster"] is True


@pytest.mark.parametrize("week, said", [
    ({"days": 7, "unread": 0, "sessions": []},
     ["No questions in the last 7 days. What it answers for you, and what it leaves to you, shows here."]),
    ({"days": 7, "unread": 2, "sessions": []},
     ["2 lines of its record could not be read.",
      "No questions in the last 7 days. What it answers for you, and what it leaves to you, shows here."]),
    ("Could not read the decisions: disk", ["Not read: Could not read the decisions: disk"]),
])
def test_a_view_with_nothing_to_list_says_which_kind_of_nothing(probe_path, tmp_path, week, said):
    seen, _, _ = drive(probe_path, tmp_path, """
    rightClick();
    await until("the words", () => q("#tm-log .set-body").childElementCount);
    post(JSON.stringify(words(q("#tm-log .set-body"))));
    """, week)
    assert seen == said
