# ABOUTME: Settings shared by the whole suite: every Keychain call the tests reach
# ABOUTME: names the login keychain by path, so a spare HOME never raises a dialog.
import contextlib
import os
import plistlib
import pwd
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

#: The home folder the run started with, and the places under it that hold this machine's own state: the panel's,
#: its hooks', and that of the agents and the system it reads.
HOME_AT_START = os.path.expanduser("~")
#: This machine's homes: the one the run started with and the account's own, which a process started with no HOME
#: falls back to.
THIS_MACHINES_HOMES = tuple(dict.fromkeys((HOME_AT_START, pwd.getpwuid(os.getuid()).pw_dir)))
MACHINE_STATE = tuple(os.path.join(home, *parts) + os.sep for home in THIS_MACHINES_HOMES for parts in (
    (".claude",), (".claude.json",), (".codex",), (".omp",), (".config", "agents-sidebar"),
    (".local", "share", "agents-sidebar"), ("Library",)))
#: The home of the run: every module loaded from here on names its folders under it, and every process a test
#: starts inherits it. mise finds no install under it, and must say so, never download one.
HOME_OF_THE_RUN = os.path.realpath(tempfile.mkdtemp(prefix="home-of-the-run-"))
os.environ.update(HOME=HOME_OF_THE_RUN, MISE_EXEC_AUTO_INSTALL="false", MISE_NOT_FOUND_AUTO_INSTALL="false")
CHECKOUT = str(Path(__file__).resolve().parent.parent) + os.sep
#: Each audit event that changes a file or folder -> where its arguments name the paths it changes.
WRITES = {"open": (0,), "os.mkdir": (0,), "os.remove": (0,), "os.rmdir": (0,), "os.truncate": (0,), "os.chmod": (0,),
          "shutil.rmtree": (0,), "os.rename": (0, 1), "os.symlink": (1,), "os.link": (1,), "socket.bind": (1,)}
OPENED_TO_WRITE = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
#: Each audit event that starts a process -> where its arguments carry the program and its environment.
STARTS = {"subprocess.Popen": (0, 3), "os.posix_spawn": (0, 2), "os.exec": (0, 2)}
#: The paths refused since the last test checked, for a refusal the code under test swallowed.
refused_writes = []
#: The same for the processes refused.
refused_starts = []
#: The programs a test asked to let start in this machine's home, each by the path the code under test runs.
let_into_this_machines_home = set()


class WroteMachineState(AssertionError):
    """The test process tried to change a path under MACHINE_STATE."""


class StartedInThisMachinesHome(AssertionError):
    """The test process tried to start a process whose home is one of THIS_MACHINES_HOMES."""


def refuse_this_machines_home(event, args):
    """Refuse, before it starts, every process this one starts whose home would be this machine's: one given
    this machine's HOME, and one given none, which leaves the account's own. What a process does under its home
    is out of this process's sight, so no process a test starts gets this machine's, but a program the test
    named through lets_into_this_machines_home."""
    if event == "os.system":
        program, env = "sh", None
    elif event in STARTS:
        program, env = (args[place] for place in STARTS[event])
    else:
        return
    if os.fsdecode(program) in let_into_this_machines_home:
        return
    env = os.environ if env is None else {os.fsdecode(key): os.fsdecode(value) for key, value in dict(env).items()}
    if "HOME" not in env:
        home = "no HOME, which leaves it the account's own"
    elif os.path.realpath(env["HOME"]) in map(os.path.realpath, THIS_MACHINES_HOMES):
        home = f"HOME={env['HOME']}"
    else:
        return
    said = f"a test started {os.fsdecode(program)} with {home}: give it a home of the test's own"
    refused_starts.append(said)
    raise StartedInThisMachinesHome(said)


def refuse_machine_state(event, args):
    """Refuse, before it happens, every change this process makes under MACHINE_STATE: whichever copy of a module
    names the path, on whichever thread, and whether or not a test's own folders are still in place. A checkout
    that itself lives there (an installed one) is the suite's to write."""
    places = WRITES.get(event)
    if places is None or (event == "open" and not (isinstance(args[2], int) and args[2] & OPENED_TO_WRITE)):
        return
    for place in places:
        path = args[place]
        if not isinstance(path, (str, bytes, os.PathLike)):
            continue
        path = os.path.abspath(os.fsdecode(path))
        if (path + os.sep).startswith(MACHINE_STATE) and not path.startswith(CHECKOUT):
            refused_writes.append(path)
            raise WroteMachineState(f"a test tried to change {path}, this machine's own state: "
                                    "give the code under test a folder of the test's own")


sys.addaudithook(refuse_machine_state)
sys.addaudithook(refuse_this_machines_home)


def pytest_unconfigure(config):
    """The home of the run goes with the run. A process a test left running may still be writing under it, so a
    file that appears while the folder goes is left behind rather than failing a run that passed."""
    shutil.rmtree(HOME_OF_THE_RUN, ignore_errors=True)

import accounts  # noqa: E402

#: From the account database, not HOME: a run under a spare HOME has no
#: keychain settings, and `security` then asks in a dialog where to store an
#: item rather than failing.
LOGIN_KEYCHAIN = os.path.join(pwd.getpwuid(os.getuid()).pw_dir, "Library", "Keychains", "login.keychain-db")


@pytest.fixture
def process_with_non_utf8_argv(monkeypatch):
    """Keep a live process with a truncated UTF-8 character in its arguments."""
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    with subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(120)", b"\xe2"]) as process:
        try:
            yield
        finally:
            process.kill()


@pytest.fixture
def folder_of_the_test(tmp_path_factory):
    """The one folder the autouse fixtures below keep a test's state in. tmp_path_factory.mktemp lists the
    run's whole temp folder on every call, so eight calls a test made the suite slower the longer it got."""
    parent = tmp_path_factory.getbasetemp() / "per-test"
    parent.mkdir(exist_ok=True)
    return Path(tempfile.mkdtemp(dir=parent))


def subfolder(folder, name):
    path = folder / name
    path.mkdir()
    return path


@pytest.fixture(autouse=True)
def machine_state_untouched():
    """A test fails when anything it ran tried to change this machine's own state, also when the code that tried
    swallowed the refusal. A change tried after its test ended fails the test that follows."""
    yield
    refused = refused_writes[:]
    del refused_writes[:]
    assert not refused, f"the test process tried to change this machine's own state: {refused}"
    refused = refused_starts[:]
    del refused_starts[:]
    assert not refused, f"the test process tried to start a process in this machine's own home: {refused}"


@pytest.fixture
def lets_into_this_machines_home():
    """For code under test that hands a program no HOME on purpose, as the daemon's question to a tmux socket
    does. -> a function the test calls with that program's path, after which its start is not refused until the
    test ends. What the program does under this machine's home is then the test's to answer for."""
    yield let_into_this_machines_home.add
    let_into_this_machines_home.clear()


@pytest.fixture(autouse=True)
def links_folder_of_the_test(monkeypatch, folder_of_the_test):
    """A daemon built in a test keeps its links in the test's own folder: a new book clears the files of
    links it never knew, and this machine's own links must never be among them."""
    import links
    monkeypatch.setattr(links, "LINKS_DIR", subfolder(folder_of_the_test, "links"))


@pytest.fixture(autouse=True)
def settings_sheet_of_the_test(monkeypatch, folder_of_the_test):
    """A daemon built in a test reads its settings sheet from the test's own folder, never this machine's.
    -> the sheet's real place, for the one test that checks where the daemon and its hooks meet."""
    import sidebar
    real = sidebar.SETTINGS_FILE
    sheet = subfolder(folder_of_the_test, "settings") / "agents-sidebar-settings.json"
    for module in sidebar_modules():
        monkeypatch.setattr(module, "SETTINGS_FILE", sheet)
    return real


@pytest.fixture(autouse=True)
def prompt_history_of_the_test(monkeypatch, folder_of_the_test):
    """A daemon built in a test counts its commands' uses from a prompt history in the test's own folder, never this
    machine's, which holds every prompt typed on it. -> that file's place, which no test finds written until it
    writes it."""
    import command_use
    history = subfolder(folder_of_the_test, "claude") / "history.jsonl"
    monkeypatch.setattr(command_use, "PROMPT_HISTORY", history)
    return history


@pytest.fixture(autouse=True)
def partners_record_of_the_test(monkeypatch, folder_of_the_test):
    """A daemon built in a test keeps its partnerships in the test's own folder, never this machine's."""
    import partners
    monkeypatch.setattr(partners, "PARTNERS_FILE", subfolder(folder_of_the_test, "partners") / "partners.json")


@pytest.fixture(autouse=True)
def codex_config_of_the_test(monkeypatch, folder_of_the_test):
    """A daemon built in a test reads Codex's default model from the test's own folder, where no
    config is, never from this machine's ~/.codex."""
    import codex
    folder = subfolder(folder_of_the_test, "codex")
    monkeypatch.setattr(codex, "CONFIG", str(folder / "config.toml"))
    monkeypatch.setattr(codex, "MODELS_CACHE", str(folder / "models_cache.json"))


SIDEBAR_PY = str(Path(__file__).resolve().parent.parent / "sidebar.py")
TESTS = str(Path(__file__).resolve().parent) + os.sep


def sidebar_modules():
    """Every loaded copy of sidebar.py: the one `import sidebar` shares and the ones test files make for
    themselves with importlib, which never reach sys.modules. A test reaches another file's copy through any
    helper it imports from that file, so the copies of every loaded test file count, not the running one's alone."""
    seen = []
    for holder in list(sys.modules.values()):
        held = [holder]
        if str(getattr(holder, "__file__", None) or "").startswith(TESTS):
            held += vars(holder).values()
        for module in held:
            if isinstance(module, type(sys)) and getattr(module, "__file__", None) == SIDEBAR_PY and module not in seen:
                seen.append(module)
    return seen


@pytest.fixture(autouse=True)
def no_local_network_read(monkeypatch):
    """A test reads the local network from recorded output (tests/local_network_outputs.py), never by running this
    Mac's scutil: one that reaches it fails."""
    import phone_network

    def refused(argv, seconds, stdin):
        raise AssertionError(f"a test ran {argv}; answer it with local_network_outputs.recorded")

    monkeypatch.setattr(phone_network, "run_command", refused)


@pytest.fixture(autouse=True)
def dnssd_of_the_test(monkeypatch):
    """A gateway built in a test registers its Bonjour service with a stand-in that reaches no mDNSResponder: a turned-on
    network's interface in a test is this machine's real one. -> the stand-in, whose registrations a test reads."""
    import phone_bonjour
    from bonjour_standin import StandinDnsSd
    standin = StandinDnsSd()
    monkeypatch.setattr(phone_bonjour, "BACKEND", standin)
    yield standin
    standin.close()


@pytest.fixture(autouse=True)
def daemon_dirs_of_the_test(monkeypatch, folder_of_the_test):
    """A daemon built in a test logs and reads hook state in the test's own folders: the real
    daemon.log is this machine's record, and a test session id must never appear in it. Its notifier
    is an app the test's folder does not have, so a finish posts no notice on this machine. Its task
    notes, which its stale sweep deletes, Claude Code's settings, the Codex jobs and the endpoint file
    are the test's own as well. A gateway built in a test keeps its phone state in the test's own folder too."""
    status = subfolder(folder_of_the_test, "status")
    hook_state = subfolder(folder_of_the_test, "hook-state")
    tasks = subfolder(folder_of_the_test, "tasks")
    phone_folder = subfolder(folder_of_the_test, "phone") / "agents-sidebar"
    for module in sidebar_modules():
        monkeypatch.setattr(module, "STATUS_DIR", str(status))
        monkeypatch.setattr(module, "HOOK_STATE_DIR", str(hook_state))
        monkeypatch.setattr(module, "NOTIFIER_APP", folder_of_the_test / "Agents.app")
        monkeypatch.setattr(module, "ENDPOINT_FILE", folder_of_the_test / "endpoint.json")
        monkeypatch.setattr(module, "TASKS_DIR", str(tasks))
        monkeypatch.setattr(module, "CODEX_JOBS_DIR", str(folder_of_the_test / "codex-jobs"))
        monkeypatch.setattr(module, "CLAUDE_SETTINGS", str(folder_of_the_test / "claude-settings.json"))
    # Phone access keeps this machine's lock, pairing records and identity under ~/.config, and runs this
    # machine's Tailscale: a test has its own folder and finds only a tailscale on PATH.
    import phone_ports
    import phone_runtime
    monkeypatch.setattr(phone_runtime, "PHONE_LOCK_FILE", phone_folder / "phones.lock")
    monkeypatch.setattr(phone_runtime, "PHONE_RECORDS_FILE", phone_folder / "phones.json")
    monkeypatch.setattr(phone_runtime, "PHONE_IDENTITY_FOLDER", phone_folder / "phone-identity")
    monkeypatch.setattr(phone_ports, "TAILSCALE_PATHS", ())


@pytest.fixture(autouse=True)
def disk_with_room(monkeypatch):
    """A daemon built in a test reads a home volume with 500 GB left, never this machine's: one nearly full puts the
    low-disk warning in every frame."""
    import disk_use
    block = 4096
    left = 500 * disk_use.GB // block
    volume = os.statvfs_result((block, block, 2 * left, left, left, 0, 0, 0, 0, 255))
    monkeypatch.setattr(disk_use.os, "statvfs", lambda path: volume)


@pytest.fixture(autouse=True)
def photo_home_of_the_test(monkeypatch, folder_of_the_test):
    """Photos from the phone land under the test's own home, whose Library/Application Support is made as macOS
    makes it: the real folder holds this machine's photos, which a test must never write, sweep or delete."""
    import phone_photo
    home = subfolder(folder_of_the_test, "photo-home")
    (home / "Library" / "Application Support").mkdir(parents=True)
    monkeypatch.setattr(phone_photo, "HOME", home)
    return home


@pytest.fixture(autouse=True)
def iterm_prefs_of_the_test(monkeypatch, folder_of_the_test):
    """Every `defaults` call the tests reach, the daemon's and uninstall.sh's, names a plist in the test's own
    folder: `defaults` ignores HOME, so a spare one would still write this machine's iTerm2 settings."""
    import tabunderline
    domain = str(subfolder(folder_of_the_test, "iterm-prefs") / "com.googlecode.iterm2")
    monkeypatch.setattr(tabunderline, "DOMAIN", domain)
    monkeypatch.setenv("AGENTS_SIDEBAR_ITERM_PREFS", domain)


#: The gateway's LaunchAgent label on a real install, which no test may bootstrap, boot out or print.
PRODUCTION_GATEWAY_LABEL = "com.hexul.agents-sidebar.gateway"


@pytest.fixture(autouse=True)
def gateway_label_of_the_test(monkeypatch):
    """install.sh and uninstall.sh name the gateway's LaunchAgent by a label of the test's own, which the script
    tests' launchctl refuses to see replaced by the production one."""
    monkeypatch.setenv("AGENTS_SIDEBAR_GATEWAY_LABEL", f"com.agents-sidebar.test.{secrets.token_hex(6)}")


def iterm_prefs():
    """The test's own iTerm2 settings as their plist holds them; `defaults` adds .plist to a path domain."""
    import tabunderline
    path = Path(tabunderline.DOMAIN + ".plist")
    return plistlib.loads(path.read_bytes()) if path.exists() else {}


def refused_delete_complaint(domain):
    """What this macOS's `defaults delete` says of a domain whose folder it cannot write: two lines up to
    macOS 26, nothing on macOS 27, told apart by the "Error: " macOS 27 puts before its other complaints."""
    probe = subprocess.run(["/usr/bin/defaults", "read-type", domain + "-absent", "none"],
                           capture_output=True, text=True)
    if probe.stderr.startswith("Error: "):
        return "nothing"
    return f"Domain ({domain}) not found. Defaults have not been changed."


@pytest.fixture
def short_folder():
    """A folder whose socket paths fit sun_path's 104 bytes, which pytest's own tmp_path does not."""
    folder = Path(tempfile.mkdtemp(prefix="link-", dir="/tmp"))
    yield folder
    shutil.rmtree(folder)


@pytest.fixture
def utc(monkeypatch):
    """Start stamps read as UTC for the test, and the process clock goes back
    with the variable: tzset() reads TZ once, so restoring the variable alone
    would leave every later test in the wrong zone."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def search_list():
    listed = subprocess.run([accounts.SECURITY, "list-keychains", "-d", "user"], capture_output=True, text=True,
                            check=True).stdout
    return [line.strip().strip('"') for line in listed.splitlines() if line.strip()]


@contextlib.contextmanager
def scratch_keychain_at(path):
    """A keychain file at `path`, unlocked, out of the user's search list, deleted on the way out.

    It never locks: a keychain create-keychain makes locks after 300 s, and a locked one asks for
    its password in a dialog nobody running the tests can answer. It must exist before anything
    names it: `security` given a path that is not there looks in the login keychain instead.
    """
    searched = search_list()
    subprocess.run([accounts.SECURITY, "create-keychain", "-p", "scratch", path], check=True, capture_output=True)
    try:
        subprocess.run([accounts.SECURITY, "list-keychains", "-d", "user", "-s", *searched], check=True)
        subprocess.run([accounts.SECURITY, "set-keychain-settings", path], check=True)
        subprocess.run([accounts.SECURITY, "unlock-keychain", "-p", "scratch", path], check=True)
        info = subprocess.run([accounts.SECURITY, "show-keychain-info", path], capture_output=True, text=True)
        assert "no-timeout" in info.stdout + info.stderr, info.stdout + info.stderr
        assert os.path.exists(path), "a missing keychain path would fall through to the login keychain"
        yield path
    finally:
        subprocess.run([accounts.SECURITY, "delete-keychain", path], capture_output=True)
        assert search_list() == searched


def panel_items_in_the_login_keychain():
    """The account names of the login keychain's items under the panel's service, read from their
    attributes alone: `dump-keychain` without -d prints no secret and asks for nothing."""
    dump = subprocess.run([accounts.SECURITY, "dump-keychain", LOGIN_KEYCHAIN], capture_output=True, text=True,
                          check=True).stdout
    names = set()
    for item in dump.split("keychain: ")[1:]:
        if f'"svce"<blob>="{accounts.PANEL_SERVICE}"' in item:
            names.update(re.findall(r'"acct"<blob>="([^"]*)"', item))
    return names


@pytest.fixture(autouse=True, scope="session")
def the_machines_own_logins_survive_the_run():
    """Every item the panel keeps in the login keychain before the run is there after it. A script run
    under a spare HOME still reaches the login keychain, where a scratch store naming acct-1 names the
    machine's own login."""
    if sys.platform != "darwin":
        yield
        return
    before = {name for name in panel_items_in_the_login_keychain() if not name.startswith("test-")}
    yield
    gone = before - panel_items_in_the_login_keychain()
    assert not gone, f"the run deleted the machine's own Keychain items {sorted(gone)} under {accounts.PANEL_SERVICE}"


@pytest.fixture(autouse=True, scope="session")
def throwaway_keychain(tmp_path_factory):
    """A keychain file for anything that deletes or reads an API key, named through the variable
    uninstall.sh takes: the spare HOME shares the real keychains, and a script that named none would
    reach the machine's real keys."""
    if sys.platform != "darwin":
        yield None
        return
    with scratch_keychain_at(str(tmp_path_factory.mktemp("keychain") / "scratch.keychain-db")) as path:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("AGENTS_SIDEBAR_KEYCHAIN", path)
            yield path


@pytest.fixture
def unlocked_keychain(throwaway_keychain):
    """The session's throwaway keychain, unlocked again with its password just before a test writes
    to it: a run outlives any lock the system applies, and a locked keychain asks in a dialog."""
    subprocess.run([accounts.SECURITY, "unlock-keychain", "-p", "scratch", throwaway_keychain], check=True)
    return throwaway_keychain


@pytest.fixture(autouse=True, scope="session")
def keychain_named_by_path():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(accounts, "KEYCHAIN", LOGIN_KEYCHAIN)
        yield
