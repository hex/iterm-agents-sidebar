# ABOUTME: Checks the capture helper's parts that run without the Screen Recording grant, iTerm2 or a capture.
# ABOUTME: Usage: python -m pytest -p no:cacheprovider check_capture.py; needs swiftc on PATH.
import ast
import json
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cpu_sampler import cputime_seconds  # noqa: E402
from results_dir import results_path  # noqa: E402

# Importing the iterm2 package warns of its own deprecations, in it and in the websockets version it uses; not ours.
pytestmark = [pytest.mark.filterwarnings("ignore::DeprecationWarning:iterm2.*"),
              pytest.mark.filterwarnings("ignore::DeprecationWarning:websockets.*")]

# The iTerm2 calls the layout reader may make: lists, reads and subscriptions, nothing that changes iTerm2.
READ_ONLY = {"async_list_sessions", "async_get_app", "async_get_frame", "async_get_variable",
             "async_subscribe_to_layout_change_notification", "async_get_next_update", "async_unsubscribe",
             "run_until_complete", "get_window_by_id", "FocusMonitor"}


@pytest.fixture
def results_name():
    """A fresh name in the results folder, where the scripts write, removed after the test."""
    names = []

    def make(suffix):
        names.append(f"check-{uuid.uuid4().hex}-{suffix}")
        return names[-1]
    yield make
    for name in names:
        results_path(name).unlink(missing_ok=True)


def test_encode_sizes(tmp_path):
    binary = tmp_path / "size-check"
    subprocess.run(["swiftc", "-module-cache-path", str(tmp_path / "modules"), "-o", str(binary),
                    str(HERE / "Sources" / "EncodeSize.swift"), str(HERE / "SizeCheck" / "main.swift")], check=True)
    out = subprocess.run([str(binary)], capture_output=True, text=True)
    assert (out.returncode, out.stdout) == (0, "OK 10 cases\n")


def test_helper_rules(tmp_path):
    binary = tmp_path / "helper-check"
    subprocess.run(["swiftc", "-module-cache-path", str(tmp_path / "modules"), "-o", str(binary),
                    *(str(HERE / "Sources" / name) for name in ("FrameInfo.swift", "ScratchWindow.swift", "Results.swift", "StreamClock.swift",
                                                                     "PauseSchedule.swift")),
                    str(HERE / "HelperCheck" / "main.swift")], check=True)
    out = subprocess.run([str(binary)], capture_output=True, text=True)
    assert (out.returncode, out.stdout) == (0, "OK 43 checks\n")


@pytest.mark.parametrize("text, seconds", [
    ("0:01.50", 1.5),
    ("592:14.20", 35534.2),
    ("1:02:03.50", 3723.5),
    ("2-01:00:00.00", 176400.0),
])
def test_cputime_seconds(text, seconds):
    assert cputime_seconds(text) == pytest.approx(seconds, abs=1e-9)


def test_layout_reader_calls_only_read_only_api():
    tree = ast.parse((HERE / "iterm_layout.py").read_text())
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            target = node.func
            name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", None)
            base = target.value if isinstance(target, ast.Attribute) else None
            # Only calls into the iterm2 package or on its objects; names of this script and the standard library pass.
            if name and (name.startswith("async_") or (isinstance(base, ast.Name) and base.id == "iterm2")):
                called.add(name)
    assert called - READ_ONLY == set()
    assert called >= {"async_list_sessions", "async_get_variable", "async_subscribe_to_layout_change_notification"}


def test_title_comparison_pairs_within_each_lag_and_counts_what_is_missing(results_name):
    # Each read of a title variable, alone on its line at the time its answer came; the helper's reads every ~0.1 s.
    reads = [{"kind": "title", "spec": "window:title", "wall": 100.0, "value": "a"},
             {"kind": "title", "spec": "window:title", "wall": 110.0, "value": None},
             {"kind": "title", "spec": "window:title", "wall": 120.0, "missing": "window"},
             {"kind": "title", "spec": "window:title", "wall": 130.0, "value": "a"}]
    listings = [(100.05, "b"), (100.2, "a"), (101.5, "b"), (110.12, None), (111.05, "x"), (112.1, "unlisted"),
                (120.1, "a"), (121.1, "a"), (122.05, "a"), (130.1, "b")]
    titles_name, windows_name = results_name("titles.jsonl"), results_name("windows.jsonl")
    results_path(titles_name).write_text("".join(json.dumps(read) + "\n" for read in reads))
    results_path(windows_name).write_text("".join(
        json.dumps({"kind": "windows", "wall": wall, "windows": [] if title == "unlisted" else [{"windowID": 7, "title": title}]})
        + "\n" for wall, title in listings))
    out = subprocess.run([sys.executable, str(HERE / "compare_titles.py"), titles_name, windows_name, "7"],
                         check=True, capture_output=True, text=True).stdout
    # Worked by hand: 0.1 s pairs 100.0 with 100.2, 110.0 with 110.12, 120.0 with 120.1 and 130.0 ("a") with 130.1
    # ("b"), which differ; at 1 s, 101.5 is 1.5 s after 100.0, past 1 s and its 0.15 s tolerance, so late, not
    # "differ", and 130.0 has no helper read after; at 2 s, 112.1 lists no window 7.
    assert out.splitlines() == [
        "window:title against SCWindow.title 0.1 s later: 1 same, 1 differ, 1 both absent, 1 absent in iTerm2 only, "
        "0 absent in SCWindow.title only, 0 window not listed; 0 with no helper read within 0.25 s, 0 with no helper "
        "read after; lag of the 4 pairs 0.10 to 0.20 s",
        "window:title against SCWindow.title 1 s later: 0 same, 0 differ, 0 both absent, 2 absent in iTerm2 only, "
        "0 absent in SCWindow.title only, 0 window not listed; 1 with no helper read within 1.15 s, 1 with no helper "
        "read after; lag of the 2 pairs 1.05 to 1.10 s",
        "window:title against SCWindow.title 2 s later: 0 same, 0 differ, 0 both absent, 1 absent in iTerm2 only, "
        "0 absent in SCWindow.title only, 1 window not listed; 1 with no helper read within 2.15 s, 1 with no helper "
        "read after; lag of the 2 pairs 2.05 to 2.10 s",
    ]


def write_reads(name, *reads):
    results_path(name).write_text("".join(json.dumps({"kind": "windows", "wall": n, "windows": w}) + "\n"
                                          for n, w in enumerate(reads)))


def pick(*args):
    out = subprocess.run([sys.executable, str(HERE / "pick_window.py"), *args], capture_output=True, text=True)
    return out.returncode, out.stdout, out.stderr


NOTES = {"windowID": 12, "title": "notes", "frame": [0, 25, 1440, 875]}
SCRATCH = {"windowID": 11, "title": "cm-scratch-7f3a", "frame": [10.5, -20, 1200, 800]}


def test_pick_window_new_names_only_the_window_opened_between_two_reads(results_name):
    before, after = results_name("before.jsonl"), results_name("after.jsonl")
    write_reads(before, [NOTES])
    write_reads(after, [NOTES], [NOTES, SCRATCH])
    assert pick("new", before, after, "cm-scratch-7f3a") == (
        0, "window 11, title 'cm-scratch-7f3a', at 10.5,-20,1200,800\n", "")
    # The owner's window carries the marker and the window opened between the reads does not: refused, never the
    # owner's window, as a search by title alone would pick.
    marked_notes = {**NOTES, "title": "notes cm-scratch-7f3a"}
    write_reads(before, [marked_notes])
    write_reads(after, [marked_notes, {**SCRATCH, "title": "~"}])
    assert pick("new", before, after, "cm-scratch-7f3a") == (
        1, "", "pick_window.py: window 11, the one opened between the reads, has title '~', without 'cm-scratch-7f3a'; "
               "stop before any capture\n")
    write_reads(after, [NOTES, SCRATCH, {**SCRATCH, "windowID": 14}])
    write_reads(before, [NOTES])
    assert pick("new", before, after, "cm-scratch-7f3a") == (
        1, "", "pick_window.py: 2 windows opened between the reads, windows [11, 14]; exactly one must, so read again "
               "around opening the scratch window alone\n")


def test_pick_window_frame_reads_the_kept_window_again(results_name):
    name = results_name("windows.jsonl")
    write_reads(name, [{**SCRATCH, "frame": [0, 0, 800, 600]}], [NOTES, SCRATCH])
    assert pick("frame", name, "11", "cm-scratch-7f3a") == (0, "10.5,-20,1200,800\n", "")
    write_reads(name, [NOTES])
    assert pick("frame", name, "11", "cm-scratch-7f3a") == (
        1, "", "pick_window.py: window 11 is not in the last read; it was closed, so choose the scratch window again "
               "(runbook step 4)\n")
    write_reads(name, [NOTES, {**SCRATCH, "title": "~"}])
    assert pick("frame", name, "11", "cm-scratch-7f3a") == (
        1, "", "pick_window.py: window 11's title '~' does not carry 'cm-scratch-7f3a'; stop before any capture\n")
    write_reads(name, [{**NOTES, "title": "notes cm-scratch-7f3a"}, SCRATCH])
    assert pick("frame", name, "11", "cm-scratch-7f3a") == (
        1, "", "pick_window.py: 2 of iTerm2's windows carry 'cm-scratch-7f3a' in their title, windows [12, 11]; "
               "exactly one must\n")


def test_layout_notification_is_compared_window_by_window_with_the_list_after_it():
    import iterm2.api_pb2 as api
    from iterm_layout import carried_hierarchy, compare
    notification = api.LayoutChangedNotification()
    for window_id, x in (("w1", 10), ("w2", 20)):
        window = notification.list_sessions_response.windows.add()
        window.window_id = window_id
        window.frame.origin.x, window.frame.origin.y, window.frame.size.width, window.frame.size.height = x, 0, 300, 200
    carried = carried_hierarchy(notification)
    assert carried["windows"][0] == {"window_id": "w1",
                                     "frame": {"origin": {"x": 10, "y": 0}, "size": {"width": 300, "height": 200}}}
    listed = {"windows": [carried["windows"][0], {"window_id": "w2", "frame": {}}, {"window_id": "w3"}]}
    assert compare(carried, listed) == {"same": ["w1"], "differ": ["w2"], "onlyCarried": [], "onlyListed": ["w3"]}


def test_focus_updates_become_lines():
    from iterm2.focus import (FocusUpdate, FocusUpdateActiveSessionChanged, FocusUpdateApplicationActive,
                              FocusUpdateSelectedTabChanged, FocusUpdateWindowChanged)
    from iterm_layout import focus_fields
    key = FocusUpdateWindowChanged.Reason.TERMINAL_WINDOW_BECAME_KEY
    assert [focus_fields(update) for update in (
        FocusUpdate(selected_tab_changed=FocusUpdateSelectedTabChanged("t1")),
        FocusUpdate(window_changed=FocusUpdateWindowChanged("w1", key)),
        FocusUpdate(active_session_changed=FocusUpdateActiveSessionChanged("s1")),
        FocusUpdate(application_active=FocusUpdateApplicationActive(False)),
    )] == [
        {"what": "selected_tab_changed", "tab_id": "t1"},
        {"what": "window_changed", "window_id": "w1", "event": "TERMINAL_WINDOW_BECAME_KEY"},
        {"what": "active_session_changed", "session_id": "s1"},
        {"what": "application_active", "active": False},
    ]


@pytest.mark.parametrize("name", ["../escape.jsonl", "/tmp/x.jsonl", "sub/x.jsonl", "", ".", ".."])
def test_results_go_only_in_the_results_folder(name):
    from results_dir import results_path
    with pytest.raises(SystemExit, match="not a bare file name"):
        results_path(name)


def test_results_folder_is_made_on_first_use():
    from results_dir import RESULTS, results_path
    assert results_path("x.jsonl") == HERE / "results" / "x.jsonl" and RESULTS.is_dir()


@pytest.mark.parametrize("name", ["../escape.jsonl", "/tmp/x.jsonl", "sub/x.jsonl"])
def test_run_sh_takes_only_a_bare_results_name(name):
    out = subprocess.run([str(HERE / "run.sh"), name, "grant-watch", "--seconds", "1"], capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin"})
    assert (out.returncode, out.stderr) == (2, f"run.sh: '{name}' is not a bare file name; results go in {HERE / 'results'}\n")


def cpu_samples(encoders):
    """Sampler lines for an interval from 10 to 14 s: WindowServer at 30% before it and 40% in it, the helper at 5%, and
    the encoder services given, each {pid: [(since, wall, percent)]}."""
    series = {"WindowServer": {1: [(6, 7, 30), (7, 8, 30), (8, 9, 32), (9, 10, 28), (10, 11, 40), (11, 12, 42), (12, 13, 38),
                                   (13, 14, 40), (14, 15, 31)]},
              "CaptureMeasure": {50: [(9, 10, None), (10, 11, 5), (11, 12, 6), (12, 13, 4), (13, 14, 5)]},
              "VTEncoderXPCService": encoders}
    lines = []
    for name, by_pid in series.items():
        for wall in range(7, 16):
            pids = [{"pid": pid, "percent": percent} for pid, points in by_pid.items()
                    for since, at, percent in points if at == wall]
            known = [p["percent"] for p in pids if p["percent"] is not None]
            lines.append({"kind": "sample", "name": name, "since": wall - 1, "wall": wall, "pids": pids,
                          "percent": sum(known) if known else None, "absent": not pids})
    return lines


OUR_ENCODER = {70: [(9, 10, None), (10, 11, 2), (11, 12, 2), (12, 13, 1), (13, 14, 3)]}
OTHER_ENCODER = {71: [(since, since + 1, 1) for since in range(6, 15)]}


def test_cpu_summary_counts_only_the_interval_against_a_baseline():
    from cpu_sampler import summarize
    assert summarize(cpu_samples(OUR_ENCODER), {"start": 10.0, "end": 14.0, "helperStarted": 9.5}, helper_pid=50,
                        mode="encode") == {
        "interval": {"start": 10.0, "end": 14.0, "helperStarted": 9.5},
        "CaptureMeasure": {"pid": 50, "samples": 4, "intervalMean": 5.0},
        "VTEncoderXPCService": {"status": "one service", "pid": 70, "runningBeforeHelper": False, "samples": 4, "intervalMean": 2.0},
        "WindowServer": {"baselineSamples": 4, "baselineMedian": 30.0, "samples": 4, "intervalMedian": 40.0, "overBaseline": 10.0},
        "pathPercent": 17.0,
        "path": "the helper, its encoder service, and WindowServer over its baseline",
    }


def test_cpu_summary_leaves_a_shared_encoder_unattributed():
    from cpu_sampler import summarize
    summary = summarize(cpu_samples({**OUR_ENCODER, **OTHER_ENCODER}), {"start": 10.0, "end": 14.0, "helperStarted": 9.5}, helper_pid=50,
                        mode="encode")
    assert (summary["VTEncoderXPCService"], summary["pathPercent"], summary["path"]) == (
        {"status": "shared, not attributable", "pids": [70, 71], "samples": 4, "intervalMean": 3.0}, None,
        "not summed: 2 VTEncoderXPCService processes ran in the interval, so the helper's share of them is unknown")


def test_cpu_summary_marks_an_absent_encoder_absent_not_zero():
    from cpu_sampler import summarize
    summary = summarize(cpu_samples({}), {"start": 10.0, "end": 14.0, "helperStarted": 9.5}, helper_pid=50,
                        mode="encode")
    assert (summary["VTEncoderXPCService"], summary["pathPercent"], summary["path"]) == (
        {"status": "absent", "samples": 0}, None, "not summed: no VTEncoderXPCService ran in the interval")


def test_cpu_summary_gives_no_total_when_the_encoder_service_ran_before_the_helper():
    from cpu_sampler import summarize
    summary = summarize(cpu_samples(OTHER_ENCODER), {"start": 10.0, "end": 14.0, "helperStarted": 9.5}, helper_pid=50,
                        mode="encode")
    assert (summary["VTEncoderXPCService"], summary["pathPercent"], summary["path"]) == (
        {"status": "one service", "pid": 71, "runningBeforeHelper": True, "samples": 4, "intervalMean": 1.0}, None,
        "not summed: VTEncoderXPCService 71 ran before the helper started, so its CPU may be another process's")


def test_cpu_summary_counts_a_service_seen_once_in_the_interval():
    from cpu_sampler import summarize
    summary = summarize(cpu_samples({**OUR_ENCODER, 72: [(12, 13, None)]}), {"start": 10.0, "end": 14.0, "helperStarted": 9.5},
                        helper_pid=50, mode="encode")
    assert (summary["VTEncoderXPCService"], summary["pathPercent"]) == (
        {"status": "shared, not attributable", "pids": [70, 72], "samples": 4, "intervalMean": 2.0}, None)


def test_cpu_summary_gives_no_total_without_a_sample_before_the_helper():
    from cpu_sampler import summarize
    late = [line for line in cpu_samples(OUR_ENCODER) if line["wall"] > 9.5]
    summary = summarize(late, {"start": 10.0, "end": 14.0, "helperStarted": 9.5}, helper_pid=50,
                        mode="encode")
    assert (summary["pathPercent"], summary["path"]) == (
        None, "not summed: the sampler has no sample from before the helper started, so whether a VTEncoderXPCService "
              "was already running is unknown")


def test_cpu_summary_of_content_cost_leaves_encoder_cpu_out():
    from cpu_sampler import summarize
    summary = summarize(cpu_samples(OUR_ENCODER), {"start": 10.0, "end": 14.0, "helperStarted": 9.5}, helper_pid=50,
                        mode="content-cost")
    assert (summary["VTEncoderXPCService"], summary["pathPercent"], summary["path"]) == (
        {"status": "not counted: content-cost makes no encoder"}, 10.0 + 5.0,
        "the helper, and WindowServer over its baseline; content-cost makes no encoder")


def test_cpu_summary_reads_windowserver_past_a_lone_spike():
    # Another app's one busy second, as two runs beside a synthetic encode showed (70% and 75% in one sample each, the
    # rest 1 to 8%), moves neither WindowServer's baseline nor its interval figure. By hand: the baseline's 28, 30, 30
    # and 75 have a median of 30, the interval's 38, 40, 40 and 75 one of 40, so 10 over; the means would give 7.5.
    from cpu_sampler import summarize
    lines = cpu_samples(OUR_ENCODER)
    for line in lines:
        if line["name"] == "WindowServer" and line["wall"] in (9, 12):
            line["percent"] = 75
    summary = summarize(lines, {"start": 10.0, "end": 14.0, "helperStarted": 9.5}, helper_pid=50, mode="encode")
    assert (summary["WindowServer"]["overBaseline"], summary["pathPercent"]) == (10.0, 17.0)


# The scratch window through iTerm2's API, as move_window.py sees it, and the helper's last windows read beside it: a
# main display 1169 points high, and above it a virtual one where the scratch window sits. Item 1's worked figures: an
# iTerm2 y of 2789 and a height of 1410 under that main display give the SCWindow's y of -3030.
MAIN = {"displayID": 1, "isMain": True, "cgBounds": [0, 0, 1800, 1169]}
VIRTUAL = {"displayID": 2, "isMain": False, "cgBounds": [-200, -3100, 2560, 1500]}
HELPER_READ = {"displays": [MAIN, VIRTUAL], "windows": [SCRATCH | {"frame": [100, -3030, 1200, 1410]}, NOTES]}
ITERM_SCRATCH = {"id": "pty-scratch", "title": "cm-scratch-7f3a", "frame": [100, 2789, 1200, 1410]}
ITERM_NOTES = {"id": "pty-notes", "title": "notes", "frame": [0, 269, 1440, 875]}


def move_problem(helper_read=HELPER_READ, iterm=(ITERM_SCRATCH, ITERM_NOTES), iterm_id="pty-scratch",
                 targets=([300, -3000, 1000, 800],), win_id=11, marker="cm-scratch-7f3a"):
    from move_window import move_problem as problem
    return problem(helper_read, list(iterm), win_id, marker, iterm_id, list(targets))


def test_move_window_converts_iterm2_frames_with_the_main_display_height():
    from move_window import to_cocoa, to_screen
    assert to_screen([100, 2789, 1200, 1410], 1169) == [100, -3030, 1200, 1410]
    assert to_cocoa([100, -3030, 1200, 1410], 1169) == [100, 2789, 1200, 1410]


def test_move_window_takes_the_marked_window_the_helper_read_names():
    assert move_problem() is None


def test_move_window_refuses_any_window_but_the_one_picked():
    marked_notes = ITERM_NOTES | {"title": "notes cm-scratch-7f3a"}
    assert move_problem(iterm=(ITERM_SCRATCH | {"title": "~"}, marked_notes), iterm_id="pty-notes") == (
        "iTerm2 window pty-notes carries 'cm-scratch-7f3a', but the helper's read gives that marker to window 11 "
        "at [100, -3030, 1200, 1410], and iTerm2 window pty-notes is at [0, 25, 1440, 875]")
    assert move_problem(iterm=(ITERM_SCRATCH, marked_notes)) == (
        "2 of iTerm2's windows carry 'cm-scratch-7f3a' in their title, windows ['pty-scratch', 'pty-notes']; "
        "exactly one must")
    assert move_problem(iterm_id="pty-notes") == (
        "iTerm2 window pty-notes was named, but 'cm-scratch-7f3a' is in the title of iTerm2 window pty-scratch")
    assert move_problem(helper_read=HELPER_READ | {"windows": [SCRATCH | {"frame": [100, -3029, 1200, 1410]}, NOTES]}) == (
        "iTerm2 window pty-scratch carries 'cm-scratch-7f3a', but the helper's read gives that marker to window 11 "
        "at [100, -3029, 1200, 1410], and iTerm2 window pty-scratch is at [100, -3030, 1200, 1410]")
    assert move_problem(win_id=12) == (
        "window 12's title 'notes' in the helper's read does not carry 'cm-scratch-7f3a'")
    assert move_problem(marker="cm") == "the marker 'cm' is under 8 characters, too easily in another title"


def test_move_window_keeps_the_window_on_its_display():
    assert move_problem(targets=([300, -3000, 1000, 800], [300, -900, 1000, 800])) == (
        "the step to [300, -900, 1000, 800] leaves display 2's [-200, -3100, 2560, 1500], where window 11 is")


def test_move_window_stops_when_the_window_is_not_where_it_was_left():
    from move_window import drift_problem
    assert drift_problem("pty-scratch", [300, -3000, 1000, 800], [300, -3000.4, 1000, 800], step=2) is None
    assert drift_problem("pty-scratch", [300, -3000, 1000, 800], [320, -3000, 1000, 800], step=2) == (
        "iTerm2 window pty-scratch is at [320, -3000, 1000, 800], not the [300, -3000, 1000, 800] it was left at; "
        "stopped before step 2")
