# ABOUTME: Measures the real panel's scroll position in WKWebView as a finished card rises and sinks.
# ABOUTME: Each finish used to leave the list one card farther down without another scroll.
import time

from test_page_keyboard_webkit import frame_comes, probe_path, run_probe  # noqa: F401
from test_panel_webkit import scroll_by

from sidebar import band


def cards(finished=None):
    """Fourteen agent cards in terminal order, with Finished first on."""
    now = time.time()
    rows = [{"session_id": f"c{i:02}", "label": f"agent {i}", "state": "idle", "depth": 0,
             "idle_since": now - 60, "model": "opus",
             "task": {"title": "Run tests", "activity": "Testing", "reported_at": now - 30}}
            for i in range(14)]
    unseen = {finished} if finished else set()
    for row in rows:
        row["unseen"] = row["session_id"] in unseen
    return {"groups": [{"name": "AGENTS", "rows": band(rows, unseen, False)}]}


SCRIPT = """(async () => {
  const native = what => window.webkit.messageHandlers.native.postMessage(what);
  const tick = () => new Promise(resolve => requestAnimationFrame(resolve));
  try {
    const list = document.getElementById("groups");
    const cards = () => list.querySelectorAll("li.line.card[data-key]");
    const settled = async key => {
      while (!SETTINGS || cards().length !== 14 || cards()[0].dataset.key !== key) await tick();
      await tick();
      await Promise.allSettled(document.getAnimations().filter(a => a.id === "flip").map(a => a.finished));
      await tick();
    };
    const read = () => {
      const top = list.getBoundingClientRect().top;
      const first = Array.from(cards()).find(card => card.getBoundingClientRect().bottom > top);
      return [list.scrollTop, first.dataset.key];
    };
    await settled("c00");
    SCROLL
    await tick();
    const start = read();
    LIFT
    await settled("c10");
    const lifted = read();
    SINK
    await settled("c00");
    native(JSON.stringify({start, lifted, sunk: read()}));
  } catch (error) {
    native("ERROR " + error.message);
  }
  native("DONE");
})(); undefined;"""


def test_a_finished_card_lifts_and_sinks_without_scrolling_the_list(probe_path, tmp_path):
    first = cards()
    script = (SCRIPT.replace("SCROLL", scroll_by(40))
              .replace("LIFT", frame_comes(cards("c10")))
              .replace("SINK", frame_comes(first)))
    seen = run_probe(probe_path, tmp_path, first, script, visible=True)
    assert seen == {"start": [40, "c00"], "lifted": [40, "c10"], "sunk": [40, "c00"]}
