# ABOUTME: install.sh's gateway step under a spare HOME with the script tests' launchctl and curl: the pinned Python,
# ABOUTME: the copy named by its content with its link to that Python, `current`, the LaunchAgent and its bootstrap.
import hashlib
import os
import plistlib
import shutil
import socket
import subprocess
import tarfile
from pathlib import Path

import pytest

import phone_link
import update
from gateway_process import GATEWAY_PYTHON
from test_gateway_imports import reached_from
from test_uninstall import REPO, loaded_jobs, pinned_runtime, run, script_env, seed_runtime

FLAGS = ("--no-statusline", "--no-codex", "--no-omp")


def share(home):
    return home / ".local" / "share" / "agents-sidebar"


def gateway_files():
    """The files the gateway's copy holds: every module phone_gateway reaches, and VERSION."""
    return sorted([f"{module}.py" for module in reached_from("phone_gateway")[0]] + ["VERSION"])


def copy_entries():
    """What a copy folder holds: the gateway's files, and `python`, its link to the runtime it runs on."""
    return sorted(gateway_files() + ["python"])


def current_copy(home):
    return share(home) / "gateway" / os.readlink(share(home) / "gateway" / "current")


def runtime_of(copy):
    """-> the sha256 of the runtime the copy's `python` link leads to, checked to be a link within the share."""
    target = os.readlink(copy / "python")
    assert target.startswith("../../python/"), target
    return target.removeprefix("../../python/")


def label():
    return os.environ["AGENTS_SIDEBAR_GATEWAY_LABEL"]


def calls(tmp_path):
    return (tmp_path / "commands.log").read_text().splitlines()


def test_an_install_copies_the_gateway_points_current_at_it_and_starts_its_launch_agent(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, *FLAGS)
    assert result.returncode == 0, result.stderr

    # One link moves code and runtime together: the copy leads to its runtime, and the runtimes have no link.
    copy = current_copy(home)
    assert sorted(path.name for path in copy.iterdir()) == copy_entries()
    assert runtime_of(copy) == pinned_runtime()[1]
    assert left_in(home)["python"] == [pinned_runtime()[1]]
    for name in gateway_files():
        assert (copy / name).read_bytes() == (REPO / name).read_bytes(), name

    plist = home / "Library" / "LaunchAgents" / f"{label()}.plist"
    log = str(home / ".claude" / "agents-sidebar-status" / "gateway.log")
    assert plistlib.loads(plist.read_bytes()) == {
        "Label": label(),
        "ProgramArguments": [str(share(home) / "gateway" / "current" / "python" / "bin" / "python3.12"), "-E", "-s",
                             str(share(home) / "gateway" / "current" / "phone_gateway.py")],
        "EnvironmentVariables": {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "SHLVL": "1"},
        "RunAtLoad": True, "KeepAlive": True, "ExitTimeOut": 5,
        "StandardOutPath": log, "StandardErrorPath": log}
    assert loaded_jobs(home) == {label(): plist.read_bytes()}
    assert [line for line in calls(tmp_path) if line.startswith(("launchctl\t", "curl\t"))] == [
        f"launchctl\tprint\tgui/{os.getuid()}/{label()}",
        f"launchctl\tbootstrap\tgui/{os.getuid()}\t{plist}"]
    assert f"  ✓ gateway     started by launchd as {label()}\n" in result.stdout


def test_launched_through_current_the_gateway_runs_on_its_copys_runtime_and_imports_from_its_copy(tmp_path):
    """Run as launchd runs it, two links deep: Python resolves both, so a later move of `current` changes neither
    where its standard library nor where its own modules come from."""
    home = tmp_path / "home"
    home.mkdir()
    built = subprocess.run([GATEWAY_PYTHON, "-c", "import sys; print(sys.base_prefix)"], capture_output=True,
                           text=True, check=True).stdout.strip()
    assert os.path.isfile(os.path.join(built, "bin", "python3.12")), f"{built} is not a python-build-standalone tree"
    runtime = share(home) / "python" / pinned_runtime()[1]
    runtime.parent.mkdir(parents=True)
    # A clone, as the install leaves an unpacked tree: the measurement needs the real thing, not a link to it.
    subprocess.run(["cp", "-cR", built, str(runtime)], check=True)
    assert run("install.sh", home, *FLAGS, runtime=False).returncode == 0
    (current_copy(home) / "probe.py").write_text("import sys\nprint(sys.prefix)\nprint(sys.path[0])\n")
    current = share(home) / "gateway" / "current"
    ran = subprocess.run([str(current / "python" / "bin" / "python3.12"), "-E", "-s", str(current / "probe.py")],
                         capture_output=True, text=True, check=True)
    assert ran.stdout.splitlines() == [os.path.realpath(runtime), os.path.realpath(current_copy(home))]


def test_the_launch_agents_log_folder_is_made_by_the_install_even_without_the_statusline(tmp_path):
    """launchd makes a missing log folder itself, but 0744, where the panel's other writers expect their own mode."""
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    status = home / ".claude" / "agents-sidebar-status"
    assert oct(status.stat().st_mode & 0o777) == "0o700"



def runtime_tarball(tmp_path, interpreter):
    """A runtime laid out as python-build-standalone's install_only tarball, whose python3.12 is `interpreter`
    -> (its file:// url, its sha256)."""
    path = tmp_path / f"runtime-{hashlib.sha256(str(interpreter).encode()).hexdigest()[:8]}.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        for folder in ("python", "python/bin"):
            entry = tarfile.TarInfo(folder)
            entry.type, entry.mode = tarfile.DIRTYPE, 0o755
            archive.addfile(entry)
        entry = tarfile.TarInfo("python/bin/python3.12")
        entry.type, entry.linkname = tarfile.SYMTYPE, str(interpreter)
        archive.addfile(entry)
    return path.as_uri(), hashlib.sha256(path.read_bytes()).hexdigest()


def pin(tmp_path, url, sha256):
    """-> the environment that makes install.sh read a pin of the test's own."""
    path = tmp_path / "runtime.pin"
    path.write_text(f"# a test's runtime\nurl {url}\nsha256 {sha256}\n")
    return {"AGENTS_SIDEBAR_RUNTIME_PIN": str(path)}


#: A Python that fails the gateway's check: macOS's own, on LibreSSL.
LIBRESSL_PYTHON = subprocess.run(["/usr/bin/python3", "-c", "import sys; print(sys.executable)"],
                                 capture_output=True, text=True, check=True).stdout.strip()


def left_in(home):
    """-> {folder: its entries} for the two folders the gateway step writes."""
    return {name: sorted(os.listdir(share(home) / name)) if (share(home) / name).exists() else None
            for name in ("python", "gateway")}


def test_a_runtime_is_fetched_once_and_found_in_place_after(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    url, sha256 = runtime_tarball(tmp_path, GATEWAY_PYTHON)
    first = run("install.sh", home, *FLAGS, runtime=False, **pin(tmp_path, url, sha256))
    assert first.returncode == 0, first.stderr
    assert f"    Python fetched into ~/.local/share/agents-sidebar/python/{sha256}\n" in first.stdout
    assert os.readlink(share(home) / "python" / sha256 / "bin" / "python3.12") == str(GATEWAY_PYTHON)
    assert runtime_of(current_copy(home)) == sha256
    second = run("install.sh", home, *FLAGS, runtime=False, **pin(tmp_path, url, sha256))
    assert second.returncode == 0, second.stderr
    assert "fetched" not in second.stdout
    assert len([line for line in calls(tmp_path) if line.startswith("curl\t") and url in line.split("\t")]) == 1
    assert left_in(home)["python"] == [sha256]


def test_a_tarball_of_another_sha256_is_never_unpacked_and_fails_the_install(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    url, sha256 = runtime_tarball(tmp_path, GATEWAY_PYTHON)
    result = run("install.sh", home, *FLAGS, runtime=False, **pin(tmp_path, url, "0" * 64))
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == f"error: gateway: {url} has sha256 {sha256}, not {'0' * 64}"
    assert [line for line in calls(tmp_path) if line.startswith("tar\t-x")] == []
    assert left_in(home) == {"python": [], "gateway": []}
    assert loaded_jobs(home) == {}


def test_a_fetch_that_fails_fails_the_install_with_curls_words(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    missing = tmp_path / "no-such-runtime.tar.gz"
    result = run("install.sh", home, *FLAGS, runtime=False, **pin(tmp_path, missing.as_uri(), "0" * 64))
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == (
        f"error: gateway: could not fetch {missing.as_uri()}: curl: (37) Couldn't open file {missing}")
    assert left_in(home) == {"python": [], "gateway": []}
    assert loaded_jobs(home) == {}


def test_the_pin_the_checkout_ships_is_fetched_over_https_only(tmp_path):
    """file:// serves the tests' own pins alone; a tarball whose sha256 matches would install were it allowed."""
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    url, sha256 = runtime_tarball(tmp_path, GATEWAY_PYTHON)
    (here / "gateway-runtime.pin").write_text(f"url {url}\nsha256 {sha256}\n")
    result = run(str(here / "install.sh"), home, *FLAGS, runtime=False)
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == f'error: gateway: could not fetch {url}: curl: (1) Protocol "file" disabled'
    assert left_in(home) == {"python": [], "gateway": []}


def test_a_runtime_that_fails_its_check_is_never_kept(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    url, sha256 = runtime_tarball(tmp_path, LIBRESSL_PYTHON)
    result = run("install.sh", home, *FLAGS, runtime=False, **pin(tmp_path, url, sha256))
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == (
        "error: gateway: the gateway's Python failed its check: AssertionError: no TLS 1.3")
    assert left_in(home) == {"python": [], "gateway": []}
    assert loaded_jobs(home) == {}


def test_a_failed_gateway_step_leaves_the_installed_gateway_as_it_was(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    before = (left_in(home), os.readlink(share(home) / "gateway" / "current"), loaded_jobs(home))
    url, sha256 = runtime_tarball(tmp_path, LIBRESSL_PYTHON)
    result = run("install.sh", home, *FLAGS, runtime=False, **pin(tmp_path, url, sha256))
    assert result.returncode == 1
    assert (left_in(home), os.readlink(share(home) / "gateway" / "current"), loaded_jobs(home)) == before


def checkout(tmp_path):
    """A copy of this checkout's files, without its tests and docs, whose modules a test may change."""
    here = tmp_path / "checkout"
    shutil.copytree(REPO, here, ignore=shutil.ignore_patterns(".git", ".claude", ".cs", "tests", "docs", "phone-app",
                                                              "__pycache__"))
    return here


def copies(home):
    """-> the copy folders' names: every entry but `current` and the dot files beside them."""
    return [name for name in left_in(home)["gateway"] if name != "current" and not name.startswith(".")]


def everything_under(*folders):
    """-> {path: what it holds} for every entry under `folders`: a file's bytes, a link's target, or a folder."""
    found = {}
    for folder in folders:
        for root, names, files in os.walk(folder):
            for name in names + files:
                path = os.path.join(root, name)
                found[path] = (("link", os.readlink(path)) if os.path.islink(path) else
                               "folder" if os.path.isdir(path) else Path(path).read_bytes())
    return found


def test_a_gateway_that_cannot_be_fetched_fails_the_install_before_it_writes_anything(tmp_path):
    """The fetch is the install's one network step and its likeliest failure: it comes first, so a failed one
    leaves the panel that was installed whole, its stub, hook plugin and daemon included."""
    home = tmp_path / "home"
    home.mkdir()
    installed = checkout(tmp_path)
    assert run(str(installed / "install.sh"), home, *FLAGS, TEST_ITERM="1").returncode == 0
    release = tmp_path / "release"
    shutil.copytree(installed, release)
    (release / "plugin" / "release-marker").write_text("from the release being installed\n")
    before = everything_under(home, tmp_path / "launchd")
    (tmp_path / "commands.log").unlink()

    missing = tmp_path / "no-such-runtime.tar.gz"
    result = run(str(release / "install.sh"), home, *FLAGS, runtime=False, TEST_ITERM="1",
                 **pin(tmp_path, missing.as_uri(), "0" * 64))
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == (
        f"error: gateway: could not fetch {missing.as_uri()}: curl: (37) Couldn't open file {missing}")
    assert everything_under(home, tmp_path / "launchd") == before
    assert [line.split("\t")[0] for line in calls(tmp_path)] == ["sysctl", "curl"]


def append_to_module(copy):
    with open(copy / "phone_qr.py", "a") as module:
        module.write("DAMAGED = True\n")


def lead_to_another_runtime(copy):
    """The copy's python link moved to a runtime that passes the check as well, but is not the one in its name."""
    seed_runtime(copy.parents[4], "e" * 64)
    (copy / "python").unlink()
    (copy / "python").symlink_to(f"../../python/{'e' * 64}")


@pytest.mark.parametrize("damage", [
    lambda copy: (copy / "VERSION").unlink(),
    append_to_module,
    lambda copy: (copy / "VERSION").write_text(""),
    lambda copy: (copy / "python").unlink(),
    lead_to_another_runtime,
], ids=["a file deleted", "a module that still imports changed", "VERSION emptied", "its python link deleted",
        "its python link moved"])
def test_a_copy_damaged_since_its_install_is_made_whole_again(tmp_path, damage):
    """A copy is trusted only while its content still gives its name: one missing a file fails launchd's every
    start, and one changed since its install runs other code than the name says."""
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    copy = current_copy(home)
    damage(copy)
    again = run("install.sh", home, *FLAGS)
    assert again.returncode == 0, again.stderr
    assert current_copy(home) == copy
    assert sorted(os.listdir(copy)) == copy_entries()
    assert {name: (copy / name).read_bytes() for name in gateway_files()} == {
        name: (REPO / name).read_bytes() for name in gateway_files()}
    assert runtime_of(copy) == pinned_runtime()[1]
    assert sorted(os.listdir(share(home) / "gateway")) == sorted([copy.name, "current"])


def test_a_module_that_fails_to_import_on_the_runtime_fails_the_install(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    with open(here / "phone_qr.py", "a") as module:
        module.write("import a_module_no_runtime_has\n")
    result = run(str(here / "install.sh"), home, *FLAGS)
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == ("error: gateway: the gateway's Python failed its check: "
                                              "ModuleNotFoundError: No module named 'a_module_no_runtime_has'")
    assert left_in(home) == {"python": [pinned_runtime()[1]], "gateway": []}
    assert os.listdir(home) == [".local"]


def test_what_a_killed_install_left_part_way_goes_with_the_next_install(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    before = left_in(home)
    (share(home) / "python" / ".staging.4242" / "unpacked").mkdir(parents=True)
    (share(home) / "python" / ".staging.4242" / "python.tar.gz").write_bytes(b"half a download")
    (share(home) / "gateway" / ".staging.4242").mkdir()
    (share(home) / "gateway" / ".staging.4242" / "VERSION").write_text("half a copy\n")
    (share(home) / "gateway" / ".staging.4242.plist").write_text("a plist never moved into place\n")
    (share(home) / "gateway" / ".current.4242").symlink_to(before["gateway"][0])
    again = run("install.sh", home, *FLAGS)
    assert again.returncode == 0, again.stderr
    assert left_in(home) == before


def test_identical_content_shares_one_copy_and_a_changed_module_gets_its_own(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    first = os.readlink(share(home) / "gateway" / "current")
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    assert (copies(home), os.readlink(share(home) / "gateway" / "current")) == ([first], first)

    with open(here / "phone_qr.py", "a") as module:
        module.write("# changed, VERSION as it was\n")
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    second = os.readlink(share(home) / "gateway" / "current")
    assert second != first
    assert sorted(copies(home)) == sorted([first, second])
    # The link moved by a rename: none of it went into the folder it led to.
    assert sorted(os.listdir(share(home) / "gateway" / first)) == copy_entries()
    assert (share(home) / "gateway" / second / "phone_qr.py").read_text().endswith("# changed, VERSION as it was\n")


@pytest.mark.parametrize("running", [None, "f" * 64], ids=["no gateway named", "a gateway named from a missing copy"])
def test_only_the_current_copy_and_the_one_before_are_kept_with_the_runtimes_they_lead_to(tmp_path, running):
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    if running is not None:
        (share(home) / "gateway").mkdir(parents=True)
        (share(home) / "gateway" / ".running").write_text(f"{running}\n")
    url = pinned_runtime()[0]
    targets = []
    for turn, sha256 in enumerate(("a" * 64, "b" * 64, "c" * 64)):
        seed_runtime(home, sha256)
        with open(here / "phone_qr.py", "a") as module:
            module.write(f"# turn {turn}\n")
        result = run(str(here / "install.sh"), home, *FLAGS, runtime=False, **pin(tmp_path, url, sha256))
        assert result.returncode == 0, result.stderr
        targets.append(os.readlink(share(home) / "gateway" / "current"))
        # An install of the same content again moves nothing, so the copy a gateway not yet restarted runs from stays.
        again = run(str(here / "install.sh"), home, *FLAGS, runtime=False, **pin(tmp_path, url, sha256))
        assert again.returncode == 0, again.stderr
        assert sorted(copies(home)) == sorted(targets[-2:])
    assert left_in(home)["python"] == ["b" * 64, "c" * 64]
    assert runtime_of(current_copy(home)) == "c" * 64
    assert sorted(copies(home)) == sorted(targets[1:])


@pytest.mark.parametrize("changes", [("pin", "module"), ("module", "pin")], ids=["pin first", "module first"])
def test_a_runtime_goes_only_with_the_last_copy_that_leads_to_it(tmp_path, changes):
    """Two releases with no restart between them: the gateway still runs from the copy current led to at first, as
    its `.running` says, so that copy and its runtime stay."""
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    url = pinned_runtime()[0]
    sha256 = "a" * 64
    seed_runtime(home, sha256)
    assert run(str(here / "install.sh"), home, *FLAGS, runtime=False, **pin(tmp_path, url, sha256)).returncode == 0
    first = os.readlink(share(home) / "gateway" / "current")
    (share(home) / "gateway" / ".running").write_text(f"{first}\n")
    targets = [first]
    for turn, change in enumerate(changes):
        if change == "pin":
            sha256 = "b" * 64
            seed_runtime(home, sha256)
        else:
            with open(here / "phone_qr.py", "a") as module:
                module.write(f"# turn {turn}\n")
        result = run(str(here / "install.sh"), home, *FLAGS, runtime=False, TEST_GATEWAY_ANSWERS="1",
                     **pin(tmp_path, url, sha256))
        assert result.returncode == 0, result.stderr
        assert ("  ✓ gateway     running; it moves to this copy when the panel next starts, or within 30 s while "
                "no panel runs\n") in result.stdout
        assert left_in(home)["python"] == sorted({runtime_of(share(home) / "gateway" / copy) for copy in copies(home)})
        targets.append(os.readlink(share(home) / "gateway" / "current"))
    assert sorted(copies(home)) == sorted(targets)
    assert runtime_of(share(home) / "gateway" / first) == "a" * 64
    assert left_in(home)["python"] == ["a" * 64, "b" * 64]


def test_a_new_pin_alone_gives_a_new_copy_that_runs_on_the_new_runtime(tmp_path):
    """The copy's name covers the runtime: a release that changes only the pin still moves current, so the gateway
    restarts, through the copy's link, onto the new Python."""
    home = tmp_path / "home"
    home.mkdir()
    url = pinned_runtime()[0]
    seed_runtime(home, "a" * 64)
    assert run("install.sh", home, *FLAGS, runtime=False, **pin(tmp_path, url, "a" * 64)).returncode == 0
    first = os.readlink(share(home) / "gateway" / "current")
    seed_runtime(home, "b" * 64)
    moved = run("install.sh", home, *FLAGS, runtime=False, TEST_GATEWAY_ANSWERS="1", **pin(tmp_path, url, "b" * 64))
    assert moved.returncode == 0, moved.stderr
    assert os.readlink(share(home) / "gateway" / "current") != first
    assert runtime_of(current_copy(home)) == "b" * 64
    assert ("  ✓ gateway     running; it moves to this copy when the panel next starts, or within 30 s while "
            "no panel runs\n") in moved.stdout


def test_an_apple_silicon_mac_gets_the_gateway_whatever_architecture_the_install_runs_under(tmp_path):
    """hw.optional.arm64 is the hardware's, so it reads 1 under a Rosetta shell too, where uname -m reads x86_64."""
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, *FLAGS, TEST_ARM64="1")
    assert result.returncode == 0, result.stderr
    assert f"  ✓ gateway     started by launchd as {label()}\n" in result.stdout
    assert "sysctl\t-n\thw.optional.arm64" in calls(tmp_path)


@pytest.mark.parametrize("arm64", ["0", "unknown"], ids=["intel", "intel without the key"])
def test_a_mac_without_a_pinned_build_skips_the_gateway_and_installs_the_rest(tmp_path, arm64):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, *FLAGS, runtime=False, TEST_ARM64=arm64)
    assert result.returncode == 0, result.stderr
    assert "  - gateway     no pinned Python for an Intel Mac, so no phone access on this Mac\n" in result.stdout
    assert [line for line in calls(tmp_path) if line.startswith(("launchctl\t", "curl\t"))] == []
    assert left_in(home) == {"python": None, "gateway": None}
    assert (home / "Library" / "Application Support" / "iTerm2" / "Scripts" / "AutoLaunch" / "agents_sidebar.py").exists()


def launchctl_calls(tmp_path):
    return [line.split("\t")[1] for line in calls(tmp_path) if line.startswith("launchctl\t")]


def test_a_loaded_gateway_with_the_same_plist_is_left_running(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    jobs = loaded_jobs(home)
    (tmp_path / "commands.log").unlink()
    again = run(str(here / "install.sh"), home, *FLAGS, TEST_GATEWAY_ANSWERS="1")
    assert again.returncode == 0, again.stderr
    assert launchctl_calls(tmp_path) == ["print"]
    assert hello_calls(tmp_path, home) == 1
    assert "  ✓ gateway     already running\n" in again.stdout
    assert loaded_jobs(home) == jobs

    with open(here / "phone_qr.py", "a") as module:
        module.write("# changed\n")
    (tmp_path / "commands.log").unlink()
    moved = run(str(here / "install.sh"), home, *FLAGS, TEST_GATEWAY_ANSWERS="1")
    assert moved.returncode == 0, moved.stderr
    assert launchctl_calls(tmp_path) == ["print"]
    assert ("  ✓ gateway     running; it moves to this copy when the panel next starts, or within 30 s while "
            "no panel runs\n") in moved.stdout


def hello_calls(folder, home):
    """-> how many times the install asked gateway.sock for /hello, `folder` holding its commands' log."""
    asked = f"curl\t-q\t-sf\t--max-time\t3\t--unix-socket\t{share(home) / 'link' / 'gateway.sock'}\t-o\t/dev/null\t" \
            f"http://localhost/hello"
    return (folder / "commands.log").read_text().splitlines().count(asked)


def leave_socket(home, state):
    """gateway.sock under `home` as `state` says: "missing", or "stale", a socket file nothing listens on, as a
    gateway that was killed leaves it. curl reads either as exit 7, as measured."""
    if state == "stale":
        folder = phone_link.checked_link_dir(share(home) / "link")
        with socket.socket(socket.AF_UNIX) as stale:
            stale.bind(str(folder / "gateway.sock"))


NOT_ANSWERING = "it did not answer on ~/.local/share/agents-sidebar/link/gateway.sock"


@pytest.mark.parametrize("state", ["missing", "stale"])
@pytest.mark.parametrize("copy", ["same copy", "changed copy"])
def test_a_loaded_gateway_with_nothing_on_its_socket_is_restarted_where_current_leads(tmp_path, short_folder, copy,
                                                                                       state):
    """As one waiting after a start it could not make: an install after the repair brings it back, whether or not
    its copy changed. A HOME short enough for the socket's path, so curl's connect is really refused."""
    home = short_folder / "home"
    home.mkdir()
    here = checkout(tmp_path)
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    jobs = loaded_jobs(home)
    first = os.readlink(share(home) / "gateway" / "current")
    leave_socket(home, state)
    if copy == "changed copy":
        with open(here / "phone_qr.py", "a") as module:
            module.write("# changed\n")
    (short_folder / "commands.log").unlink()
    again = run(str(here / "install.sh"), home, *FLAGS, TEST_GATEWAY_ANSWERS="after-kickstart")
    assert again.returncode == 0, again.stderr
    assert [line for line in calls(short_folder) if line.startswith("launchctl\t")] == [
        f"launchctl\tprint\tgui/{os.getuid()}/{label()}", f"launchctl\tkickstart\t-k\tgui/{os.getuid()}/{label()}"]
    assert hello_calls(short_folder, home) == 2
    assert f"  ✓ gateway     restarted by launchd: {NOT_ANSWERING}\n" in again.stdout
    assert loaded_jobs(home) == jobs
    assert (os.readlink(share(home) / "gateway" / "current") == first) == (copy == "same copy")


def test_a_restarted_gateway_that_still_does_not_answer_is_warned_of_and_the_install_succeeds(tmp_path,
                                                                                               short_folder):
    """A refusal the gateway logs is not the install's failure: it says where to read it."""
    home = short_folder / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    (short_folder / "commands.log").unlink()
    again = run("install.sh", home, *FLAGS)
    assert again.returncode == 0, again.stderr
    assert launchctl_calls(short_folder) == ["print", "kickstart"]
    # Once before the restart, and 20 times after it, 0.25 s apart.
    assert hello_calls(short_folder, home) == 21
    assert (f"  ! gateway     restarted by launchd, and it still does not answer on "
            f"~/.local/share/agents-sidebar/link/gateway.sock (curl exit 7); "
            f"~/.claude/agents-sidebar-status/gateway.log says why\n") in again.stderr
    assert "restarted by launchd: " not in again.stdout


def test_a_probe_that_cannot_tell_leaves_the_gateway_running(tmp_path):
    """Under pytest's own long tmp_path the socket's path is over the 104 bytes sun_path holds, and curl ends in
    exit 6, as measured: neither an answer nor a refused connect."""
    home = tmp_path / "home"
    home.mkdir()
    assert len(str(share(home) / "link" / "gateway.sock")) > 104
    assert run("install.sh", home, *FLAGS).returncode == 0
    (tmp_path / "commands.log").unlink()
    again = run("install.sh", home, *FLAGS)
    assert again.returncode == 0, again.stderr
    assert launchctl_calls(tmp_path) == ["print"]
    assert hello_calls(tmp_path, home) == 1
    assert ("  ! gateway     left as it runs: asking ~/.local/share/agents-sidebar/link/gateway.sock for /hello ended "
            "in curl exit 6, so whether it answers is unknown\n") in again.stderr


def test_a_restart_launchd_refuses_fails_the_install_with_its_words(short_folder):
    home = short_folder / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    refused = run("install.sh", home, *FLAGS, TEST_KICKSTART_ERROR="Could not kickstart service: 5: Input/output error")
    assert refused.returncode == 1
    assert refused.stderr.splitlines()[-1] == (
        f"error: gateway: launchctl kickstart -k {label()}: Could not kickstart service: 5: Input/output error")


def test_a_loaded_gateway_whose_plist_changed_is_booted_out_waited_for_and_bootstrapped_again(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    plist = home / "Library" / "LaunchAgents" / f"{label()}.plist"
    written = plist.read_bytes()
    plist.write_bytes(written.replace(b"<integer>5</integer>", b"<integer>9</integer>"))
    (tmp_path / "commands.log").unlink()
    result = run("install.sh", home, *FLAGS, TEST_STOP_PRINTS="3")
    assert result.returncode == 0, result.stderr
    # Bootstrap fails while the old job is still stopping, as measured, so the install waits it out first.
    assert launchctl_calls(tmp_path) == ["print", "bootout", "print", "print", "print", "print", "bootstrap"]
    assert "  ✓ gateway     restarted by launchd as " + label() + "\n" in result.stdout
    assert plist.read_bytes() == written
    assert loaded_jobs(home) == {label(): written}


REFUSED = "Bootstrap failed: 5: Input/output error"


def released(tmp_path, loaded):
    """Two installs from a checkout of the test's own, then a release's change to one module, its plist an older
    release's (no newline at its end) and, when `loaded`, launchd's job too -> (checkout, plist path, what it held,
    the state an install that fails must leave)."""
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    with open(here / "phone_qr.py", "a") as module:
        module.write("# the release before\n")
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    plist = home / "Library" / "LaunchAgents" / f"{label()}.plist"
    older = plist.read_bytes().replace(b"<integer>5</integer>", b"<integer>9</integer>").rstrip(b"\n")
    plist.write_bytes(older)
    job = tmp_path / "launchd" / f"{label()}.plist"
    if loaded:
        job.write_bytes(older)
    else:
        job.unlink()
    with open(here / "phone_qr.py", "a") as module:
        module.write("# this release\n")
    return here, plist, older, as_left(home, plist)


def as_left(home, plist):
    """-> where current leads, the plist's bytes, launchd's jobs, and the copies there are."""
    return (os.readlink(share(home) / "gateway" / "current"), plist.read_bytes() if plist.exists() else None,
            loaded_jobs(home), copies(home))


def test_a_bootstrap_refused_with_no_gateway_loaded_leaves_the_install_before_it(tmp_path):
    here, plist, older, before = released(tmp_path, loaded=False)
    home = tmp_path / "home"
    result = run(str(here / "install.sh"), home, *FLAGS, TEST_BOOTSTRAP_ERROR=REFUSED)
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == f"error: gateway: launchctl bootstrap {label()}: {REFUSED}"
    current, kept_plist, jobs, left = as_left(home, plist)
    # The copies before it all stay, its own too: nothing is pruned until a bootstrap succeeds.
    assert (current, kept_plist, jobs) == before[:3] == (before[0], older, {})
    assert set(before[3]) < set(left) and len(left) == len(before[3]) + 1


def test_a_bootstrap_refused_in_place_of_a_running_gateway_starts_that_gateway_again(tmp_path):
    here, plist, older, before = released(tmp_path, loaded=True)
    home = tmp_path / "home"
    (tmp_path / "commands.log").unlink()
    result = run(str(here / "install.sh"), home, *FLAGS, TEST_BOOTSTRAP_ERROR=REFUSED, TEST_BOOTSTRAP_REFUSALS="1")
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == f"error: gateway: launchctl bootstrap {label()}: {REFUSED}"
    assert launchctl_calls(tmp_path) == ["print", "bootout", "print", "print", "print", "bootstrap", "bootstrap"]
    assert as_left(home, plist)[:3] == before[:3] == (before[0], older, {label(): older})


def test_a_gateway_that_cannot_start_again_either_is_said_so_and_the_next_install_starts_it(tmp_path):
    here, plist, older, before = released(tmp_path, loaded=True)
    home = tmp_path / "home"
    result = run(str(here / "install.sh"), home, *FLAGS, TEST_BOOTSTRAP_ERROR=REFUSED)
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == (
        f"error: gateway: launchctl bootstrap {label()}: {REFUSED}; nor did the gateway that ran before start "
        f"again: {REFUSED}; no gateway runs until ./install.sh succeeds")
    assert as_left(home, plist)[:3] == (before[0], older, {})

    again = run(str(here / "install.sh"), home, *FLAGS)
    assert again.returncode == 0, again.stderr
    assert f"  ✓ gateway     started by launchd as {label()}\n" in again.stdout
    assert os.readlink(share(home) / "gateway" / "current") != before[0]
    assert loaded_jobs(home) == {label(): plist.read_bytes()} and plist.read_bytes() != older


@pytest.mark.parametrize("process, said", [
    ("", "the gateway that ran before is still running"),
    ("gone", "no gateway is running"),
], ids=["still running", "process gone"])
def test_a_gateway_still_loaded_long_after_its_bootout_fails_the_install_before_it_changes_anything(
        tmp_path, process, said):
    here, plist, older, before = released(tmp_path, loaded=True)
    home = tmp_path / "home"
    result = run(str(here / "install.sh"), home, *FLAGS, TEST_STOP_PRINTS="1000", TEST_STOPPING_PROCESS=process)
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == (f"error: gateway: {label()} was still loaded 10 s after its bootout; "
                                              f"{said}")
    # Booted out, and still stopping when the install gave up: launchd holds no job of that plist any more.
    assert as_left(home, plist)[:3] == (before[0], older, {})


def test_a_current_link_that_cannot_move_beside_a_running_gateway_leaves_that_gateway_alone(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    here = checkout(tmp_path)
    assert run(str(here / "install.sh"), home, *FLAGS).returncode == 0
    plist = home / "Library" / "LaunchAgents" / f"{label()}.plist"
    before = as_left(home, plist)
    with open(here / "phone_qr.py", "a") as module:
        module.write("# this release\n")
    env = script_env(home)
    # After the harness wrote its commands: an mv that refuses the rename over the link.
    refusing = tmp_path / "commands" / "mv"
    refusing.write_text('#!/bin/bash\nif [ "$1" = -h ]; then echo "mv: rename refused" >&2; exit 1; fi\nexec /bin/mv "$@"\n')
    refusing.chmod(0o755)
    result = subprocess.run(["bash", "-c", 'enable -n kill; script=$1; shift; source "$script" "$@"', "bash",
                             str(here / "install.sh"), *FLAGS], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == f"error: gateway: could not move {share(home) / 'gateway' / 'current'}"
    assert as_left(home, plist)[:3] == before[:3]


def test_a_bootstrap_launchd_refuses_fails_the_install_with_its_words(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run("install.sh", home, *FLAGS, TEST_BOOTSTRAP_ERROR=REFUSED)
    assert result.returncode == 1
    assert result.stderr.splitlines()[-1] == f"error: gateway: launchctl bootstrap {label()}: {REFUSED}"
    assert not os.path.lexists(share(home) / "gateway" / "current")
    assert not (home / "Library" / "LaunchAgents" / f"{label()}.plist").exists()


def test_an_update_whose_gateway_step_fails_shows_why(tmp_path, monkeypatch):
    """An Update runs install.sh in the daemon, which has no terminal: the gateway's reason is what it shows."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text("{}")
    url, sha256 = runtime_tarball(tmp_path, LIBRESSL_PYTHON)
    for name, value in script_env(home, **pin(tmp_path, url, sha256)).items():
        monkeypatch.setenv(name, value)
    shown = update._install(REPO)
    assert shown is not None
    assert shown.splitlines()[-1] == "error: gateway: the gateway's Python failed its check: AssertionError: no TLS 1.3"


def test_gateway_copy_contains_both_voice_modules(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert run("install.sh", home, *FLAGS).returncode == 0
    for name in ("phone_voice.py", "phone_voice_records.py"):
        assert (current_copy(home) / name).read_bytes() == (REPO / name).read_bytes()
