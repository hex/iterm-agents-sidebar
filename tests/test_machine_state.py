# ABOUTME: Checks that the suite cannot change this machine's own state: a daemon built through any test file's
# ABOUTME: helper keeps to the test's folder, and a change under the real home's state folders is refused.
import os
import pwd
import subprocess
import sys
from pathlib import Path

import pytest

import conftest
import sidebar
from test_rebuild import bridge


def test_a_daemon_built_through_another_files_helper_logs_in_the_tests_own_folder(monkeypatch):
    """test_rebuild builds its bridge from a copy of sidebar.py of its own, which this file never names."""
    bridge(monkeypatch, []).log("ports: read")
    lines = (Path(sidebar.STATUS_DIR) / "daemon.log").read_text().splitlines()
    assert [line.split(" ", 2)[2] for line in lines] == ["ports: read"]


def test_no_copy_of_the_daemon_names_this_machines_installed_notifier():
    """A finish in a daemon built in a test would run the installed Agents.app and post a real notice."""
    under_home = [module.NOTIFIER_APP for module in conftest.sidebar_modules()
                  if Path(conftest.HOME_AT_START) in Path(module.NOTIFIER_APP).parents]
    assert under_home == []


def test_a_change_under_the_real_homes_state_is_refused_before_it_happens():
    log = os.path.join(conftest.HOME_AT_START, ".claude", "agents-sidebar-status", "daemon.log")
    with pytest.raises(conftest.WroteMachineState) as refused:
        open(log, "a")
    assert (str(refused.value), conftest.refused_writes) == (
        f"a test tried to change {log}, this machine's own state: give the code under test a folder of the test's own",
        [log])
    conftest.refused_writes.clear()


@pytest.mark.parametrize(("event", "under_home", "rest"), [
    ("open", ".claude/settings.json", ("r", os.O_RDONLY)),
    ("open", ".claude-sessions/atlas/notes.md", ("w", os.O_WRONLY)),
    ("os.mkdir", "Documents/notes", (0o777, -1)),
])
def test_a_read_and_a_change_beside_the_state_folders_are_let_through(event, under_home, rest):
    path = os.path.join(conftest.HOME_AT_START, *under_home.split("/"))
    assert conftest.refuse_machine_state(event, (path, *rest)) is None


THIS_MACHINES_HOMES = {conftest.HOME_AT_START, pwd.getpwuid(os.getuid()).pw_dir}
SAYS_ITS_HOME = [sys.executable, "-c", "import os; print(os.path.expanduser('~'))"]


def test_a_process_a_test_starts_has_a_home_that_is_not_this_machines():
    home = subprocess.run(SAYS_ITS_HOME, capture_output=True, text=True, check=True).stdout.strip()
    assert home not in THIS_MACHINES_HOMES
    assert home == os.path.expanduser("~")


@pytest.mark.parametrize(("env", "home"), [
    ({"PATH": "/usr/bin:/bin"}, "no HOME, which leaves it the account's own"),
    ({"PATH": "/usr/bin:/bin", "HOME": conftest.HOME_AT_START}, f"HOME={conftest.HOME_AT_START}"),
])
def test_a_process_started_with_no_home_or_this_machines_is_refused_before_it_starts(env, home):
    with pytest.raises(AssertionError) as refused:
        subprocess.run(SAYS_ITS_HOME, env=env, capture_output=True)
    said = f"a test started {sys.executable} with {home}: give it a home of the test's own"
    assert (str(refused.value), conftest.refused_starts) == (said, [said])
    conftest.refused_starts.clear()


def test_a_program_the_test_names_may_start_with_no_home(lets_into_this_machines_home):
    lets_into_this_machines_home(sys.executable)
    home = subprocess.run(SAYS_ITS_HOME, env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True).stdout.strip()
    assert home == pwd.getpwuid(os.getuid()).pw_dir


def test_no_copy_of_the_daemon_keeps_a_path_under_this_machines_home():
    """Every folder and file the daemon names when it loads, not only the ones a fixture points elsewhere."""
    kept = sorted({(name, str(value)) for module in conftest.sidebar_modules() for name, value in vars(module).items()
                   if isinstance(value, (str, Path)) and str(value).startswith(tuple(home + os.sep for home in THIS_MACHINES_HOMES))
                   and not str(value).startswith(conftest.CHECKOUT)})
    assert kept == []
