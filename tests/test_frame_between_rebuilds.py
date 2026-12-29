# ABOUTME: Checks the frame a phone change pushes between rebuilds: nothing older than the daemon's latest,
# ABOUTME: and never the half-built list of a rebuild under way or one that failed.
import asyncio
import json

import pytest

import sidebar
from gateway_peer import connected
from test_phone_switch import OFF, rebuilt_bridge, settled, switch_at

RELEASE = "2099.1.1"


def frame_of(raw):
    return json.loads(raw.decode().removeprefix("data: "))


def release_on_the_mirror(monkeypatch, offered):
    monkeypatch.setattr(sidebar.update, "origin", lambda *_: "mirror")
    monkeypatch.setattr(sidebar.update, "repository_page", lambda *_: None)
    monkeypatch.setattr(sidebar.update, "check", lambda **_: offered)
    monkeypatch.setattr(sidebar.update, "offer", lambda found, _: found)


async def phone_change_pushes(env, server):
    """Turns phone access on at the gateway, whose presence tells the daemon -> the first frame that pushed."""
    pushed = len(server.frames)
    env.switch.want(True)
    await settled(lambda: len(server.frames) > pushed)
    return frame_of(server.frames[pushed])


async def phone_off(env):
    env.switch.want(False)
    await settled(lambda: env.switch.row() == OFF and env.switch.idle())


@pytest.mark.asyncio
async def test_a_phone_change_between_rebuilds_keeps_a_release_found_since_the_last_one(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        await bridge.rebuild()
        release_on_the_mirror(monkeypatch, RELEASE)
        await asyncio.to_thread(bridge.check_release)
        frame = await phone_change_pushes(env, server)
        assert frame["update"] == RELEASE
        assert frame["phone_rev"] > 0
        await phone_off(env)


@pytest.mark.asyncio
async def test_a_phone_change_between_rebuilds_keeps_a_release_withdrawn_since_the_last_one(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        bridge.update = RELEASE
        await bridge.rebuild()
        assert frame_of(server.frames[-1])["update"] == RELEASE
        release_on_the_mirror(monkeypatch, None)
        await asyncio.to_thread(bridge.check_release)
        assert "update" not in await phone_change_pushes(env, server)
        await phone_off(env)


@pytest.mark.asyncio
async def test_a_phone_change_between_rebuilds_keeps_what_a_route_set_since_the_last_one(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        await bridge.rebuild()
        bridge.latest["partners"] = [{"id": "set-since-the-rebuild"}]
        assert (await phone_change_pushes(env, server))["partners"] == [{"id": "set-since-the-rebuild"}]
        await phone_off(env)


@pytest.mark.asyncio
async def test_a_phone_change_during_a_rebuild_keeps_what_was_set_before_it_began(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        await bridge.rebuild()
        release_on_the_mirror(monkeypatch, RELEASE)
        await asyncio.to_thread(bridge.check_release)
        bridge.update = None
        inside, release = asyncio.Event(), asyncio.Event()

        async def held(*_):
            inside.set()
            await release.wait()
        monkeypatch.setattr(bridge, "read_terminal_background", held)
        sidebar.save_settings({"follow_terminal": True}, env.app.settings_path)
        rebuilding = asyncio.ensure_future(bridge.rebuild())
        await inside.wait()
        assert "update" not in bridge.latest and bridge.latest["groups"] == []
        frame = await phone_change_pushes(env, server)
        assert frame["update"] == RELEASE
        release.set()
        await rebuilding
        await phone_off(env)


@pytest.mark.asyncio
async def test_a_rebuild_that_raised_leaves_a_phone_change_pushing_the_last_complete_frame(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        await bridge.rebuild()
        full = frame_of(server.frames[-1])

        async def fails(*_):
            raise RuntimeError("iTerm2 went away")
        monkeypatch.setattr(bridge, "read_terminal_background", fails)
        sidebar.save_settings({"follow_terminal": True}, env.app.settings_path)
        with pytest.raises(RuntimeError):
            await bridge.rebuild()
        assert "terminal_background" not in bridge.latest
        frame = await phone_change_pushes(env, server)
        assert frame == {**full, "phone_rev": frame["phone_rev"]}
        assert frame["phone_rev"] > full["phone_rev"]
        await phone_off(env)


def first_live_frame(client):
    """The upgrade and first message can span several socket reads or arrive with the heartbeat."""
    with client.makefile("rb") as stream:
        status = stream.readline()
        assert status.startswith(b"HTTP/1.1 101 ")
        while (line := stream.readline()) != b"\r\n":
            assert line, "stream ended during the WebSocket upgrade"

        opcode, size = stream.read(2)
        assert opcode == 0x81 and size < 128  # One complete, unmasked text message.
        if size in (126, 127):
            width = 2 if size == 126 else 8
            length = stream.read(width)
            assert len(length) == width
            size = int.from_bytes(length, "big")
        frame = stream.read(size)
        assert len(frame) == size
        assert frame.startswith(b"data: ") and frame.endswith(b"\n\n")
        return frame_of(frame)


@pytest.mark.asyncio
async def test_a_stream_opened_during_a_rebuild_starts_with_the_last_complete_frame(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, _ = rebuilt_bridge(env, monkeypatch)
        await bridge.rebuild()
        bridge.latest["partners"] = [{"id": "set-since-the-rebuild"}]
        # A new stream gets everything set since the last rebuild, with focus read at send time.
        assert bridge.frame() == {**bridge.latest, "focused_session_id": None}
        complete = dict(bridge.latest)
        env.app.snapshot_fn = bridge.frame
        inside, release = asyncio.Event(), asyncio.Event()

        async def held(*_):
            inside.set()
            await release.wait()

        monkeypatch.setattr(bridge, "read_terminal_background", held)
        sidebar.save_settings({"follow_terminal": True}, env.app.settings_path)
        rebuilding = asyncio.ensure_future(bridge.rebuild())
        await inside.wait()
        try:
            assert sorted(set(complete) - set(bridge.latest)) == ["codex", "links", "partners", "statusline",
                                                                  "taskmaster", "terminal_background"]
            with connected(str(env.folder / "daemon.sock")) as client:
                client.sendall(b"GET /live HTTP/1.1\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n")
                opened = await asyncio.to_thread(first_live_frame, client)
        finally:
            release.set()
            await rebuilding
        assert opened == {**complete, "focused_session_id": None}
        assert bridge.frame() == {**bridge.latest, "focused_session_id": None}
