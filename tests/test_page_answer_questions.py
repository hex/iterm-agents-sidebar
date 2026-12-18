# ABOUTME: Guards a card's answer across a change of question in the real panel: WebKit loads page.html from a real
# ABOUTME: daemon whose answers come late, and later frames replace the question, as the socket's do.
"""The click in flight and the line under the card belong to the question they were for, and the page's own paint
draws both, so the page runs as a Toolbelt runs it: a WKWebView over a real daemon serving one frame, whose answer
route refuses each click after LATE seconds. Later frames go through onSnapshot. A fetch that fails is the page's
fetch to /action made to reject: the daemon cannot drop a request it has started to answer."""
import asyncio
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import sidebar  # noqa: E402
from sidebar import Server, Sidebar  # noqa: E402
from test_page_serenity import probe_path  # noqa: E402,F401

TOKEN = "answer-question-token-not-a-real-secret"
#: How long the daemon takes to refuse a click, in seconds.
LATE = 0.6
ICON = {"question": "Which icon?", "options": ["Round", "Square"], "multi": False, "more": 0}
#: A permission prompt, which a click names by its id: its words are the command's.
GATE = {"question": "ls -la", "tool": "Bash", "id": "toolu_01"}
COLOUR = {"question": "Which colour?", "options": ["Red", "Blue"], "multi": False, "more": 0}


def asking(question):
    return {"session_id": "a1", "label": "alpha", "state": "blocked", "blocked_since": time.time() - 30,
            "model": "opus", "provider": "claude", "question": question}


SCRIPT = """(async () => {
  const post = line => window.webkit.messageHandlers.result.postMessage(line);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async (what, done) => {
    for (let i = 0; !done(); i++) {
      if (i > 150) throw new Error(`${what} never came`);
      await pause(20);
    }
  };
  const [ICON, COLOUR] = QUESTIONS;
  const li = () => document.querySelector('#groups li.line.card[data-key="a1"]');
  // A frame in which alpha asks `question`, straight after the one it stands in.
  const arrive = question => onSnapshot(JSON.stringify({...LATEST, groups: [{name: "AGENTS",
                                                         rows: [{...LATEST.groups[0].rows[0], question}]}]}));
  const buttons = () => [...li().querySelectorAll(".answers button")];
  const labels = () => buttons().map(b => b.querySelector(".answer-label").textContent);
  // What the card offers and says: each answer button's label and whether it takes a click, and its line.
  const state = () => ({buttons: buttons().map(b => [b.querySelector(".answer-label").textContent, b.disabled]),
                        line: li().querySelector("p.refusal")?.textContent ?? null});
  const click = label => buttons().find(b => b.querySelector(".answer-label").textContent === label).click();
  // How many answers' fetches have ended, through whatever fetch stands when it is called; the page's own handlers
  // on a fetch run before a pause that follows its end.
  const track = () => {
    let ended = 0;
    const reach = window.fetch;
    window.fetch = (url, init) => {
      const asked = reach(url, init);
      if (String(url).startsWith("/action")) asked.finally(() => { ended += 1; }).catch(() => {});
      return asked;
    };
    return () => ended;
  };
  try {
    await until("the first paint", () => SETTINGS && li() && buttons().length);
    // A card that just appeared takes no click until it settles.
    await pause(SETTLE_MS + 100);
    BODY
  } catch (err) {
    post("ERROR " + err.message);
  }
  post("DONE");
})(); undefined;"""


@pytest.fixture
def drive(probe_path, tmp_path):  # noqa: F811
    def run(body, first=ICON):
        """Loads the panel on alpha asking `first` and runs body, which posts one JSON reading."""
        (tmp_path / "settings.json").write_text(json.dumps({"card_anatomy": "name", "card_style": "cards"}))
        payload = {"groups": [{"name": "AGENTS", "rows": [asking(first)]}]}

        async def refused_late():
            await asyncio.sleep(LATE)
            return sidebar.AnswerRefused("replaced", "another question stands now")

        async def look():
            app = Sidebar(token=TOKEN, page_path=ROOT / "page.html", snapshot_fn=lambda: payload,
                          action_fn=lambda session_id, verb, text, asker: asker.dispatch(refused_late()),
                          settings_path=tmp_path / "settings.json")
            port = await Server(app).start()
            script = (SCRIPT.replace("QUESTIONS", json.dumps([ICON, COLOUR]))
                      .replace("BODY", body.replace("LATE_MS", str(int(LATE * 1000)))))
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

        code, lines, err = asyncio.run(look())
        assert code == 0, (lines, err[-2000:])
        readings = [line for line in lines if line.startswith(("{", "["))]
        assert len(readings) == 1, lines
        return json.loads(readings[0])

    return run


#: The fetch to /action rejects LATE seconds on, as a connection that drops before the reply.
FETCH_FAILS = """
    const reach = window.fetch;
    window.fetch = (url, init) => String(url).startsWith("/action")
      ? pause(LATE_MS).then(() => { throw new TypeError("Load failed"); }) : reach(url, init);
"""
#: COLOUR's card as it should stand: both buttons live and no line.
COLOUR_LIVE = {"buttons": [["Red", False], ["Blue", False]], "line": None}


@pytest.mark.parametrize("late", ["", FETCH_FAILS], ids=["refused", "fetch failed"])
def test_a_question_replaced_while_its_answer_is_in_flight_is_live_at_once_and_its_late_reply_leaves_it_alone(
        drive, late):
    assert drive(late + """
        const ended = track();
        click("Square");
        await until("the click in flight", () => buttons().every(b => b.disabled));
        arrive(COLOUR);
        await until("the next question", () => labels()[0] === "Red");
        const atOnce = state();
        await until("the late reply", () => ended() === 1);
        await pause(100);
        post(JSON.stringify([atOnce, state()]));
    """) == [COLOUR_LIVE, COLOUR_LIVE]


def test_an_answers_line_goes_with_its_question_and_a_refused_prompts_line_stays(drive):
    """The answer's line is about the question it was for; a prompt's is about the session."""
    answered, replaced, prompted, again = drive("""
        click("Square");
        await until("the answer's line", () => state().line !== null);
        const answered = state().line;
        arrive(COLOUR);
        await until("the next question", () => labels()[0] === "Red");
        const replaced = state();
        prompt("a1", "carry on");
        await until("the prompt's line", () => state().line !== null);
        const prompted = state().line;
        arrive(ICON);
        await until("the question after it", () => labels()[0] === "Round");
        post(JSON.stringify([answered, replaced, prompted, state().line]));
    """)
    assert (answered, replaced) == ("not answered: another question stands now", COLOUR_LIVE)
    assert prompted.startswith("not sent: ") and again == prompted


@pytest.mark.parametrize("first, label", [(ICON, "Square"), (GATE, "Yes")], ids=["question", "permission prompt"])
def test_a_frame_that_repeats_the_standing_question_keeps_its_click_in_flight(drive, first, label):
    """The daemon sends a frame every two seconds, most of them on the same question."""
    assert drive(f"""
        const asked = LATEST.groups[0].rows[0].question;
        click({json.dumps(label)});
        await until("the click in flight", () => buttons().every(b => b.disabled));
        arrive({{...asked}});
        await pause(100);
        const repeated = state();
        await until("the reply's line", () => state().line !== null);
        post(JSON.stringify([repeated.buttons.map(([, disabled]) => disabled), state().line]));
    """, first) == [[True, True], "not answered: another question stands now"]
