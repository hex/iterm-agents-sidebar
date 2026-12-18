# ABOUTME: The daemon's side of the cutover: the page's phone routes forwarded to a real gateway.sock from a worker
# ABOUTME: thread, the setting's /switch and the start's /hello sent without waiting, and the phone_rev the daemon owns.
import asyncio
import json
import os
import threading

import pytest

import phone_gateway
import sidebar
from gateway_peer import TOKEN, StandInLaunchd, daemon_at, presence_up, until
from test_gateway_control import control_at
from test_phone import request_head

JSON = "application/json"
ROW = {"status": "ready", "detail": None, "window": None, "ended": None, "phones": []}


async def page_request(env, method, path, body=b""):
    """One request as the page sends it to the daemon's loopback port -> the whole response."""
    reader, writer = await asyncio.open_connection("127.0.0.1", env.port)
    writer.write(request_head([("Host", f"127.0.0.1:{env.port}"), ("Content-Length", str(len(body)))],
                              method, f"{path}?token={TOKEN}") + body)
    await writer.drain()
    try:
        return await asyncio.wait_for(reader.read(), 10)
    finally:
        writer.close()


def answer(status, payload):
    body = json.dumps(payload).encode()
    return (f"HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n".encode()
            + b"Cache-Control: no-store\r\nConnection: close\r\n\r\n" + body)


class Linked:
    """A daemon with its loopback port and its link started as main() starts them, and a gateway.sock beside it."""

    def __init__(self, folder, **control):
        self.folder, self.control_args = folder, control

    async def __aenter__(self):
        self._daemon = daemon_at(self.folder)
        env = await self._daemon.__aenter__()
        env.port = await env.server.start()
        env.server.heartbeat_task.cancel()
        env.app.phone_proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=self.folder,
                                                   seconds=1)
        env.control = control_at(self.folder, logs=env.logs, **self.control_args)
        assert isinstance(await env.control.start(), phone_gateway.ControlListening)
        env.gateway = await presence_up(env)
        self.env = env
        return env

    async def __aexit__(self, *exc):
        env = self.env
        env.gateway.close()
        await until(lambda: env.presence.current() is None)
        await env.control.stop()
        env.server.listener.close()
        await env.server.listener.wait_closed()
        await self._daemon.__aexit__(*exc)


@pytest.mark.asyncio
async def test_the_pages_phone_routes_are_answered_by_the_gateway_from_a_worker_thread(short_folder):
    loop_thread, asked = threading.current_thread(), []

    def route(name, reply):
        def answered(body):
            asked.append((name, body))
            return reply
        return answered

    routes = {"row": route("row", phone_gateway.json_reply(200, ROW)),
              "pair": route("pair", phone_gateway.json_reply(200, {"code": "c", "closes_in": 300})),
              "allow": route("allow", phone_gateway.json_reply(409, {"error": "no such request"})),
              "deny": route("deny", phone_gateway.json_reply(200, {"ok": True})),
              "forget": route("forget", phone_gateway.json_reply(409, {"error": "no such phone"})),
              "reset": route("reset", phone_gateway.json_reply(409, {"error": "phone access is not ready"}))}
    async with Linked(short_folder, **routes) as env:
        forward, threads = env.app.phone_proxy.forward, []

        def recorded(method, path, body):
            threads.append(threading.current_thread())
            return forward(method, path, body)

        env.app.phone_proxy.forward = recorded
        assert await page_request(env, "GET", "/phone") == answer(200, ROW)
        assert await page_request(env, "POST", "/phone/pair") == answer(200, {"code": "c", "closes_in": 300})
        assert await page_request(env, "POST", "/phone/allow", b'{"pending": "p"}') == answer(409, {"error": "no such request"})
        assert await page_request(env, "POST", "/phone/deny", b'{"pending": "p"}') == answer(200, {"ok": True})
        assert await page_request(env, "POST", "/phone/forget", b'{"pairing": "q"}') == answer(409, {"error": "no such phone"})
        assert await page_request(env, "POST", "/phone/reset") == answer(409, {"error": "phone access is not ready"})
        assert asked == [("row", b""), ("pair", b""), ("allow", b'{"pending": "p"}'), ("deny", b'{"pending": "p"}'),
                         ("forget", b'{"pairing": "q"}'), ("reset", b"")]
        assert len(threads) == 6 and loop_thread not in threads
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_saved_phone_access_tells_the_gateway_to_read_the_setting_and_another_setting_does_not(short_folder):
    switches = []
    async with Linked(short_folder, switch_fn=lambda: switches.append(threading.current_thread())) as env:
        on = json.loads((await page_request(env, "POST", "/settings", b'{"phone_access": true}')).split(b"\r\n\r\n")[1])
        assert on["phone_access"] is True
        await until(lambda: len(switches) == 1)
        await page_request(env, "POST", "/settings", b'{"sound": false}')
        await page_request(env, "POST", "/settings", b'{"phone_access": false}')
        await until(lambda: len(switches) == 2)
        await asyncio.sleep(0.2)
        assert len(switches) == 2
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_gateway_that_never_answers_the_switch_holds_neither_the_answer_nor_the_loop_and_is_logged(short_folder):
    async with Linked(short_folder) as env:
        await env.control.stop()
        silent = asyncio.Event()

        async def never_answering(reader, writer):
            await silent.wait()
            writer.close()

        stand_in = await asyncio.start_unix_server(never_answering, str(short_folder / "gateway.sock"))
        try:
            loop = asyncio.get_running_loop()
            began = loop.time()
            # Routed on the loop itself, as the daemon routes it: the save, the flag and the answer wait on nothing.
            status, _, body = env.app.handle("POST", f"/settings?token={TOKEN}", b'{"phone_access": true}')
            assert (status, json.loads(body)["phone_access"], env.app.phone_on.value) == (200, True, True)
            assert loop.time() - began < 0.5
            await until(lambda: env.logs != [])
            assert env.logs == ["link: the gateway did not hear that the setting changed: no answer within 1 s"]
        finally:
            silent.set()
            stand_in.close()
            await stand_in.wait_closed()


@pytest.mark.asyncio
async def test_the_daemons_link_start_listens_forwards_the_pages_routes_and_says_hello_without_waiting(short_folder):
    rereads, changes, logs = [], [], []
    control = control_at(short_folder, reread_fn=lambda: rereads.append(1), logs=logs,
                         row=lambda body: phone_gateway.json_reply(200, ROW))
    assert isinstance(await control.start(), phone_gateway.ControlListening)
    page = short_folder / "page.html"
    page.write_text("<h1>agents</h1>")
    app = sidebar.Sidebar(TOKEN, page, lambda: {"groups": []}, lambda *args: None,
                          settings_path=short_folder / "settings.json")
    server = sidebar.Server(app)
    listener = await sidebar.start_phone_link(server, lambda: changes.append(1), logs.append,
                                              StandInLaunchd(os.getpid()).job_pid, folder=short_folder)
    try:
        assert isinstance(listener, sidebar.LeaseListener) and listener.listener is not None
        await until(lambda: rereads == [1])
        assert app.route("GET", "/phone", b"", sidebar.FROM_MAC) == (
            200, JSON, json.dumps({**ROW, "status": "gateway_unreachable", "network": None}).encode())
        env = type("Env", (), {"path": str(short_folder / "daemon.sock"), "presence": listener.presence})
        gateway = await presence_up(env)
        assert changes == [1, 1]
        assert await asyncio.to_thread(app.route, "GET", "/phone", b"", sidebar.FROM_MAC) == (
            200, JSON, json.dumps(ROW).encode())
        gateway.close()
        await until(lambda: listener.presence.current() is None)
        assert changes == [1, 1, 1]
        assert logs == []
    finally:
        await listener.stop()
        await control.stop()


@pytest.mark.asyncio
async def test_a_link_folder_that_is_not_this_users_alone_is_logged_and_the_row_says_unreachable(short_folder):
    import os
    os.chmod(short_folder, 0o755)
    page = short_folder / "page.html"
    page.write_text("<h1>agents</h1>")
    logs = []
    app = sidebar.Sidebar(TOKEN, page, lambda: {"groups": []}, lambda *args: None,
                          settings_path=short_folder / "settings.json")
    listener = await sidebar.start_phone_link(sidebar.Server(app), lambda: None, logs.append,
                                              StandInLaunchd(os.getpid()).job_pid, folder=short_folder)
    assert listener.listener is None
    assert logs == [f"link: not started, so no phone is served: {short_folder} has mode 755, not 700"]
    assert app.route("GET", "/phone", b"", sidebar.FROM_MAC) == (
        200, JSON, json.dumps({**ROW, "status": "gateway_unreachable", "network": None}).encode())
    assert not (short_folder / "daemon.sock").exists()
