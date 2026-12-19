# ABOUTME: Checks which files and folders contribute to a session's disk figure.
# ABOUTME: Exercises the reading schedule, low-space warning and child deadline.
import os
import sys
import time

import pytest

import sidebar
import disk_use


def test_only_recent_allocated_files_count_once_under_their_top_entry(tmp_path):
    project = tmp_path / "orchard"
    cache = project / "cache"
    cache.mkdir(parents=True)
    before = project / "before"
    before.write_bytes(os.urandom(65536))
    large = tmp_path / "outside"
    large.write_bytes(os.urandom(65536))
    (project / "link").symlink_to(large)
    recent = cache / "fruit"
    recent.touch()
    time.sleep(0.02)
    recent.write_bytes(os.urandom(8192))
    (cache / "other").hardlink_to(recent)
    os.utime(recent, (1, 1))
    cutoff = recent.stat().st_ctime
    assert before.stat().st_ctime < cutoff
    allocated = recent.stat().st_blocks * 512
    alias = tmp_path / "grove"
    alias.symlink_to(project, target_is_directory=True)
    assert dict(disk_use.scan([str(alias)], cutoff)) == {
        str(alias): {"bytes": allocated, "entries": []}}


def test_only_local_projects_and_separate_scratch_folders_belong_to_a_card(tmp_path):
    home = tmp_path / "home"
    project = home / "orchard"
    base = tmp_path / "temporary"
    scratch = base / "s" / "seed" / "scratchpad"
    slug = base / "orchard"
    for path in (project, scratch, slug):
        path.mkdir(parents=True)
    session = dict(provider="claude", path=str(project), scratchpad_dir=str(scratch),
                   transcript="/projects/orchard/turn.jsonl")

    def roots(**changes):
        return disk_use.folders({**session, **changes}, home, base)

    assert roots() == (str(project), str(scratch), str(slug))
    assert roots(scratchpad_dir=str(home)) == (str(project),)
    (slug / "turn" / "scratchpad").mkdir(parents=True)
    assert roots(scratchpad_dir=str(slug / "turn" / "scratchpad")) == (str(project), str(slug))
    assert roots(path=str(home), scratchpad_dir=None) == ()
    assert roots(path=str(tmp_path), scratchpad_dir=None) == ()
    assert roots(host="summit") == roots(depth=1) == roots(provider=None) == ()


def test_the_schedule_uses_the_total_of_each_cards_folders():
    disk = disk_use.Disk()
    scratch = f"/private/tmp/claude-{os.getuid()}/s/pear/scratchpad"
    disk.readings = {"/quiet": {"bytes": 999999999}, "/busy": {"bytes": 1}, "/large": {"bytes": 1000000000},
                     "/orchard": {"bytes": 700000000}, scratch: {"bytes": 600000000}, "/failed": None}
    sessions = [dict(session_id=name, provider="claude", path="/" + name)
                for name in ("orchard", "quiet", "busy", "large", "unread", "failed")]
    sessions[0]["scratchpad_dir"] = scratch
    rows = [dict(session_id=s["session_id"], depth=0, state="working" if s["session_id"] == "busy" else "idle")
            for s in sessions]
    disk.show({}, rows, sessions, {"disk_threshold": 1}, None)
    assert disk_use.due(disk.paths, disk.readings, disk.marked) == {
        "/orchard", scratch, "/busy", "/large", "/unread", "/failed"}


def test_low_space_clears_at_ten_percent_above_the_limit():
    low = False
    states = []
    for free in (50, 49, 50, 54, 55, 52):
        low = disk_use.low_space(free * disk_use.GB, 50, low)
        states.append(low)
    assert states == [False, True, True, True, False, False]


def test_disk_follows_cpu_and_memory_and_shared_projects_are_listed_once():
    disk = disk_use.Disk()
    disk.readings = {"/orchard": {"bytes": 5000000000, "entries": [{"path": "cache", "bytes": 3000000000, "at": 120}]}}
    cpu = {"percent": 110, "top": "build"}
    memory = {"gb": 3.0, "top": "build"}
    sessions = [dict(session_id=name, window_id="garden", tab_id=name, window_index=1, tab_index=index,
                     path="/orchard", provider="openai", agent_state="working", heavy=["cpu", "memory"],
                     usage={"cpu": cpu, "memory": memory}) for index, name in enumerate(("pear", "plum"), 1)]
    frame = sidebar.snapshot(sessions)
    rows = sidebar.band(frame["groups"][0]["rows"], {"plum"}, False)
    disk.show(frame, rows, sessions, sidebar.DEFAULT_SETTINGS, 42100000000)
    row = rows[0]
    assert row["heavy"] == ["cpu", "memory", "disk"]
    assert row["usage"] == {"cpu": cpu, "memory": memory, "disk": {
        "gb": 5.0, "top": "cache", "rest_gb": 2.0,
        "paths": [{"path": "/orchard/cache", "where": "/orchard", "gb": 3.0, "at": 120}]}}
    assert frame["disk"] == {"free_gb": 42, "by": [{"session_id": "plum", "gb": 5.0}]}


@pytest.mark.asyncio
async def test_a_child_past_its_bound_leaves_no_figure_and_logs_once():
    disk = disk_use.Disk()
    lines = []
    for _ in range(2):
        result = await disk.run([sys.executable, "-c", "import time; time.sleep(60)"], lines.append, timeout=0.1)
        assert result == {}
    assert lines == ["disk reading timed out after 0.1 s"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stop", ["time.sleep(60)", "sys.exit(1)"])
async def test_an_interrupted_child_keeps_finished_folders(tmp_path, stop):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "seed").touch()
    roots = [str(first), str(second)]
    child = """
import runpy, sys, time
sys.argv = [sys.argv[1], "0", "20", sys.argv[2]]
runpy.run_path(sys.argv[0], run_name="__main__")
print('{"unfinished":', end="", flush=True)
""" + stop
    disk = disk_use.Disk()
    lines = []
    disk.readings = await disk.run([sys.executable, "-c", child, disk_use.__file__], lines.append, timeout=5,
                                   roots=roots)
    assert disk.readings == {str(first): {"bytes": 0, "entries": []}, str(second): None}
    assert disk_use.due(roots, disk.readings, set()) == {str(second)}
    assert len(lines) == 1


@pytest.mark.asyncio
async def test_a_folder_over_budget_is_skipped_until_its_last_card_closes(tmp_path):
    large, small = tmp_path / "large", tmp_path / "small"
    large.mkdir()
    small.mkdir()
    for i in range(1024):
        (large / str(i)).touch()
    (small / "seed").touch()
    disk = disk_use.Disk()
    disk.cpu_budget = 0.001
    lines = []

    def show(*paths):
        sessions = [dict(session_id=str(i), path=str(path)) for i, path in enumerate(paths)]
        rows = [dict(session_id=s["session_id"], depth=0, state="working") for s in sessions]
        disk.show({}, rows, sessions, {"disk_threshold": 0}, None)
        return rows

    show(large, large, small)
    await disk.refresh(lines.append)
    big, little = show(large, small)
    assert "usage" not in big
    assert little["usage"]["disk"]["top"] is None
    assert disk_use.due(disk.paths, disk.readings, disk.marked) == {str(small)}
    disk.cpu_budget = 20
    await disk.refresh(lines.append)
    assert "usage" not in show(large, small)[0]
    assert len(lines) == 1 and str(large) in lines[0] and "0.001" in lines[0]
    show(small)
    show(large)
    await disk.refresh(lines.append)
    assert "disk" in show(large)[0]["usage"]


@pytest.mark.asyncio
async def test_a_killed_pass_keeps_the_last_figure_and_retries_the_missed_folder_first(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (second / "seed").touch()
    # Observe the real scanner's directory opens and kill it on its second one.
    (tmp_path / "sitecustomize.py").write_text("""
import os, signal, sys
from pathlib import Path
base = Path(__file__).resolve().parent

def observe(event, args):
    if event == "os.scandir" and Path(args[0]).parent == base:
        with (base / "order").open("a") as out:
            print(Path(args[0]).name, file=out)
        if (base / "order").read_text().splitlines() == ["first", "second"]:
            os.kill(os.getpid(), signal.SIGKILL)

sys.addaudithook(observe)
""")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    disk = disk_use.Disk()
    disk.paths = {str(first), str(second)}
    disk.readings[str(second)] = {"bytes": 6400000000, "entries": [{"path": "fruit", "bytes": 6400000000, "at": 120}]}
    disk.marked.add(str(second))
    lines = []
    await disk.refresh(lines.append)
    assert disk_use.due(disk.paths, disk.readings, disk.marked) == {str(second)}
    rows = [dict(session_id=name, depth=0, state="working") for name in ("first", "second")]
    sessions = [dict(session_id=path.name, path=str(path)) for path in (first, second)]
    disk.show({}, rows, sessions, {"disk_threshold": 5}, None)
    assert rows[1]["usage"]["disk"]["gb"] == 6.4
    await disk.refresh(lines.append)
    assert (tmp_path / "order").read_text().splitlines() == ["first", "second", "second", "first"]
    assert disk.readings[str(second)] == {"bytes": 0, "entries": []}


def test_scanner_stops_inside_a_folder_when_its_parent_exits(tmp_path):
    import subprocess

    (tmp_path / "nested").mkdir()
    child = """
import os, runpy, sys, time
parent = os.getppid()
root = sys.argv[2]

def observe(event, args):
    if event != "os.scandir":
        return
    if args[0] == root:
        print("walking", file=sys.stderr, flush=True)
        while os.getppid() == parent:
            time.sleep(0.01)
    elif args[0].startswith(root + "/"):
        print("entered nested folder")

sys.addaudithook(observe)
sys.argv = [sys.argv[1], "0", "20", root]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    parent = """
import subprocess, sys
scanner = subprocess.Popen([sys.executable, "-c", *sys.argv[1:]], stderr=subprocess.PIPE)
assert scanner.stderr.readline() == b"walking\\n"
"""
    result = subprocess.run([sys.executable, "-c", parent, child, disk_use.__file__, str(tmp_path.resolve())],
                            stdout=subprocess.PIPE, timeout=4, check=True)
    assert result.stdout == b""


def test_entries_follow_the_dominant_branch_but_stop_at_metadata_or_a_split(tmp_path):
    sizes = {"cache/build/output": 52, "cache/other": 13, ".git/objects/pack": 54,
             "split/left": 28, "split/right": 29}
    block = os.urandom(1024 * 1024)
    for name, count in sizes.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as stream:
            for _ in range(count):
                stream.write(block)
    reading = dict(disk_use.scan([str(tmp_path)], 0))[str(tmp_path)]
    assert reading["entries"] == [
        {"path": "split", "bytes": 57 * len(block),
         "at": max((tmp_path / "split" / side).stat().st_ctime for side in ("left", "right"))},
        {"path": ".git", "bytes": 54 * len(block), "at": (tmp_path / ".git/objects/pack").stat().st_ctime},
        {"path": "cache/build/output", "bytes": 52 * len(block), "at": (tmp_path / "cache/build/output").stat().st_ctime},
    ]


def test_a_card_lists_the_largest_paths_across_project_and_scratchpad():
    project = os.path.expanduser("~/orchard")
    scratch = f"/private/tmp/claude-{os.getuid()}/s/pear/scratchpad"
    disk = disk_use.Disk()
    disk.readings = {
        project: {"bytes": 2200000000, "entries": [
            {"path": "build/cache", "bytes": 2000000000, "at": 120.8},
            {"path": "logs", "bytes": 90000000, "at": 125}]},
        scratch: {"bytes": 4000000000, "entries": [{"path": "stage", "bytes": 4000000000, "at": 140.2}]}}
    row = dict(session_id="s", depth=0)
    disk.show({}, [row], [dict(session_id="s", path=project, scratchpad_dir=scratch)], {"disk_threshold": 5}, None)
    assert row["usage"]["disk"] == {
        "gb": 6.2, "top": "stage", "rest_gb": 0.2, "paths": [
            {"path": scratch + "/stage", "where": scratch, "gb": 4.0, "at": 140},
            {"path": project + "/build/cache", "where": "~/orchard/build", "gb": 2.0, "at": 120}]}


@pytest.mark.asyncio
async def test_two_links_count_one_repo_until_removed_and_never_a_plain_folder(tmp_path):
    project, repo, plain = (tmp_path / name for name in ("project", "repo", "plain"))
    for folder in (project, repo, plain):
        folder.mkdir()
        (folder / "seed").write_bytes(os.urandom(65536))
    (repo / ".git").mkdir()
    for name, target in (("one", repo), ("two", repo), ("other", plain)):
        (project / name).symlink_to(target)
    disk = disk_use.Disk()

    def show():
        disk.show({}, [dict(session_id="s", depth=0, state="working")],
                  [dict(session_id="s", path=str(project))], {"disk_threshold": 1}, None)

    show()
    await disk.refresh(print)
    show()
    own = (project / "seed").stat().st_blocks * 512
    assert disk.totals["s"][1] == own + (repo / "seed").stat().st_blocks * 512
    assert disk.paths == {str(project), str(repo.resolve())}
    (project / "one").unlink()
    (project / "two").unlink()
    await disk.refresh(print)
    show()
    assert disk.totals["s"][1] == own
    assert disk.paths == {str(project)}
