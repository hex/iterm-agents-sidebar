# ABOUTME: Runs the phone gateway by its production command line under a spare HOME, phone access off: its control
# ABOUTME: socket, presence, the row through the daemon's real proxy, the records lock, a second gateway, and SIGTERM.
import asyncio
import json
import os
import shutil
import time

import pytest

import phone_link
import phone_records
import sidebar
from gateway_peer import daemon_at, until
from gateway_process import (ROOT, Gateway, free_port, launched_gateway, link_folder, lock_retry, production_gateway,
                             spare_home)
from test_gateway_imports import reached_from
from test_phone_switch import mac_status
from test_phone_tailnet import status_script

VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
OFF = {"status": "off", "detail": None, "window": None, "ended": None, "phones": [], "network": None,
       "push": {"phones": 0, "keys": [], "sender": False, "error": None}}


def waiting_line(seconds):
    return f"gateway: gateway.lock is held by another gateway; trying it again every {seconds} s"


@pytest.mark.asyncio
async def test_the_gateway_by_its_production_command_line_serves_the_row_holds_its_locks_and_stops_at_sigterm():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        async with daemon_at(folder) as env:
            gateway = production_gateway(home)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                assert env.presence.current() == sidebar.PresenceState(VERSION, phone_link.PROTOCOL, 0, None)
                proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=folder)
                assert await asyncio.to_thread(proxy.forward, "GET", "/phone", b"") == sidebar.Reply(
                    200, "application/json", json.dumps(OFF).encode())
                assert await asyncio.to_thread(proxy._exchange, "GET", "/hello", b"") == sidebar.Reply(
                    200, "application/json", json.dumps({"version": VERSION}).encode())
                # Off, and the records lock is this gateway's all the same.
                lock_file = home / ".config" / "agents-sidebar" / "phones.lock"
                assert isinstance(phone_records.take_lock(lock_file), phone_records.LockHeld)

                second = production_gateway(home)
                try:
                    await until(lambda: second.lines != [])
                    await asyncio.sleep(0.3)
                    assert second.process.poll() is None
                    assert second.lines == [waiting_line(30)]
                    assert (folder / "gateway.sock").exists()
                    second.signal()
                    assert second.ended() == 0
                    assert second.lines == [waiting_line(30)]
                finally:
                    second.kill()

                began = time.monotonic()
                gateway.signal()
                assert gateway.ended() == 0
                assert time.monotonic() - began < 2.5
                assert gateway.lines == [f"gateway: started, version {VERSION}", "gateway: stopped"]
                assert not (folder / "gateway.sock").exists()
                lock = phone_records.take_lock(lock_file)
                assert isinstance(lock, phone_records.HeldLock)
                lock.release()
                await until(lambda: env.presence.current() is None)
                assert env.logs == []
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_the_gateway_through_the_launcher_turns_on_from_the_settings_file_and_binds_the_tests_own_ports():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        settings = home / ".claude" / "agents-sidebar-settings.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps({"phone_access": True}))
        bin_folder = home / "bin"
        bin_folder.mkdir()
        status_script(bin_folder).output.write_text(json.dumps(mac_status()))
        panel, pairing = free_port(), free_port()
        async with daemon_at(folder) as env:
            gateway = launched_gateway(home, bin_folder, panel, pairing)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=folder)

                async def row():
                    return json.loads((await asyncio.to_thread(proxy.forward, "GET", "/phone", b"")).body)

                async def shown_until(predicate):
                    while True:
                        shown = await row()
                        if predicate(shown):
                            return shown
                        await asyncio.sleep(0.05)

                # A start with the setting on and no phone paired opens no window; the page's Pair a device does.
                shown = await asyncio.wait_for(shown_until(lambda shown: shown["status"] == "ready"), 15)
                assert shown["window"] is None
                assert (await asyncio.to_thread(proxy.forward, "POST", "/phone/pair", b"{}")).status == 200
                shown = await asyncio.wait_for(shown_until(lambda shown: shown["window"] is not None
                                                           and shown["window"]["qr"] is not None), 15)
                assert set(shown["window"]["qr"]) == {"png"}
                assert (home / ".config" / "agents-sidebar" / "phone-identity" / "key.pem").exists()
                for port in (panel, pairing):
                    _, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 2)
                    writer.close()
                gateway.signal()
                assert gateway.ended() == 0
                assert gateway.lines == [f"gateway: started, version {VERSION}", "gateway: stopped"]
                for port in (panel, pairing):
                    with pytest.raises(ConnectionRefusedError):
                        await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 1)
                await until(lambda: env.presence.current() is None)
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_a_local_network_read_that_never_ends_does_not_hold_the_gateways_stop():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        settings = home / ".claude" / "agents-sidebar-settings.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps({"phone_access": True}))
        bin_folder = home / "bin"
        bin_folder.mkdir()
        status_script(bin_folder).output.write_text(json.dumps(mac_status()))
        async with daemon_at(folder) as env:
            gateway = launched_gateway(home, bin_folder, free_port(), free_port(), local_read_hangs=True)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: (home / "local-read-began").exists())
                began = time.monotonic()
                gateway.signal()
                assert gateway.ended(3) == 0
                assert time.monotonic() - began < 2.5
                assert gateway.lines == [f"gateway: started, version {VERSION}", "gateway: stopped"]
                await until(lambda: env.presence.current() is None)
            finally:
                gateway.kill()


@pytest.mark.asyncio
async def test_a_second_gateway_waits_quietly_for_the_lock_and_serves_once_the_first_stops():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        async with daemon_at(folder) as env:
            first = production_gateway(home)
            env.launchd.pid = first.process.pid
            second = None
            try:
                await until(lambda: env.presence.current() is not None)
                second = production_gateway(home, lock_retry(0.2))
                await until(lambda: second.lines != [])
                # Five tries and more, none of them logged.
                await asyncio.sleep(1.2)
                assert second.process.poll() is None
                assert second.lines == [waiting_line(0.2)]

                first.signal()
                assert first.ended() == 0
                # launchd names the gateway that serves next; nothing awaits before it does.
                env.launchd.pid = second.process.pid
                await until(lambda: len(second.lines) == 2)
                assert second.lines == [waiting_line(0.2), f"gateway: started, version {VERSION}"]
                proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=folder)
                assert await asyncio.to_thread(proxy._exchange, "GET", "/hello", b"") == sidebar.Reply(
                    200, "application/json", json.dumps({"version": VERSION}).encode())
                await until(lambda: env.presence.current() is not None)

                second.signal()
                assert second.ended() == 0
                assert second.lines == [waiting_line(0.2), f"gateway: started, version {VERSION}", "gateway: stopped"]
            finally:
                first.kill()
                if second is not None:
                    second.kill()


def gateway_copy(home, version):
    """The gateway's modules copied to <home>/copy, its VERSION holding the bytes `version`, or none for None
    -> the copy's phone_gateway.py."""
    copy = home / "copy"
    copy.mkdir()
    for module in reached_from("phone_gateway")[0]:
        shutil.copy2(ROOT / f"{module}.py", copy / f"{module}.py")
    if version is not None:
        (copy / "VERSION").write_bytes(version)
    return copy / "phone_gateway.py"


def refused_start(home, refusal):
    """Sets up under `home` the start `refusal` names -> (the gateway's home, the script it runs, the one line it
    logs)."""
    script = ROOT / "phone_gateway.py"
    folder = link_folder(home)
    if refusal == "link folder":
        folder.mkdir(parents=True)
        folder.chmod(0o755)
        reason = f"{folder} has mode 755, not 700"
    elif refusal == "link folder not makeable":
        # Read and search only: the folder cannot be made in it. Empty, so the spare HOME still goes whole.
        folder.parent.mkdir(parents=True)
        folder.parent.chmod(0o500)
        reason = f"could not check {folder}: [Errno 13] Permission denied: '{folder}'"
    elif refusal == "VERSION missing":
        script = gateway_copy(home, None)
        version = os.path.realpath(script.parent / "VERSION")
        reason = f"{version} is unreadable: [Errno 2] No such file or directory: '{version}'"
    elif refusal == "VERSION not UTF-8":
        script = gateway_copy(home, b"\xff1.0\n")
        version = os.path.realpath(script.parent / "VERSION")
        reason = f"{version} is unreadable: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte"
    elif refusal == "gateway.lock unopenable":
        phone_link.checked_link_dir(folder)
        (folder / "gateway.lock").touch(mode=0o000)
        reason = f"could not take gateway.lock: [Errno 13] Permission denied: '{folder / 'gateway.lock'}'"
    elif refusal == "gateway.sock path too long":
        home = home / ("h" * 60)
        home.mkdir()
        folder = link_folder(home)
        reason = f"could not serve {folder / 'gateway.sock'}: AF_UNIX path too long"
    else:
        raise AssertionError(f"no such refusal: {refusal}")
    return home, script, f"gateway: not started: {reason}; waiting to be stopped or replaced"


@pytest.mark.asyncio
@pytest.mark.parametrize("refusal", ["link folder", "link folder not makeable", "VERSION missing", "VERSION not UTF-8",
                                     "gateway.lock unopenable", "gateway.sock path too long"])
async def test_a_gateway_that_cannot_start_says_why_once_and_waits_for_sigterm(refusal):
    with spare_home() as spare:
        home, script, line = refused_start(spare, refusal)
        gateway = Gateway(home, [str(script)], lock_retry(0.2))
        try:
            await until(lambda: gateway.lines != [])
            # Five retry intervals and more, none of them logged.
            await asyncio.sleep(1.2)
            assert gateway.process.poll() is None
            assert gateway.lines == [line]
            gateway.signal()
            assert gateway.ended() == 0
            assert gateway.lines == [line]
        finally:
            gateway.kill()


@pytest.mark.asyncio
async def test_a_gateway_that_cannot_start_stops_within_a_second_of_sigterm_at_the_30_s_retry():
    with spare_home() as spare:
        home, script, line = refused_start(spare, "link folder")
        gateway = Gateway(home, [str(script)])
        try:
            await until(lambda: gateway.lines != [])
            began = time.monotonic()
            gateway.signal()
            assert gateway.ended() == 0
            assert time.monotonic() - began < 1
            assert gateway.lines == [line]
        finally:
            gateway.kill()


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "soon"])
def test_a_lock_retry_that_is_not_a_positive_number_of_seconds_stops_the_gateway_naming_it(value):
    with spare_home() as home:
        gateway = production_gateway(home, lock_retry(value))
        try:
            assert gateway.ended() == 1
            assert gateway.lines[-1] == (f"ValueError: AGENTS_SIDEBAR_GATEWAY_LOCK_RETRY_SECONDS is {value!r}, "
                                         f"not a positive number of seconds")
        finally:
            gateway.kill()


def numbered_bytes(size):
    """`size` bytes of numbered 9-byte lines: any slice of them is told from a slice that starts elsewhere."""
    return b"".join(b"%08d\n" % number for number in range(size // 9 + 1))[:size]


async def run_logging_to(home, path, flags):
    """The gateway started and stopped with its stdout and stderr on `path`, opened with `flags` (launchd opens a
    job's StandardOutPath O_RDWR | O_APPEND), beside a daemon so presence logs nothing."""
    folder = phone_link.checked_link_dir(link_folder(home))
    fd = os.open(path, flags)
    try:
        async with daemon_at(folder) as env:
            gateway = production_gateway(home, stdout=fd)
            env.launchd.pid = gateway.process.pid
            try:
                await until(lambda: env.presence.current() is not None)
                gateway.signal()
                assert gateway.ended() == 0
            finally:
                gateway.kill()
    finally:
        os.close(fd)


RUN_LINES = f"gateway: started, version {VERSION}\ngateway: stopped\n".encode()


@pytest.mark.asyncio
@pytest.mark.parametrize("size, flags, kept", [
    (1_572_864, os.O_RDWR | os.O_APPEND, "tail"),
    (1_048_577, os.O_RDWR | os.O_APPEND, "tail"),
    (1_048_576, os.O_RDWR | os.O_APPEND, "all"),
    (1_572_864, os.O_RDWR, "overwritten"),
], ids=["1.5 MB appended", "1 MB and a byte appended", "1 MB appended", "1.5 MB not appended"])
async def test_a_log_over_1_mb_on_an_appending_fd_is_cut_to_its_last_256_kb_before_the_first_line(size, flags, kept):
    with spare_home() as home:
        path = home / "gateway.log"
        content = numbered_bytes(size)
        path.write_bytes(content)
        await run_logging_to(home, path, flags)
        after = path.read_bytes()
        if kept == "tail":
            assert after == content[-262_144:] + RUN_LINES
        elif kept == "all":
            assert after == content + RUN_LINES
        else:
            # Not cut: the lines land at the fd's own offset, over the start of what was there.
            assert after == RUN_LINES + content[len(RUN_LINES):]


@pytest.mark.asyncio
async def test_a_log_on_a_write_only_fd_is_left_whole_with_one_line_saying_it_could_not_be_trimmed():
    with spare_home() as home:
        path = home / "gateway.log"
        content = numbered_bytes(1_572_864)
        path.write_bytes(content)
        await run_logging_to(home, path, os.O_WRONLY | os.O_APPEND)
        assert path.read_bytes() == content + b"gateway: could not trim the log: [Errno 9] Bad file descriptor\n" \
            + RUN_LINES
