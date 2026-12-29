# ABOUTME: The search field over the cards: which cards a query and a state chip keep, and the counts the chips show.
# ABOUTME: Runs page.html's findCards in node on a hand-built frame.
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from page_source import function  # noqa: E402

PAGE = (Path(__file__).resolve().parent.parent / "page.html").read_text(encoding="utf-8")


def row(session_id, state, depth=0, **fields):
    return {"session_id": session_id, "state": state, "depth": depth, "label": session_id, **fields}


FRAME = {"groups": [
    {"name": "AGENTS", "rows": [
        row("api", "working", path="/work/payments-api", branch="fix/refunds", model="Opus 5.5",
            task={"title": "Retry webhooks"}),
        row("api-mate", "blocked", depth=1),
        row("docs", "idle", path="/work/handbook", branch="main", title="Proofread"),
        row("old", "exited", path="/home/someone"),
        row("web", "working", path="/work/storefront", model="Fable 5.2"),
    ]},
    {"name": "SESSIONS", "rows": [row("zsh-1", "idle", path="/work/payments-api")]},
]}


def find(text, state=None, frame=FRAME):
    script = re.search(r"\nconst IS_EXCEPTION = .*\n", PAGE).group(0) + function(PAGE, "unseenFinish") + function(PAGE, "folderName") + function(PAGE, "cardBucket") + function(PAGE, "cardsOf") + function(PAGE, "findCards") + (
        f"const frame = {json.dumps(frame)};"
        f"const out = findCards(frame, {json.dumps(text)}, {json.dumps(state)});"
        "console.log(JSON.stringify({same: out.snapshot === frame, counts: out.counts,"
        " groups: out.snapshot.groups.map(g => [g.name, g.rows.map(r => r.session_id)])}));")
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_an_empty_query_and_no_state_keeps_the_frame_itself():
    out = find("  ")
    assert out["same"] is True
    assert out["counts"] == {"all": 4, "blocked": 1, "working": 1, "idle": 1, "exited": 1}


def test_text_matches_any_field_of_any_row_of_a_card_and_keeps_the_card_whole_and_no_empty_group():
    assert find("REFUNDS")["groups"] == [["AGENTS", ["api", "api-mate"]]]
    assert find("api-mate")["groups"] == [["AGENTS", ["api", "api-mate"]]]
    assert find("payments")["groups"] == [["AGENTS", ["api", "api-mate"]], ["SESSIONS", ["zsh-1"]]]
    assert find("proofread")["groups"] == [["AGENTS", ["docs"]]]
    assert find("fable")["groups"] == [["AGENTS", ["web"]]]
    # Every word must appear somewhere on the card, in any order.
    assert find("opus webhooks")["groups"] == [["AGENTS", ["api", "api-mate"]]]
    assert find("opus storefront")["groups"] == []
    # A folder's own name, not the folders above it: those would keep every session that lives in one place.
    assert find("work")["groups"] == []


def test_a_state_keeps_the_agent_cards_in_it_and_drops_plain_terminals():
    # A card whose teammate waits on you needs you, whatever its lead is doing.
    assert find("", "blocked")["groups"] == [["AGENTS", ["api", "api-mate"]]]
    assert find("", "working")["groups"] == [["AGENTS", ["web"]]]
    assert find("", "exited")["groups"] == [["AGENTS", ["old"]]]
    assert find("handbook", "idle")["groups"] == [["AGENTS", ["docs"]]]


def test_the_counts_are_of_the_cards_the_text_matches_whatever_state_is_picked():
    assert find("r", "exited")["counts"] == {"all": 3, "blocked": 1, "working": 1, "idle": 1, "exited": 0}


def test_a_finish_you_have_not_seen_answers_to_no_state_chip():
    """Its pill reads Done, not Idle, and By attention heads it Done: the Idle
    chip holds only the cards at rest you have seen. A Stop hook's brief flip
    to working still reads Working, as its pill does."""
    frame = {"groups": [{"name": "AGENTS", "rows": [
        row("docs", "idle"), row("lumen", "idle", unseen=True), row("tide", "working", unseen=True)]}]}
    out = find("", "idle", frame)
    assert out["counts"] == {"all": 3, "blocked": 0, "working": 1, "idle": 1, "exited": 0}
    assert out["groups"] == [["AGENTS", ["docs"]]]
