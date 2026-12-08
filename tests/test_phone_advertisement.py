# ABOUTME: The gateway's Bonjour record as the runtime keeps it: registered on the turned-on network's interface only,
# ABOUTME: withdrawn with that network's listener, and its refusals and renames on the row; mDNS stood in for.
import asyncio
import json
import threading
import types

import pytest

import phone_bonjour
import phone_network
import phone_runtime
import sidebar
from bonjour_standin import StandinDnsSd
from local_network_outputs import ON_ROUTER, ROUTER_HARDWARE
from test_phone_rebind import other_address
from test_phone_switch import (OFF, REGISTERED, awaited, on_network_at, page_route, record_for, settled, switch_at,
                               turned_on, write_records, write_status)


async def advertised_at(tmp_path, monkeypatch, dnssd, indexes=None):
    """Phone access on with this Mac on a turned-on network at one of its own addresses, its local listener bound ->
    the switch's context, entered, and the address."""
    target = other_address()
    outputs, entry = on_network_at(target)
    dnssd.indexes = {"en0": 7} if indexes is None else indexes
    context = switch_at(tmp_path, monkeypatch, local=outputs)
    env = await context.__aenter__()
    # A reading only when the test wakes the watch, so each one a test asks for is the only one: set after switch_at,
    # which sets its own.
    monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 3600)
    env.context, env.outputs, env.entry, env.target = context, outputs, entry, target
    sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
    write_records(record_for(env, seen_after=1).record)
    await turned_on(env)
    await settled(lambda: (env.switch.network() or {}).get("listening", {}).get("local") == str(target))
    return env


def bonjour_on_row(env):
    status, content_type, body = page_route(env, "GET", "/phone")
    return json.loads(body)["network"]["bonjour"]


async def withdraw_by_turn_off(env, monkeypatch):
    sidebar.save_settings({"phone_access": True, "phone_networks": []}, env.app.settings_path)
    env.switch.switched()


async def withdraw_by_off(env, monkeypatch):
    env.switch.want(False)
    await settled(lambda: env.row() == OFF)


async def withdraw_by_a_move(env, monkeypatch):
    # The recorded Wi-Fi: another router, one the owner never turned on.
    env.local.clear()
    env.local.update(ON_ROUTER)
    env.switch.switched()


async def withdraw_by_a_failed_read(env, monkeypatch):
    monkeypatch.setattr(phone_network, "run_command",
                        lambda argv, seconds, stdin: phone_network.NotRan("scutil could not run: test"))
    env.switch.switched()


@pytest.mark.asyncio
@pytest.mark.parametrize("withdraw", [withdraw_by_turn_off, withdraw_by_off, withdraw_by_a_move, withdraw_by_a_failed_read],
                         ids=["turn off", "off", "a move", "a failed read"])
async def test_the_record_is_registered_on_the_turned_on_networks_interface_and_withdrawn_with_its_listener(
        tmp_path, monkeypatch, dnssd_of_the_test, withdraw):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        name = phone_bonjour.instance_name(env.switch.identity.spki_sha256)
        assert len(name) == 43
        # Only the local network's interface, never the tailnet's address, at the panel port.
        assert dnssd.calls == [(7, name, env.switch.ports.panel_port)]
        assert bonjour_on_row(env) == REGISTERED
        handle = dnssd.live[0]
        await withdraw(env, monkeypatch)
        await settled(lambda: not dnssd.live)
        assert dnssd.deallocated == [handle]
        if withdraw is withdraw_by_off:
            assert env.switch.network() is None
        else:
            # Only the local listener went: phone access is still on, over the tailnet address.
            assert (env.row()["status"], env.switch.network()["listening"]) == ("ready", {"local": None, "tailnet": "127.0.0.1"})
            assert env.switch.network()["bonjour"] is None
        assert env.logs == []
    finally:
        await env.context.__aexit__(None, None, None)
    # Phone access off at the end deallocates nothing a second time.
    assert dnssd.deallocated == [handle]


@pytest.mark.asyncio
async def test_the_record_is_registered_again_when_the_local_address_comes_back(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        await withdraw_by_a_move(env, monkeypatch)
        await settled(lambda: not dnssd.live)
        env.local.clear()
        env.local.update(env.outputs)
        env.switch.switched()
        await awaited(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        name = phone_bonjour.instance_name(env.switch.identity.spki_sha256)
        assert (env.switch.network()["bonjour"], env.logs) == (REGISTERED, [])
        assert [call[:2] for call in dnssd.calls] == [(7, name), (7, name)]
        assert len(dnssd.live) == 1
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_an_interface_with_no_index_is_never_registered_with_index_0_and_the_row_names_it(
        tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd, indexes={"en0": 0})
    try:
        cause = "en0 has no interface index, and index 0 would advertise on every interface"
        refused = {"state": "refused", "cause": cause, "renamed": None}
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == refused)
        assert dnssd.calls == []
        # The panel port stays bound: the app finds the Mac by the QR's addresses and hostname.
        assert (env.row()["status"], bonjour_on_row(env)) == ("ready", refused)
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


def lost_daemon(handle):
    handle.send(("process", -65563))


def error_reply(handle):
    handle.send(("reply", -65563, ""))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure, cause", [
    (lost_daemon, "DNSServiceProcessResult answered kDNSServiceErr_ServiceNotRunning (-65563)"),
    (error_reply, "mDNSResponder answered kDNSServiceErr_ServiceNotRunning (-65563)"),
], ids=["DNSServiceProcessResult", "a reply"])
async def test_an_error_after_a_first_success_ends_the_registration_and_changes_the_row(
        tmp_path, monkeypatch, dnssd_of_the_test, failure, cause):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        handle = dnssd.live[0]
        revs = len(env.revs)
        failure(handle)
        refused = {"state": "refused", "cause": cause, "renamed": None}
        await settled(lambda: env.switch.network()["bonjour"] == refused)
        assert dnssd.deallocated == [handle]
        assert len(env.revs) > revs
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)
    assert dnssd.deallocated == [handle]


@pytest.mark.asyncio
async def test_a_reply_without_the_add_flag_ends_the_registration_and_the_next_reading_registers_again(
        tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        name = phone_bonjour.instance_name(env.switch.identity.spki_sha256)
        first = dnssd.live[0]
        # dns_sd.h: a name mDNS has to take back comes in a reply without kDNSServiceFlagsAdd.
        first.send(("reply", 0, name, 0))
        await refused_at(env)
        cause = f"mDNSResponder took back {name!r}: a reply without kDNSServiceFlagsAdd"
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert (dnssd.deallocated, dnssd.live) == ([first], [])
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
        await a_reading(env, dnssd)
        await settled(lambda: env.switch.network()["bonjour"] == REGISTERED)
        assert len(dnssd.live) == 1
    finally:
        await env.context.__aexit__(None, None, None)


def no_interface_index(dnssd, monkeypatch):
    dnssd.index_error = OSError(6, "Device not configured")


class UnstartableThread(threading.Thread):
    def start(self):
        raise RuntimeError("can't start new thread")


def no_thread(dnssd, monkeypatch):
    # Only phone_bonjour's threads: the rest of the gateway starts its own as usual.
    monkeypatch.setattr(phone_bonjour, "threading", types.SimpleNamespace(Thread=UnstartableThread,
                                                                          Lock=threading.Lock))


def no_binding(dnssd, monkeypatch):
    def unloadable():
        raise AttributeError("dlsym(RTLD_DEFAULT, DNSServiceRegister): symbol not found")

    monkeypatch.setattr(phone_bonjour, "BACKEND", None)
    monkeypatch.setattr(phone_bonjour, "DnsSd", unloadable)


@pytest.mark.asyncio
@pytest.mark.parametrize("breaking, raised", [
    (no_interface_index, "OSError(6, 'Device not configured')"),
    (no_thread, 'RuntimeError("can\'t start new thread")'),
    (no_binding, "AttributeError('dlsym(RTLD_DEFAULT, DNSServiceRegister): symbol not found')"),
], ids=["if_nametoindex", "the thread", "the binding"])
async def test_an_advertisement_that_raises_as_it_starts_reads_refused_and_both_listeners_stay_bound(
        tmp_path, monkeypatch, dnssd_of_the_test, breaking, raised):
    dnssd = dnssd_of_the_test
    breaking(dnssd, monkeypatch)
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        cause = f"the registration could not start: {raised}"
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert (env.row()["status"], env.switch.network()["listening"]) == (
            "ready", {"local": str(env.target), "tailnet": "127.0.0.1"})
        # The next reading tries again, raises again and logs nothing new.
        before = advertisement(env)
        env.switch.switched()
        await settled(lambda: advertisement(env) is not before and advertisement(env).refused)
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_registration_with_no_socket_is_refused_its_ref_deallocated_once_and_off_completes(
        tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.sock_fd_answer = -1
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        cause = "DNSServiceRefSockFD answered -1, so its replies cannot be read"
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert (len(dnssd.calls), len(dnssd.deallocated), dnssd.live) == (1, 1, [])
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
        await withdraw_by_off(env, monkeypatch)
        assert len(dnssd.deallocated) == 1
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("unreadable", ["the lookup raises", "the loop rejects the descriptor"])
async def test_a_registration_whose_socket_cannot_be_read_is_refused_its_ref_deallocated_once_and_retried(
        tmp_path, monkeypatch, dnssd_of_the_test, unreadable):
    errors = loop_errors()
    dnssd = dnssd_of_the_test
    if unreadable == "the lookup raises":
        dnssd.sock_fd_error = OSError(9, "Bad file descriptor")
    else:
        # A descriptor no file holds: add_reader refuses it.
        dnssd.sock_fd_answer = 100000
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        cause = "the registration's socket could not be read: OSError(9, 'Bad file descriptor')"
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert (len(dnssd.calls), len(dnssd.deallocated), dnssd.live) == (1, 1, [])
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        await retried(env, dnssd)
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert (len(dnssd.calls), len(dnssd.deallocated), dnssd.live) == (2, 2, [])
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
        assert errors == []
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_register_call_that_raises_reads_refused_with_the_exception(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.register_error = RuntimeError("mDNSResponder went away")
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        cause = "DNSServiceRegister raised RuntimeError('mDNSResponder went away')"
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        # A call that raised gave no ref, so withdrawing it for the retry deallocates nothing.
        await retried(env, dnssd)
        assert (len(dnssd.calls), dnssd.deallocated) == (2, [])
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


class CalledIn(StandinDnsSd):
    """A stand-in that records the thread DNSServiceRegister runs in, set once `called` is."""

    def __init__(self):
        super().__init__()
        self.thread = None
        self.called = threading.Event()

    def register(self, interface_index, name, port, reply):
        self.thread = threading.current_thread()
        self.called.set()
        return super().register(interface_index, name, port, reply)


class HeldRegister(CalledIn):
    """A stand-in whose DNSServiceRegister blocks in its thread until `release` is set, as an mDNSResponder that is
    slow to answer does."""

    def __init__(self):
        super().__init__()
        self.release = threading.Event()

    def register(self, interface_index, name, port, reply):
        self.thread = threading.current_thread()
        self.called.set()
        self.release.wait(5)
        return StandinDnsSd.register(self, interface_index, name, port, reply)


def loop_errors():
    """-> what reaches the running loop's exception handler from now on; the test's loop ends with the test."""
    errors = []
    asyncio.get_running_loop().set_exception_handler(lambda loop, context: errors.append(context))
    return errors


@pytest.mark.asyncio
async def test_a_withdrawal_while_the_call_blocks_deallocates_its_ref_once_and_reads_nothing():
    errors = loop_errors()
    dnssd = HeldRegister()
    advertisement = phone_bonjour.Advertisement("name", 47821, 7, "en0", dnssd)
    advertisement.start()
    assert await asyncio.to_thread(dnssd.called.wait, 5)
    advertisement.withdraw()
    dnssd.release.set()
    await asyncio.to_thread(dnssd.thread.join, 5)
    await asyncio.sleep(0)
    assert (len(dnssd.calls), len(dnssd.deallocated), dnssd.live, dnssd.sock_fds, errors) == (1, 1, [], 0, [])
    dnssd.close()


@pytest.mark.asyncio
async def test_a_withdrawal_after_the_call_returned_and_before_the_loop_took_it_deallocates_once():
    errors = loop_errors()
    dnssd = CalledIn()
    advertisement = phone_bonjour.Advertisement("name", 47821, 7, "en0", dnssd)
    advertisement.start()
    # Waited for and joined on the loop's own thread: the call has returned and queued its outcome, which the loop has
    # not run.
    assert dnssd.called.wait(5)
    dnssd.thread.join(5)
    advertisement.withdraw()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert (len(dnssd.calls), len(dnssd.deallocated), dnssd.live, dnssd.sock_fds, errors) == (1, 1, [], 0, [])
    dnssd.close()


@pytest.mark.asyncio
async def test_a_refused_call_is_on_the_row_with_its_code(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.refuse = -65570
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        cause = "DNSServiceRegister answered kDNSServiceErr_PolicyDenied (-65570)"
        await settled(lambda: (env.switch.network() or {}).get("bonjour", {}) is not None
                      and env.switch.network()["bonjour"]["state"] == "refused")
        assert bonjour_on_row(env) == {"state": "refused", "cause": cause, "renamed": None}
        assert (len(dnssd.calls), dnssd.live, dnssd.deallocated) == (1, [], [])
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_rename_reaches_the_log_and_the_rows_details(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.answered = lambda name: f"{name} (2)"
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        name = phone_bonjour.instance_name(env.switch.identity.spki_sha256)
        renamed = {"state": "registered", "cause": None, "renamed": f"{name} (2)"}
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == renamed)
        assert bonjour_on_row(env) == renamed
        assert env.logs == [f"Bonjour registered this Mac as '{name} (2)': another device advertises '{name}'"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


async def refused_at(env):
    await settled(lambda: ((env.switch.network() or {}).get("bonjour") or {}).get("state") == "refused")


def advertisement(env):
    return env.switch.ports.listeners[env.target].advertisement


async def retried(env, dnssd):
    """Wakes the watch for one reading and waits until the registration it tries again, with or without a call, has
    been refused."""
    before = advertisement(env)
    env.switch.switched()
    await settled(lambda: advertisement(env) not in (None, before) and advertisement(env).refused)


async def readings(env, count):
    """Wakes the watch `count` times, each once the reading before has run its actions: a reading begins only after
    the last tick ended, and each one runs scutil."""
    def read():
        return len(env.commands)

    for _ in range(count + 1):
        before = read()
        env.switch.switched()
        await settled(lambda: read() > before)


async def a_reading(env, dnssd):
    """Wakes the watch for one reading and waits for the registration it tries."""
    calls = len(dnssd.calls)
    env.switch.switched()
    await settled(lambda: len(dnssd.calls) > calls)


@pytest.mark.asyncio
async def test_a_refused_record_is_registered_again_at_the_next_reading(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.refuse = -65570
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        dnssd.refuse = None
        await a_reading(env, dnssd)
        await settled(lambda: env.switch.network()["bonjour"] == REGISTERED)
        assert (len(dnssd.calls), len(dnssd.live)) == (2, 1)
        assert env.logs == ["Bonjour could not register on en0: DNSServiceRegister answered "
                            "kDNSServiceErr_PolicyDenied (-65570)"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_reading_that_drops_the_tailnet_registers_a_refused_record_again_on_the_local_listener_it_keeps(
        tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.refuse = -65570
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        dnssd.refuse = None
        # Tailscale stops: this reading moves the addresses, so the record is applied by the Listen that keeps the
        # local listener.
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await a_reading(env, dnssd)
        await settled(lambda: env.switch.network()["bonjour"] == REGISTERED)
        assert env.switch.network()["listening"] == {"local": str(env.target), "tailnet": None}
        assert (len(dnssd.calls), len(dnssd.live)) == (2, 1)
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_the_record_moves_to_the_readings_interface_while_the_address_stays(tmp_path, monkeypatch,
                                                                                   dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd, indexes={"en0": 7, "en1": 8})
    try:
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        first = dnssd.live[0]
        name = phone_bonjour.instance_name(env.switch.identity.spki_sha256)
        # The same Wi-Fi, router and address, now on en1.
        env.local.clear()
        env.local.update({key: (code, text.replace("en0", "en1")) for key, (code, text) in env.outputs.items()})
        await a_reading(env, dnssd)
        await settled(lambda: env.switch.network()["bonjour"] == REGISTERED)
        assert [call[:2] for call in dnssd.calls] == [(7, name), (8, name)]
        assert (dnssd.deallocated, [handle.interface_index for handle in dnssd.live]) == ([first], [8])
        assert env.switch.network()["listening"]["local"] == str(env.target)
        assert env.logs == []
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_record_moving_interface_reads_registering_until_the_new_registration_answers(tmp_path, monkeypatch,
                                                                                             dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd, indexes={"en0": 7, "en1": 8})
    try:
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        # The same Wi-Fi, router and address, now on en1, where mDNSResponder has not answered yet.
        dnssd.silent = True
        env.local.clear()
        env.local.update({key: (code, text.replace("en0", "en1")) for key, (code, text) in env.outputs.items()})
        await a_reading(env, dnssd)
        moved = advertisement(env)
        assert (moved.interface, bonjour_on_row(env)) == (
            "en1", {"state": "registering", "cause": None, "renamed": None})
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_lasting_refusal_is_tried_at_each_reading_and_logged_once(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.refuse = -65570
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        for _ in range(3):
            await retried(env, dnssd)
        assert (len(dnssd.calls), dnssd.live) == (4, [])
        assert env.logs == ["Bonjour could not register on en0: DNSServiceRegister answered "
                            "kDNSServiceErr_PolicyDenied (-65570)"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


def refused_by_the_call(dnssd):
    dnssd.refuse = -65570


def raising_as_it_starts(dnssd):
    dnssd.index_error = OSError(6, "Device not configured")


@pytest.mark.asyncio
@pytest.mark.parametrize("refusing, indexes, cause, calls", [
    (refused_by_the_call, None, "DNSServiceRegister answered kDNSServiceErr_PolicyDenied (-65570)", 4),
    (lambda dnssd: None, {"en0": 0}, "en0 has no interface index, and index 0 would advertise on every interface", 0),
    (raising_as_it_starts, None, "the registration could not start: OSError(6, 'Device not configured')", 0),
], ids=["refused by the call", "no interface index", "a start that raised"])
async def test_retrying_a_refusal_that_stays_the_same_pushes_no_row_revision(tmp_path, monkeypatch, dnssd_of_the_test,
                                                                             refusing, indexes, cause, calls):
    dnssd = dnssd_of_the_test
    refusing(dnssd)
    env = await advertised_at(tmp_path, monkeypatch, dnssd, indexes=indexes)
    try:
        await refused_at(env)
        refused, revs = bonjour_on_row(env), list(env.revs)
        for _ in range(3):
            await retried(env, dnssd)
        assert (len(dnssd.calls), env.revs, bonjour_on_row(env)) == (calls, revs, refused)
        assert refused == {"state": "refused", "renamed": None, "cause": cause}
        assert env.logs == [f"Bonjour could not register on en0: {cause}"]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_retry_still_registering_is_kept_by_the_readings_after_it(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    dnssd.refuse = -65570
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    try:
        await refused_at(env)
        refused = bonjour_on_row(env)
        dnssd.refuse = None
        # mDNSResponder takes the next call and has not answered when the readings after it come.
        dnssd.silent = True
        await a_reading(env, dnssd)
        retry = advertisement(env)
        await readings(env, 3)
        assert (len(dnssd.calls), len(dnssd.live), dnssd.deallocated, advertisement(env)) == (2, 1, [], retry)
        # It still shows the refusal it retries, until mDNS answers.
        assert bonjour_on_row(env) == refused
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_a_refusal_that_comes_back_after_a_success_is_logged_again(tmp_path, monkeypatch, dnssd_of_the_test):
    dnssd = dnssd_of_the_test
    env = await advertised_at(tmp_path, monkeypatch, dnssd)
    said = "Bonjour could not register on en0: mDNSResponder answered kDNSServiceErr_ServiceNotRunning (-65563)"
    try:
        await settled(lambda: (env.switch.network() or {}).get("bonjour") == REGISTERED)
        error_reply(dnssd.live[0])
        await refused_at(env)
        assert env.logs == [said]
        await a_reading(env, dnssd)
        await settled(lambda: env.switch.network()["bonjour"] == REGISTERED)
        error_reply(dnssd.live[0])
        await refused_at(env)
        assert env.logs == [said, said]
        env.logs.clear()
    finally:
        await env.context.__aexit__(None, None, None)
