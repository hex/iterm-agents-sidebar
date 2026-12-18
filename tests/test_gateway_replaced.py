# ABOUTME: A gateway started from an installed copy names it in gateway/.running, and stops for launchd to start it
# ABOUTME: again once install.sh moves `current`: on /hello and on presence's reconnect. A checkout's does neither.
import asyncio
import json
import os
import shutil
import subprocess

import pytest

import phone_link
import phone_records
import sidebar
from gateway_peer import daemon_at, until
from gateway_process import GATEWAY_PYTHON, ROOT, Gateway, link_folder, lock_retry, production_gateway, spare_home
from test_gateway_imports import reached_from

VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
WAITING = "gateway: gateway.lock is held by another gateway; trying it again every 30 s"


def gateway_root(home):
    return home / ".local" / "share" / "agents-sidebar" / "gateway"


def installed_copy(home, name):
    """The gateway's modules and VERSION copied to gateway/<name>/, as install.sh lays a copy out."""
    folder = gateway_root(home) / name
    folder.mkdir(parents=True)
    for module in reached_from("phone_gateway")[0]:
        shutil.copy2(ROOT / f"{module}.py", folder / f"{module}.py")
    shutil.copy2(ROOT / "VERSION", folder / "VERSION")
    return folder


def point_current(home, name):
    """Moves gateway/current to gateway/<name> in one rename, as install.sh does."""
    staged = gateway_root(home) / "current.staged"
    staged.symlink_to(name)
    os.replace(staged, gateway_root(home) / "current")


def installed_gateway(home, env=None):
    """The gateway as its LaunchAgent runs it: through the `current` link."""
    return Gateway(home, [str(gateway_root(home) / "current" / "phone_gateway.py")], env)


def replaced_line(home, before, after):
    return (f"gateway: {gateway_root(home) / 'current'} now leads to {after.resolve()}, not {before.resolve()}; "
            f"stopping for launchd to start that copy")


def assert_stopped_cleanly(home, gateway, folder):
    assert gateway.ended() == 0
    assert not (folder / "gateway.sock").exists()
    lock = phone_records.take_lock(home / ".config" / "agents-sidebar" / "phones.lock")
    assert isinstance(lock, phone_records.HeldLock)
    lock.release()


@pytest.mark.asyncio
async def test_a_moved_current_link_stops_the_gateway_after_it_answers_the_daemons_hello():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        first = installed_copy(home, "first")
        point_current(home, "first")
        async with daemon_at(folder) as env:
            gateway = installed_gateway(home)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=folder)
                assert await asyncio.to_thread(proxy._exchange, "GET", "/hello", b"") == sidebar.Reply(
                    200, "application/json", json.dumps({"version": VERSION}).encode())
                assert gateway.process.poll() is None

                second = installed_copy(home, "second")
                point_current(home, "second")
                assert await asyncio.to_thread(proxy._exchange, "GET", "/hello", b"") == sidebar.Reply(
                    200, "application/json", json.dumps({"version": VERSION}).encode())
                assert_stopped_cleanly(home, gateway, folder)
                assert gateway.lines == [f"gateway: started, version {VERSION}", replaced_line(home, first, second),
                                         "gateway: stopped"]
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_a_moved_current_link_stops_the_gateway_when_presence_reconnects():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        first = installed_copy(home, "first")
        point_current(home, "first")
        async with daemon_at(folder) as env:
            gateway = installed_gateway(home)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                second = installed_copy(home, "second")
                point_current(home, "second")
                await asyncio.sleep(0.3)
                assert gateway.process.poll() is None
                # As a daemon that restarted: its end of the connection goes, and the next one is a new daemon's.
                env.presence._writer.transport.abort()
                # On the loop: abort() closes the socket from a callback.
                await until(lambda: gateway.process.poll() is not None)
                assert_stopped_cleanly(home, gateway, folder)
                assert gateway.lines == [f"gateway: started, version {VERSION}",
                                         "gateway: link: the daemon ended the presence connection",
                                         replaced_line(home, first, second), "gateway: stopped"]
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_a_gateway_run_from_a_checkout_keeps_running_whatever_the_current_link_says():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        installed_copy(home, "first")
        point_current(home, "first")
        async with daemon_at(folder) as env:
            gateway = production_gateway(home)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=folder)
                assert (await asyncio.to_thread(proxy._exchange, "GET", "/hello", b"")).status == 200
                await asyncio.sleep(0.3)
                assert gateway.process.poll() is None
                assert gateway.lines == [f"gateway: started, version {VERSION}"]
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_a_gateway_whose_current_link_is_gone_keeps_running_on_hello_and_on_presence_reconnect():
    """No copy could replace it, and launchd could not start it again through a missing link."""
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        installed_copy(home, "first")
        point_current(home, "first")
        async with daemon_at(folder) as env:
            gateway = installed_gateway(home)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                (gateway_root(home) / "current").unlink()
                proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=folder)
                assert (await asyncio.to_thread(proxy._exchange, "GET", "/hello", b"")).status == 200
                ended = env.presence._writer
                ended.transport.abort()
                # The check runs before each connection, so a new one means it ran and let the gateway be.
                await until(lambda: env.presence._writer not in (None, ended))
                assert gateway.process.poll() is None
                assert gateway.lines == [f"gateway: started, version {VERSION}",
                                         "gateway: link: the daemon ended the presence connection"]
            finally:
                gateway.kill()


@pytest.mark.asyncio
@pytest.mark.parametrize("started_from", ["installed copy", "checkout"])
async def test_a_gateway_names_the_installed_copy_it_runs_from_in_running_and_a_checkouts_names_none(started_from):
    """install.sh keeps the copy `.running` names, and the Python it links to, while the gateway runs on them."""
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        installed_copy(home, "first")
        point_current(home, "first")
        async with daemon_at(folder) as env:
            gateway = installed_gateway(home) if started_from == "installed copy" else production_gateway(home)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                running = gateway_root(home) / ".running"
                if started_from == "installed copy":
                    assert running.read_text(encoding="utf-8") == "first\n"
                else:
                    assert not running.exists()
                assert sorted(os.listdir(gateway_root(home))) == sorted(
                    ["current", "first"] + ([".running"] if started_from == "installed copy" else []))
                assert gateway.lines == [f"gateway: started, version {VERSION}"]
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_a_gateway_that_finds_another_running_leaves_running_naming_that_one():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        installed_copy(home, "first")
        point_current(home, "first")
        async with daemon_at(folder) as env:
            gateway = installed_gateway(home)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                second = installed_copy(home, "second")
                held_out = Gateway(home, [str(second / "phone_gateway.py")])
                try:
                    await until(lambda: held_out.lines != [])
                    await asyncio.sleep(0.3)
                    assert held_out.process.poll() is None
                    assert held_out.lines == [WAITING]
                    assert (gateway_root(home) / ".running").read_text(encoding="utf-8") == "first\n"
                    held_out.signal()
                    assert held_out.ended() == 0
                    assert held_out.lines == [WAITING]
                finally:
                    held_out.kill()
                assert (gateway_root(home) / ".running").read_text(encoding="utf-8") == "first\n"
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_a_gateway_waiting_for_the_lock_stops_once_its_current_link_leads_to_another_copy():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        first = installed_copy(home, "first")
        point_current(home, "first")
        async with daemon_at(folder) as env:
            holder = production_gateway(home)
            env.launchd.pid = holder.process.pid
            waiting = None
            try:
                await until(lambda: env.presence.current() is not None)
                waiting = installed_gateway(home, lock_retry(0.2))
                await until(lambda: waiting.lines != [])
                # Five tries and more while `current` still leads to its own copy.
                await asyncio.sleep(1.2)
                assert waiting.process.poll() is None
                second = installed_copy(home, "second")
                point_current(home, "second")
                assert waiting.ended() == 0
                assert waiting.lines == ["gateway: gateway.lock is held by another gateway; trying it again every 0.2 s",
                                         replaced_line(home, first, second)]
                assert holder.process.poll() is None
                assert not (gateway_root(home) / ".running").exists()
            finally:
                holder.kill()
                if waiting is not None:
                    waiting.kill()


@pytest.mark.asyncio
async def test_a_gateway_refused_its_link_folder_stops_once_its_current_link_leads_to_another_copy():
    """An install that brings a changed copy replaces a gateway that could not start, as one that did."""
    with spare_home() as home:
        folder = link_folder(home)
        folder.mkdir(parents=True)
        folder.chmod(0o755)
        first = installed_copy(home, "first")
        point_current(home, "first")
        refused = installed_gateway(home, lock_retry(0.2))
        try:
            refusal = f"gateway: not started: {folder} has mode 755, not 700; waiting to be stopped or replaced"
            await until(lambda: refused.lines != [])
            # Five reads of `current` and more while it still leads to the gateway's own copy.
            await asyncio.sleep(1.2)
            assert refused.process.poll() is None
            assert refused.lines == [refusal]
            second = installed_copy(home, "second")
            point_current(home, "second")
            assert refused.ended(seconds=5) == 0
            assert refused.lines == [refusal, replaced_line(home, first, second)]
        finally:
            refused.kill()


@pytest.mark.asyncio
async def test_a_gateway_that_cannot_write_running_says_so_and_runs_all_the_same():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        installed_copy(home, "first")
        point_current(home, "first")
        gateway_root(home).chmod(0o555)
        try:
            async with daemon_at(folder) as env:
                gateway = installed_gateway(home)
                env.launchd.pid = gateway.process.pid
                try:
                    await until(lambda: env.presence.current() is not None)
                    assert not (gateway_root(home) / ".running").exists()
                    staged = gateway_root(home) / f".running.{gateway.process.pid}"
                    assert gateway.lines == [
                        f"gateway: could not write {gateway_root(home) / '.running'}: "
                        f"[Errno 13] Permission denied: '{staged}'; "
                        f"install.sh may remove the copy this gateway runs from",
                        f"gateway: started, version {VERSION}"]
                finally:
                    gateway.kill()
        finally:
            gateway_root(home).chmod(0o755)


def test_a_script_run_through_the_current_link_imports_its_siblings_from_where_the_link_led_at_start(tmp_path):
    """Python puts the folder the script resolved to on sys.path, not the link, so a module the gateway imports
    after install.sh moved `current` still comes from the gateway's own copy."""
    root = tmp_path / "gateway"
    for name in ("first", "second"):
        (root / name).mkdir(parents=True)
        (root / name / "sibling.py").write_text(f"COPY = {name!r}\n")
        (root / name / "script.py").write_text(
            "import sys\nprint('started', flush=True)\nsys.stdin.readline()\nimport sibling\nprint(sibling.COPY)\n")
    (root / "current").symlink_to("first")
    script = subprocess.Popen([GATEWAY_PYTHON, "-E", "-s", str(root / "current" / "script.py")],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert script.stdout.readline() == "started\n"
        staged = root / "current.staged"
        staged.symlink_to("second")
        os.replace(staged, root / "current")
        assert script.communicate("go\n", timeout=10)[0] == "first\n"
    finally:
        script.kill()
