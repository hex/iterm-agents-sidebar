# ABOUTME: Tests for layout.py: which saved windows iTerm2 closed, the files read whole or set aside, what each
# ABOUTME: restored pane opens and types, and the order its splits are made in. Real files in a temporary folder.
import json
import os

import pytest

import codex
import layout
from layout import Layout, Pane, Split, Window
from sidebar import conversation_saved, resume_command, write_private

CLAUDE_ID = "0c4b1f8e-2d3a-4e5f-8a9b-1c2d3e4f5a6b"
CODEX_ID = "01a2577b-e8a3-7052-bab6-5be4eceaeebc"
FRAME = (0.0, 25.0, 1200.0, 800.0)


def shell(session, path="/tmp", columns=80, rows=24):
    return Pane(session, path, None, None, columns, rows)


def agent(session, path, provider, conversation, columns=80, rows=24):
    return Pane(session, path, provider, conversation, columns, rows)


SAVED = Layout(1796700000.0, (Window(FRAME, (
    Split(True, (agent("s1", "/work/app", "claude", CLAUDE_ID, 120, 40),
                 Split(False, (shell("s2", "/work/app", 60, 20), agent("s3", "/work/api", "openai", CODEX_ID, 60, 19))))),
    shell("s4", None))),))
SAVED_JSON = {"version": 1, "saved": 1796700000.0, "windows": [{"frame": [0.0, 25.0, 1200.0, 800.0], "tabs": [
    {"split": {"vertical": True, "children": [
        {"pane": {"session": "s1", "path": "/work/app", "provider": "claude", "conversation": CLAUDE_ID,
                  "columns": 120, "rows": 40}},
        {"split": {"vertical": False, "children": [
            {"pane": {"session": "s2", "path": "/work/app", "provider": None, "conversation": None,
                      "columns": 60, "rows": 20}},
            {"pane": {"session": "s3", "path": "/work/api", "provider": "openai", "conversation": CODEX_ID,
                      "columns": 60, "rows": 19}}]}}]}},
    {"pane": {"session": "s4", "path": None, "provider": None, "conversation": None, "columns": 80, "rows": 24}}]}]}


def test_the_file_holds_the_spec_shape_and_reads_back_whole():
    assert layout.serialise(SAVED) == SAVED_JSON
    assert layout.parse(json.dumps(SAVED_JSON).encode()) == SAVED


@pytest.mark.parametrize("name", [layout.LAYOUT_FILE, layout.OFFER_FILE])
@pytest.mark.parametrize("content, reason", [
    (b'{"version": 1, "saved": 1.0, "windows": [', "not JSON: Expecting value: line 1 column 42 (char 41)"),
    (b'{"version": 2, "saved": 1.0, "windows": []}', "version 2, where this daemon reads 1"),
    (b'{"version": 1, "saved": 1.0, "windows": [{"frame": [0, 0, 10, 10], "tabs": {}}]}',
     'windows[0] is not the saved layout\'s shape: {"frame": [0, 0, 10, 10], "tabs": {}}'),
])
def test_a_file_not_wholly_the_shape_offers_nothing_is_logged_once_and_set_aside(tmp_path, name, content, reason):
    (tmp_path / name).write_bytes(content)
    offer, _, lines = layout.offer_at_start(tmp_path, set(), write_private)
    path = tmp_path / name
    assert (offer, lines) == (None, [f"layout: {path} not used, {reason}; set aside as {path}.bad"])
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{name}.bad"]
    assert (tmp_path / f"{name}.bad").read_bytes() == content


def test_the_start_offers_only_the_closed_windows_and_files_them_as_the_offer(tmp_path):
    gone = Window(FRAME, (shell("a"), agent("b", "/work", "claude", CLAUDE_ID)))
    one_left = Window((5.0, 5.0, 600.0, 400.0), (shell("c"), shell("d")))
    write_private(tmp_path / layout.LAYOUT_FILE, layout.serialise(Layout(1796700000.0, (gone, one_left))))
    offer, _, lines = layout.offer_at_start(tmp_path, {"d", "z"}, write_private)
    assert (offer, lines) == (Layout(1796700000.0, (gone,)), [])
    assert layout.parse((tmp_path / layout.OFFER_FILE).read_bytes()) == offer


def test_a_restart_before_the_click_keeps_the_offer_and_adds_what_closed_since(tmp_path):
    earlier = Window(FRAME, (shell("a"),))
    write_private(tmp_path / layout.OFFER_FILE, layout.serialise(Layout(1.0, (earlier,))))
    write_private(tmp_path / layout.LAYOUT_FILE, layout.serialise(Layout(2.0, (Window(FRAME, (shell("n"),)),))))
    assert layout.offer_at_start(tmp_path, {"n"}, write_private) == (Layout(1.0, (earlier,)), None, [])
    assert layout.offer_at_start(tmp_path, set(), write_private) == (
        Layout(2.0, (earlier, Window(FRAME, (shell("n"),)))), None, [])
    assert layout.parse((tmp_path / layout.OFFER_FILE).read_bytes()) == Layout(
        2.0, (earlier, Window(FRAME, (shell("n"),))))


def test_a_restart_before_the_first_write_offers_each_closed_window_once(tmp_path):
    one, two = Window(FRAME, (shell("a"), shell("b"))), Window(FRAME, (shell("c"),))
    write_private(tmp_path / layout.LAYOUT_FILE, layout.serialise(Layout(5.0, (one, two))))
    first = layout.offer_at_start(tmp_path, set(), write_private)
    assert layout.offer_at_start(tmp_path, set(), write_private) == first == (Layout(5.0, (one, two)), None, [])
    assert layout.parse((tmp_path / layout.OFFER_FILE).read_bytes()) == Layout(5.0, (one, two))


def test_a_number_past_a_float_is_unusable_and_set_aside(tmp_path):
    content = b'{"version": 1, "saved": 1' + b"0" * 400 + b', "windows": []}'
    (tmp_path / layout.LAYOUT_FILE).write_bytes(content)
    offer, _, lines = layout.offer_at_start(tmp_path, set(), write_private)
    path = tmp_path / layout.LAYOUT_FILE
    assert (offer, lines) == (None, [f"layout: {path} not used, the file is not the saved layout's shape: "
                                     f'{content.decode()[:200]}; set aside as {path}.bad'])
    assert (tmp_path / f"{layout.LAYOUT_FILE}.bad").read_bytes() == content


def test_a_conversation_id_of_another_shape_makes_the_whole_file_unusable():
    tampered = json.loads(json.dumps(SAVED_JSON))
    tampered["windows"][0]["tabs"][0]["split"]["children"][0]["pane"]["conversation"] = "x; touch ~/owned"
    with pytest.raises(layout.Unusable) as refused:
        layout.parse(json.dumps(tampered).encode())
    assert str(refused.value) == ("windows[0].tabs[0].children[0]: conversation 'x; touch ~/owned' "
                                  "is not a conversation id")


ROW = {"local_path": "/work/app", "provider": "claude", "conversation": CLAUDE_ID, "host": None}


@pytest.mark.parametrize("row, expected", [
    (ROW, Pane("s1", "/work/app", "claude", CLAUDE_ID, 100, 30)),
    # A hook's variable any process in the pane can set: only a conversation id's exact shape is kept.
    (dict(ROW, conversation="$(touch ~/owned)"), Pane("s1", "/work/app", "claude", None, 100, 30)),
    (dict(ROW, conversation=CLAUDE_ID.upper()), Pane("s1", "/work/app", "claude", None, 100, 30)),
    # omp has no resume, and a pane on another machine is a shell in its directory here.
    (dict(ROW, provider="omp"), Pane("s1", "/work/app", None, None, 100, 30)),
    (dict(ROW, host="devbox"), Pane("s1", "/work/app", None, None, 100, 30)),
    (dict(ROW, provider=None, conversation=None, local_path=None), Pane("s1", None, None, None, 100, 30)),
    # A session iTerm2 listed after the rows were read.
    (None, Pane("s1", None, None, None, 100, 30)),
])
def test_a_pane_saves_only_what_a_resume_can_trust(row, expected):
    assert layout.pane_of("s1", 100, 30, row) == expected


def test_tmux_integration_tabs_and_the_hotkey_window_are_never_saved():
    tabs = [(False, shell("a")), (True, shell("t1")), (False, shell("b"))]
    assert layout.window_of(FRAME, False, tabs) == Window(FRAME, (shell("a"), shell("b")))
    assert layout.window_of(FRAME, False, [(True, shell("t1")), (True, shell("t2"))]) is None
    assert layout.window_of(FRAME, True, tabs) is None


def test_a_split_of_one_is_its_pane_and_of_more_keeps_its_order():
    assert layout.joined(True, [shell("a")]) == shell("a")
    assert layout.joined(False, [shell("a"), layout.joined(True, [shell("b")])]) == Split(False, (shell("a"), shell("b")))


OTHER_ID = "9f8e7d6c-5b4a-4c3d-8e2f-1a0b9c8d7e6f"


def test_each_pane_resumes_its_agent_or_stays_a_shell_with_the_reason(tmp_path):
    work, home, projects, rollouts = (tmp_path / name for name in ("work", "home", "projects", "rollouts"))
    for folder in (work, home, projects / "-work", rollouts / "2026" / "12" / "08"):
        folder.mkdir(parents=True)
    for conversation in (CLAUDE_ID, OTHER_ID):
        (projects / "-work" / f"{conversation}.jsonl").write_text("{}\n")
    (rollouts / "2026" / "12" / "08" / f"rollout-2026-12-08T23-07-48-{CODEX_ID}.jsonl").write_text("{}\n")
    unsaved = "11111111-2222-4333-8444-555555555555"
    gone = str(tmp_path / "gone")
    windows = (Window(FRAME, (Split(True, (agent("p1", str(work), "claude", CLAUDE_ID),
                                           agent("p2", str(work), "openai", CODEX_ID))),
                              agent("p3", str(work), "claude", CLAUDE_ID),
                              agent("p4", gone, "claude", OTHER_ID))),
               Window(FRAME, (agent("p5", str(work), "claude", unsaved),
                              agent("p6", str(work), "claude", OTHER_ID),
                              agent("p7", str(work), "claude", None),
                              shell("p8", gone), shell("p9", None), shell("p10", str(work)))))

    def saved(provider, conversation):
        return conversation_saved(provider, conversation, codex.rollout_of(conversation, str(rollouts)), projects)

    planned = layout.plan(windows, {OTHER_ID}, str(home), resume_command, saved)
    assert planned == {
        "p1": layout.PanePlan(str(work), f"claude --resume {CLAUDE_ID}", None),
        "p2": layout.PanePlan(str(work), f"codex resume {CODEX_ID}", None),
        "p3": layout.PanePlan(str(work), None, "an earlier pane of this restore resumed its conversation"),
        "p4": layout.PanePlan(str(home), None, "its directory is gone"),
        "p5": layout.PanePlan(str(work), None, "its conversation saved no transcript"),
        "p6": layout.PanePlan(str(work), None, "its conversation is open in another pane"),
        "p7": layout.PanePlan(str(work), None, "no conversation to resume"),
        "p8": layout.PanePlan(str(home), None, "its directory is gone"),
        "p9": layout.PanePlan(str(home), None, None),
        "p10": layout.PanePlan(str(work), None, None),
    }


def test_restore_or_dismiss_takes_the_offer_once_and_a_second_is_refused(tmp_path):
    write_private(tmp_path / layout.OFFER_FILE, SAVED_JSON)
    assert layout.take_offer(tmp_path, layout.identity(SAVED)) == SAVED
    with pytest.raises(layout.Refused) as refused:
        layout.take_offer(tmp_path, layout.identity(SAVED))
    assert str(refused.value) == "nothing to restore: the windows were restored or dismissed"
    assert list(tmp_path.iterdir()) == []


def test_a_click_on_another_offer_takes_nothing(tmp_path):
    write_private(tmp_path / layout.OFFER_FILE, SAVED_JSON)
    data = (tmp_path / layout.OFFER_FILE).read_bytes()
    other = Layout(SAVED.saved, (Window(FRAME, (shell("z"),)),))
    with pytest.raises(layout.Changed) as refused:
        layout.take_offer(tmp_path, layout.identity(other))
    assert (str(refused.value), refused.value.current) == ("the offer changed since the panel showed it", SAVED)
    assert [(p.name, p.read_bytes()) for p in tmp_path.iterdir()] == [(layout.OFFER_FILE, data)]


def test_a_click_on_an_offer_that_grew_since_from_the_same_layout_takes_nothing(tmp_path):
    one, two = Window(FRAME, (shell("a"),)), Window(FRAME, (shell("b"),))
    write_private(tmp_path / layout.LAYOUT_FILE, layout.serialise(Layout(5.0, (one, two))))
    shown, _, _ = layout.offer_at_start(tmp_path, {"b"}, write_private)
    grown, _, _ = layout.offer_at_start(tmp_path, set(), write_private)
    assert (shown, grown) == (Layout(5.0, (one,)), Layout(5.0, (one, two)))
    with pytest.raises(layout.Changed) as refused:
        layout.take_offer(tmp_path, layout.identity(shown))
    assert refused.value.current == grown
    assert layout.take_offer(tmp_path, layout.identity(grown)) == grown


def test_an_offer_file_not_wholly_the_shape_is_refused_and_set_aside(tmp_path):
    (tmp_path / layout.OFFER_FILE).write_bytes(b'{"version": 2}')
    with pytest.raises(layout.Refused) as refused:
        layout.take_offer(tmp_path, layout.identity(SAVED))
    path = tmp_path / layout.OFFER_FILE
    assert str(refused.value) == f"layout: {path} not used, version 2, where this daemon reads 1; set aside as {path}.bad"
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{layout.OFFER_FILE}.bad"]


def test_the_layout_is_written_only_when_it_changes(tmp_path):
    keeper = layout.Keeper(tmp_path / layout.LAYOUT_FILE, write_private)
    first, second = SAVED.windows, SAVED.windows + (Window(FRAME, (shell("x"),)),)
    assert [keeper.keep(first, 10.0, 10.0), keeper.keep(first, 20.0, 20.0)] == [None, None]
    assert layout.parse((tmp_path / layout.LAYOUT_FILE).read_bytes()) == Layout(10.0, first)
    assert keeper.keep(second, 30.0, 30.0) is None
    assert layout.parse((tmp_path / layout.LAYOUT_FILE).read_bytes()) == Layout(30.0, second)


def test_a_quit_closing_the_windows_one_by_one_leaves_every_window_on_file_to_offer(tmp_path):
    one, two = Window(FRAME, (shell("a"), shell("b"))), Window(FRAME, (shell("c"),))
    keeper = layout.Keeper(tmp_path / layout.LAYOUT_FILE, write_private)
    said = [keeper.keep((one, two), 100.0, 100.0), keeper.keep((two,), 105.0, 105.0), keeper.keep((), 110.0, 110.0),
            keeper.keep((), 124.0, 124.0)]
    assert said == [None, None, None, None]
    assert layout.parse((tmp_path / layout.LAYOUT_FILE).read_bytes()) == Layout(100.0, (one, two))
    assert layout.offer_at_start(tmp_path, set(), write_private) == (Layout(100.0, (one, two)), None, [])


def test_a_window_closed_on_purpose_leaves_the_file_once_it_has_been_gone_15_seconds(tmp_path):
    one, two = Window(FRAME, (shell("a"), shell("b"))), Window(FRAME, (shell("c"),))
    resized = Window(FRAME, (shell("c", columns=100),))
    path = tmp_path / layout.LAYOUT_FILE
    keeper = layout.Keeper(path, write_private)
    keeper.keep((one, two), 100.0, 100.0)
    keeper.keep((two,), 105.0, 105.0)
    # A change that drops no other window does not start the wait again.
    keeper.keep((resized,), 110.0, 110.0)
    keeper.keep((resized,), 119.9, 119.9)
    assert layout.parse(path.read_bytes()) == Layout(100.0, (one, two))
    keeper.keep((resized,), 120.0, 120.0)
    assert layout.parse(path.read_bytes()) == Layout(120.0, (resized,))


def test_a_drop_waits_whole_and_starts_again_when_another_window_goes(tmp_path):
    one, two, three = (Window(FRAME, (shell(name),)) for name in ("a", "b", "c"))
    added = Window(FRAME, (shell("d"),))
    path = tmp_path / layout.LAYOUT_FILE
    keeper = layout.Keeper(path, write_private)
    keeper.keep((one, two, three), 100.0, 100.0)
    # Dropping one and adding another waits as a drop does.
    keeper.keep((two, three, added), 105.0, 105.0)
    keeper.keep((three, added), 112.0, 112.0)
    keeper.keep((three, added), 126.0, 126.0)
    assert layout.parse(path.read_bytes()) == Layout(100.0, (one, two, three))
    keeper.keep((three, added), 127.0, 127.0)
    assert layout.parse(path.read_bytes()) == Layout(127.0, (three, added))


def test_the_wait_runs_on_the_monotonic_clock_whatever_the_wall_clock_does(tmp_path):
    one, two = Window(FRAME, (shell("a"),)), Window(FRAME, (shell("b"),))
    path = tmp_path / layout.LAYOUT_FILE
    keeper = layout.Keeper(path, write_private)
    keeper.keep((one, two), 990.0, 40.0)
    keeper.keep((two,), 1000.0, 50.0)
    # The wall clock jumps 20 s forward; one second passes.
    keeper.keep((two,), 1021.0, 51.0)
    assert layout.parse(path.read_bytes()) == Layout(990.0, (one, two))
    keeper.keep((two,), 1035.0, 65.0)
    assert layout.parse(path.read_bytes()) == Layout(1035.0, (two,))


def test_a_window_added_or_a_pane_closed_in_a_window_that_stays_is_written_at_once(tmp_path):
    one, added = Window(FRAME, (Split(True, (shell("a"), shell("b"))),)), Window(FRAME, (shell("d"),))
    fewer = Window(FRAME, (shell("a"),))
    path = tmp_path / layout.LAYOUT_FILE
    keeper = layout.Keeper(path, write_private)
    keeper.keep((one,), 100.0, 100.0)
    keeper.keep((one, added), 101.0, 101.0)
    assert layout.parse(path.read_bytes()) == Layout(101.0, (one, added))
    keeper.keep((fewer, added), 102.0, 102.0)
    assert layout.parse(path.read_bytes()) == Layout(102.0, (fewer, added))


def test_a_tab_with_a_maximized_pane_keeps_the_splits_the_file_holds_for_every_one_of_its_panes():
    whole = Split(True, (shell("a"), Split(False, (shell("b"), shell("c")))))
    on_file = (Window(FRAME, (shell("x"),)), Window(FRAME, (shell("y"), whole)))
    assert layout.tab_kept(whole, set(), on_file) == (whole, None)
    assert layout.tab_kept(shell("b"), {"a", "c"}, on_file) == (whole, None)


def test_a_maximized_pane_saves_what_it_runs_now_in_the_kept_splits_at_its_split_size():
    whole = Split(True, (agent("a", "/work/one", "claude", CLAUDE_ID, 60, 40),
                         Split(False, (shell("b", columns=60, rows=20), shell("c", columns=60, rows=19)))))
    on_file = (Window(FRAME, (whole,)),)
    # Maximized, the pane reads the whole tab's size: in the splits it keeps the size it had there.
    fresh = agent("a", "/work/two", "openai", OTHER_ID, 121, 40)
    assert layout.tab_kept(fresh, {"b", "c"}, on_file) == (
        Split(True, (agent("a", "/work/two", "openai", OTHER_ID, 60, 40),
                     Split(False, (shell("b", columns=60, rows=20), shell("c", columns=60, rows=19))))), None)


def test_a_tab_with_a_maximized_pane_and_no_layout_of_its_panes_is_saved_as_it_shows():
    said = ("layout: a tab with a maximized pane saved without its minimized panes a, c: "
            "no layout written holds every pane of the tab")
    assert layout.tab_kept(shell("b"), {"c", "a"}, ()) == (shell("b"), said)
    # A pane of the tab written then has closed since: that tree would bring it back.
    more = (Window(FRAME, (Split(True, (shell("a"), shell("b"), shell("c"), shell("gone"))),)),)
    assert layout.tab_kept(shell("b"), {"a", "c"}, more) == (shell("b"), said)


def test_the_file_an_earlier_daemon_wrote_is_on_file_until_this_one_writes(tmp_path):
    path = tmp_path / layout.LAYOUT_FILE
    keeper = layout.Keeper(path, write_private)
    assert (keeper.load(None, None), keeper.on_file()) == ([], ())
    write_private(path, layout.serialise(SAVED))
    assert (keeper.load(None, None), keeper.on_file()) == ([], SAVED.windows)
    later = SAVED.windows + (Window(FRAME, (shell("x"),)),)
    keeper.keep(later, 10.0, 10.0)
    assert keeper.on_file() == later


def test_a_window_the_earlier_daemon_saved_and_gone_at_the_first_read_waits_as_a_drop(tmp_path):
    one, two = Window(FRAME, (shell("a"),)), Window(FRAME, (shell("b"),))
    path = tmp_path / layout.LAYOUT_FILE
    write_private(path, layout.serialise(Layout(5.0, (one, two))))
    keeper = layout.Keeper(path, write_private)
    assert keeper.load(None, None) == []
    keeper.keep((two,), 100.0, 100.0)
    assert layout.parse(path.read_bytes()) == Layout(5.0, (one, two))
    keeper.keep((two,), 115.0, 115.0)
    assert layout.parse(path.read_bytes()) == Layout(115.0, (two,))


def test_a_window_the_start_offered_neither_holds_the_first_write_back_nor_stays(tmp_path):
    one, two = Window(FRAME, (shell("a"),)), Window(FRAME, (shell("b"),))
    path = tmp_path / layout.LAYOUT_FILE
    write_private(path, layout.serialise(Layout(5.0, (one, two))))
    offer, _, _ = layout.offer_at_start(tmp_path, {"b"}, write_private)
    keeper = layout.Keeper(path, write_private)
    assert (offer, keeper.load(offer, None)) == (Layout(5.0, (one,)), [])
    keeper.keep((two,), 100.0, 100.0)
    assert layout.parse(path.read_bytes()) == Layout(100.0, (two,))


def refuse_offer(path, payload):
    """write_private, except that the offer file cannot be written."""
    if path.name == layout.OFFER_FILE:
        raise PermissionError(13, "Permission denied", str(path))
    write_private(path, payload)


def test_closed_windows_the_start_could_not_file_stay_in_the_file_until_they_are_filed(tmp_path):
    one, two = Window(FRAME, (shell("a"),)), Window(FRAME, (shell("b"),))
    path = tmp_path / layout.LAYOUT_FILE
    write_private(path, layout.serialise(Layout(5.0, (one, two))))
    offer, unfiled, lines = layout.offer_at_start(tmp_path, {"b"}, refuse_offer)
    assert (offer, unfiled, lines) == (None, Layout(5.0, (one,)), [
        f"layout: {tmp_path / layout.OFFER_FILE} not written, 1 closed windows wait in {path} until it is: "
        f"[Errno 13] Permission denied: '{tmp_path / layout.OFFER_FILE}'"])
    keeper = layout.Keeper(path, write_private)
    keeper.load(offer, unfiled)
    keeper.keep((two,), 100.0, 100.0)
    keeper.keep((two,), 120.0, 120.0)
    assert layout.parse(path.read_bytes()) == Layout(100.0, (two, one))
    assert layout.file_offer(tmp_path, offer, unfiled, write_private) == Layout(5.0, (one,))
    keeper.filed(unfiled)
    # Filed, the window holds no write back: a window opened now is written at once, without it.
    three = Window(FRAME, (shell("c"),))
    keeper.keep((two, three), 121.0, 121.0)
    assert layout.parse(path.read_bytes()) == Layout(121.0, (two, three))
    assert layout.offer_at_start(tmp_path, {"b", "c"}, write_private) == (Layout(5.0, (one,)), None, [])


def test_a_failed_write_is_said_with_the_os_error_once_and_tried_again(tmp_path):
    folder = tmp_path / "status"
    folder.mkdir()
    path = folder / layout.LAYOUT_FILE
    keeper = layout.Keeper(path, write_private)
    folder.chmod(0o500)
    try:
        said = [keeper.keep(SAVED.windows, 10.0, 10.0), keeper.keep(SAVED.windows, 11.0, 11.0)]
    finally:
        folder.chmod(0o700)
    staged = folder / f"{layout.LAYOUT_FILE}.{os.getpid()}"
    assert said == [f"layout: {path} not written: [Errno 13] Permission denied: '{staged}'", None]
    assert keeper.keep(SAVED.windows, 12.0, 12.0) is None
    assert layout.parse(path.read_bytes()) == Layout(12.0, SAVED.windows)


def test_a_tab_is_rebuilt_by_splitting_each_level_before_the_level_inside_it():
    a, b, c, d = (shell(name) for name in "abcd")
    # Two rows of two: the rows first, then each row's columns.
    assert layout.splits(Split(False, (Split(True, (a, b)), Split(True, (c, d))))) == (
        layout.SplitStep(0, False, c), layout.SplitStep(0, True, b), layout.SplitStep(1, True, d))
    # Three columns, the last of them two rows: each column splits off the one before it.
    assert layout.splits(Split(True, (a, b, Split(False, (c, d))))) == (
        layout.SplitStep(0, True, b), layout.SplitStep(1, True, c), layout.SplitStep(2, False, d))
    assert layout.splits(a) == ()


def test_a_frame_is_put_back_only_where_a_display_still_shows_it():
    laptop, external = (0.0, 0.0, 1512.0, 982.0), (1512.0, -200.0, 2560.0, 1440.0)
    assert layout.on_display((100.0, 50.0, 1200.0, 800.0), [laptop]) is True
    # Its middle on the external display, which is gone now.
    assert layout.on_display((1800.0, 100.0, 1200.0, 800.0), [laptop]) is False
    assert layout.on_display((1800.0, 100.0, 1200.0, 800.0), [laptop, external]) is True
    assert layout.on_display((100.0, 50.0, 1200.0, 800.0), []) is False


def deep(levels):
    node = {"pane": SAVED_JSON["windows"][0]["tabs"][1]["pane"]}
    for _ in range(levels):
        node = {"split": {"vertical": True, "children": [node, node]}}
    return node


@pytest.mark.parametrize("window, reason", [
    ({"frame": [0, 0, 10, 10], "tabs": []}, 'windows[0] is not the saved layout\'s shape: {"frame": [0, 0, 10, 10], "tabs": []}'),
    ({"frame": [0, 0, True, 10], "tabs": [deep(0)]}, "windows[0] is not the saved layout's shape"),
    ({"frame": [0, 0, 10, 10], "tabs": [{"split": {"vertical": True, "children": [deep(0)]}}]},
     "windows[0].tabs[0] is not the saved layout's shape"),
    ({"frame": [0, 0, 10, 10], "tabs": [{"pane": dict(deep(0)["pane"], provider="omp")}]},
     "windows[0].tabs[0] is not the saved layout's shape"),
    ({"frame": [0, 0, 10, 10], "tabs": [{"pane": dict(deep(0)["pane"], columns=0)}]},
     "windows[0].tabs[0] is not the saved layout's shape"),
    ({"frame": [0, 0, 10, 10], "tabs": [{"pane": dict(deep(0)["pane"], path="relative/dir")}]},
     "windows[0].tabs[0] is not the saved layout's shape"),
    ({"frame": [0, 0, 10, 10], "tabs": [deep(0)], "extra": 1}, "windows[0] is not the saved layout's shape"),
])
def test_anything_but_the_whole_shape_is_unusable(window, reason):
    with pytest.raises(layout.Unusable) as refused:
        layout.parse(json.dumps({"version": 1, "saved": 1.0, "windows": [window]}).encode())
    assert str(refused.value).split(":")[0] == reason.split(":")[0]
    if reason.endswith("}"):
        assert str(refused.value) == reason


def test_non_finite_numbers_and_nesting_past_the_decoder_are_unusable():
    with pytest.raises(layout.Unusable) as refused:
        layout.parse(b'{"version": 1, "saved": NaN, "windows": []}')
    assert str(refused.value) == 'the file is not the saved layout\'s shape: {"version": 1, "saved": NaN, "windows": []}'
    with pytest.raises(layout.Unusable) as refused:
        layout.parse(b'{"version": 1, "saved": 1.0, "windows": [' + b"[" * 100000 + b"]" * 100000 + b"]}")
    assert str(refused.value).startswith("not JSON: maximum recursion depth exceeded")


def test_the_offer_counts_its_windows_and_panes():
    assert layout.counts(SAVED) == {"windows": 1, "panes": 4}


def test_a_layout_that_would_not_read_back_is_never_written(tmp_path):
    keeper = layout.Keeper(tmp_path / layout.LAYOUT_FILE, write_private)
    unsized = (Window(FRAME, (shell("a", columns=0),)),)
    assert keeper.keep(unsized, 10.0, 10.0) == (
        f"layout: {tmp_path / layout.LAYOUT_FILE} not written, it would not read back: windows[0].tabs[0] is not "
        'the saved layout\'s shape: {"session": "a", "path": "/tmp", "provider": null, "conversation": null, '
        '"columns": 0, "rows": 24}')
    assert list(tmp_path.iterdir()) == []


def test_a_restart_with_every_window_still_open_offers_nothing():
    saved = Layout(1.0, (Window(FRAME, (shell("a"), Split(True, (shell("b"), shell("c"))))),
                         Window(FRAME, (shell("d"),))))
    assert layout.closed(saved, {"a", "b", "c", "d", "e"}) == ()


def test_only_a_window_with_no_pane_left_is_closed():
    gone = Window(FRAME, (Split(False, (shell("a"), shell("b"))), shell("c")))
    one_left = Window(FRAME, (shell("d"), Split(True, (shell("e"), shell("f")))))
    saved = Layout(1.0, (gone, one_left))
    assert layout.closed(saved, {"f", "x"}) == (gone,)
