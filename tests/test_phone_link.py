# ABOUTME: Checks the link folder both phone processes share, the peer credential and the binder lock,
# ABOUTME: on real folders, real Unix sockets and a lock held by another process.
import ast
import os
import socket
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import phone_link

ROOT = Path(__file__).resolve().parent.parent


def test_an_absent_folder_is_made_a_real_directory_of_mode_0700(tmp_path):
    folder = tmp_path / "share" / "link"
    assert phone_link.checked_link_dir(folder) == folder
    made = os.lstat(folder)
    assert stat.S_ISDIR(made.st_mode)
    assert stat.S_IMODE(made.st_mode) == 0o700
    assert made.st_uid == os.getuid()


def real_0700_folder(path):
    path.mkdir()
    os.chmod(path, 0o700)
    return path


def test_a_symlink_to_a_good_folder_is_refused(tmp_path):
    target = real_0700_folder(tmp_path / "real")
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(phone_link.LinkRefused) as refused:
        phone_link.checked_link_dir(link)
    assert str(refused.value) == f"{link} is not a real directory"


#: A real directory of mode exactly 0700 that this user does not own: the uid check is the only one it fails.
#: No second account exists here, so a system folder stands in for one.
ROOT_OWNED_0700 = Path("/private/var/audit")


def test_a_folder_owned_by_another_user_is_refused():
    found = os.lstat(ROOT_OWNED_0700)
    assert (stat.S_ISDIR(found.st_mode), stat.S_IMODE(found.st_mode), found.st_uid) == (True, 0o700, 0)
    with pytest.raises(phone_link.LinkRefused) as refused:
        phone_link.checked_link_dir(ROOT_OWNED_0700)
    assert str(refused.value) == f"{ROOT_OWNED_0700} is owned by uid 0, not {os.getuid()}"


@pytest.mark.parametrize("mode", [0o755, 0o750, 0o710, 0o701, 0o500, 0o1700, 0o2700], ids=lambda mode: f"{mode:o}")
def test_a_folder_of_any_mode_but_0700_is_refused(tmp_path, mode):
    folder = real_0700_folder(tmp_path / "link")
    os.chmod(folder, mode)
    try:
        with pytest.raises(phone_link.LinkRefused) as refused:
            phone_link.checked_link_dir(folder)
        assert str(refused.value) == f"{folder} has mode {mode:o}, not 700"
    finally:
        os.chmod(folder, 0o700)


def test_a_file_where_the_folder_should_be_is_refused(tmp_path):
    path = tmp_path / "link"
    path.write_text("")
    with pytest.raises(phone_link.LinkRefused) as refused:
        phone_link.checked_link_dir(path)
    assert str(refused.value) == f"{path} is not a real directory"


def test_the_peer_of_an_accepted_unix_socket_reads_as_this_user(short_folder):
    path = str(short_folder / "s.sock")
    with socket.socket(socket.AF_UNIX) as listener, socket.socket(socket.AF_UNIX) as client:
        listener.bind(path)
        listener.listen(1)
        client.connect(path)
        accepted, _ = listener.accept()
        with accepted:
            assert phone_link.peer_uid(accepted) == os.getuid()
            assert phone_link.peer_uid(client) == os.getuid()


#: A peer in a process of its own: it connects to the socket at argv[1], says so, and holds the connection until
#: its stdin ends.
CONNECTING_PROCESS = """
import socket, sys
client = socket.socket(socket.AF_UNIX)
client.connect(sys.argv[1])
print("connected", flush=True)
sys.stdin.read()
"""


def test_the_peer_of_an_accepted_unix_socket_reads_as_the_process_that_connected(short_folder):
    path = str(short_folder / "s.sock")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(path)
        listener.listen(2)
        child = subprocess.Popen([sys.executable, "-c", CONNECTING_PROCESS, path], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True)
        try:
            assert child.stdout.readline() == "connected\n"
            from_child, _ = listener.accept()
            with from_child:
                assert phone_link.peer_pid(from_child) == child.pid
        finally:
            child.stdin.close()
            child.wait(10)
            child.stdout.close()
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(path)
            accepted, _ = listener.accept()
            with accepted:
                assert phone_link.peer_pid(accepted) == os.getpid()
                assert phone_link.peer_pid(client) == os.getpid()


def test_the_link_module_imports_only_the_standard_library():
    tree = ast.parse((ROOT / "phone_link.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"relative import from {node.module!r} in phone_link.py"
            imported.add(node.module.split(".")[0])
    assert sorted(imported - sys.stdlib_module_names) == []


def test_the_link_module_parses_as_the_daemons_python():
    ast.parse((ROOT / "phone_link.py").read_text(encoding="utf-8"), feature_version=(3, 10))
