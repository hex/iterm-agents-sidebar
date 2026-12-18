# ABOUTME: Runs sender.py on loopback against a test receiver standing in for the phone, to catch sender bugs that would
# ABOUTME: pass silently on the iPhone: drops by age, catching_up first, resuming only at a keyframe, the byte accounting,
# ABOUTME: and the two caps on the bytes in flight, a small SO_SNDBUF and a budget on the bytes the phone has not echoed.
import json
import os
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import sender
import summarize
from phone_queue import AGE_BOUND_NS

HERE = Path(__file__).parent
STREAMS = os.environ.get("LINK_STREAMS", str(HERE / "Streams"))
STREAM = "pane-phone-stream"


@pytest.fixture(scope="module", autouse=True)
def streams_made():
    if not (Path(STREAMS) / f"{STREAM}.json").exists():
        pytest.fail(f"no {STREAM} in {STREAMS}: run make-streams.sh first, or set LINK_STREAMS")


class Receiver:
    """Reads the sender's messages as the app would and echoes each unit at once, on the Mac's own clock, so the
    offset between the two clocks is zero. The rate limits how fast it reads, in bytes a second."""

    def __init__(self, port: int, token: str, rate: float | None = None, stop_after: int | None = None):
        self.sock = socket.socket()
        if rate is not None:
            # A small receive window, so a slow reader backs the sender up as a slow link would.
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 32768)
        self.sock.connect(("127.0.0.1", port))
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock.sendall((token + "\n").encode())
        self.rate = rate
        self.stop_after = stop_after
        self.got: list[tuple] = []
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _exactly(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(min(n - len(data), 4096))
            if not chunk:
                raise EOFError
            data += chunk
            if self.rate:
                time.sleep(len(chunk) / self.rate)
        return data

    def _send(self, kind: int, body: bytes) -> None:
        self.sock.sendall(sender.message(kind, body))

    def _run(self) -> None:
        try:
            while True:
                kind, length = sender.MESSAGE_HEAD.unpack(self._exactly(sender.MESSAGE_HEAD.size))
                body = self._exactly(length)
                t = time.monotonic_ns()
                if kind == sender.UNIT:
                    seq, frame, keyframe = sender.UNIT_HEAD.unpack_from(body)
                    self.got.append(("unit", seq, frame, bool(keyframe)))
                    self._send(sender.ECHO, sender.ECHO_BODY.pack(seq, frame, t, t))
                    if self.stop_after is not None and len(self.got) > self.stop_after:
                        # As a phone whose app iOS suspended: connected, reading nothing.
                        time.sleep(60)
                        return
                elif kind == sender.NOTICE:
                    (first,) = sender.NOTICE_BODY.unpack(body)
                    self.got.append(("notice", first))
                    self._send(sender.HEARD, sender.HEARD_BODY.pack(first, t))
                elif kind == sender.PING:
                    (ping,) = sender.PING_BODY.unpack(body)
                    self._send(sender.PONG, sender.PONG_BODY.pack(ping, t))
                elif kind == sender.HELLO:
                    self.got.append(("hello", json.loads(body)))
                elif kind == sender.END:
                    self.got.append(("end",))
                    self.sock.close()
                    return
        except BaseException as error:  # the check reads it
            self.error = error


@pytest.fixture(scope="module")
def link_check(tmp_path_factory):
    """The app's own Link, built for the Mac with VideoDecode's decoder and marker reader, as the app builds them."""
    binary = tmp_path_factory.mktemp("link-check") / "link-check"
    sources = [HERE / "App" / "Link.swift", HERE / "../VideoDecode/App/Decoder.swift",
               HERE / "../VideoDecode/App/StreamFile.swift", HERE / "LinkCheck" / "main.swift"]
    subprocess.run(["taskpolicy", "-b", "swiftc", "-O", "-o", str(binary), *map(str, sources)], check=True)
    return binary


def run_sender(tmp_path, *options, seconds=6, rate=None, token=None, stop_after=None, expect_exit=0, phone=None):
    """Runs one sender on loopback, connects a receiver, and returns the results and what the receiver got."""
    run_token = secrets.token_hex(16)
    port_file = tmp_path / "port"
    out = tmp_path / "result.json"
    process = subprocess.Popen(
        [sys.executable, str(HERE / "sender.py"), "--host", "127.0.0.1", "--port-file", str(port_file), "--mode", "video",
         "--streams", STREAMS, "--stream", STREAM, "--seconds", str(seconds), "--pings", "3", "--accept-timeout", "20",
         "--out", str(out), *options],
        env=dict(os.environ, LINK_TOKEN=run_token), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(100):
        if port_file.exists() and port_file.read_text().endswith("\n"):
            break
        time.sleep(0.05)
    port = int(port_file.read_text())
    if token is not None:
        wrong = Receiver(port, token)
        wrong.thread.join(timeout=5)
        assert isinstance(wrong.error, (EOFError, ConnectionResetError)), wrong.error
    if phone is not None:
        app = subprocess.Popen([str(phone), "-host", "127.0.0.1", "-port", str(port), "-token", run_token],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        output, _ = process.communicate(timeout=seconds + 180)
        app_output, _ = app.communicate(timeout=30)
        assert (process.returncode, app.returncode) == (0, 0), output + app_output
        return json.loads(out.read_text()), app_output, output, run_token
    receiver = Receiver(port, run_token, rate=rate, stop_after=stop_after)
    output, _ = process.communicate(timeout=seconds + 180)
    assert process.returncode == expect_exit, output
    if stop_after is None:
        receiver.thread.join(timeout=10)
        assert receiver.error is None, receiver.error
    return json.loads(out.read_text()), receiver.got, output, run_token


def check_resumes_only_at_keyframes(got):
    """What the phone sees: after every notice, a keyframe first; otherwise each unit the one after the last."""
    last = None
    after_notice = False
    for item in got:
        if item[0] == "notice":
            after_notice = True
        elif item[0] == "unit":
            _, seq, _, keyframe = item
            if after_notice:
                assert keyframe, f"unit {seq} came first after a catching_up and is no keyframe"
                assert seq > last
                after_notice = False
            elif last is not None:
                assert seq == last + 1, f"unit {seq} followed {last} with no catching_up between"
            last = seq


def test_a_fast_receiver_gets_every_unit_in_order_and_the_accounting_reads_zero_once_drained(tmp_path):
    result, got, output, token = run_sender(tmp_path, "--lowat", "16384")
    units = [item for item in got if item[0] == "unit"]
    assert [u[1] for u in units] == list(range(180))
    assert result["dropped"] == [] and result["skipped"] == [] and result["notices"] == []
    assert all("echo_arrived" in u for u in result["units"])
    assert result["lowat_read"] == 16384
    last = result["samples"][-1]
    assert (last["unsent"], last["sb_bytes"], last["transport_held"]) == (0, 0, 0)
    assert result["send_buffer_drained_after_ns"] is not None
    text = json.dumps(result)
    assert "127.0.0.1" not in text and token not in text
    figures = summarize.summarize(result, [])
    # The receiver stamps on the Mac's own clock, so the estimated offset is the truth, zero, within its bound.
    assert abs(figures["clock"]["offset_change_ms"]) <= 2 * figures["clock"]["bound_ms"]
    assert figures["markers"]["read"] == 180 and figures["units"]["dropped"] == 0
    assert 0 <= figures["record_to_decode_ms"]["median"] < 50
    assert "127.0.0.1" not in output and token not in output


def test_a_phone_that_stops_reading_ends_the_run_at_its_deadline_with_what_was_recorded(tmp_path):
    began = time.monotonic()
    result, _, output, _ = run_sender(tmp_path, "--deadline", "12", seconds=30, stop_after=10, expect_exit=1)
    assert time.monotonic() - began < 30
    assert "the run failed: TimeoutError" in output
    assert result["error"].startswith("TimeoutError")
    assert sum(1 for u in result["units"] if "echo_arrived" in u) == 10
    assert result["samples"]


def test_the_apps_link_decodes_every_unit_and_reads_each_marker(tmp_path, link_check):
    result, app_output, _, _ = run_sender(tmp_path, seconds=6, phone=link_check)
    assert "run over: 180 units, 180 decoded, 0 catching up" in app_output
    figures = summarize.summarize(result, [])
    assert figures["markers"] == {"read": 180, "wrong frame": 0, "corrupt": 0, "unread": 0, "decode error": 0,
                                  "not decoded (gap)": 0, "no echo": 0}
    assert len(result["pings"]) == 6


def test_the_wrong_token_is_refused_and_the_run_goes_on_for_the_right_one(tmp_path):
    result, got, output, _ = run_sender(tmp_path, seconds=2, token=secrets.token_hex(16))
    assert "did not send the run's token" in output
    assert [u[1] for u in got if u[0] == "unit"] == list(range(60))


@pytest.mark.parametrize("write", ["drain", "gated"])
def test_a_slow_receiver_loses_units_by_age_and_resumes_at_a_keyframe(tmp_path, write):
    result, got, _, _ = run_sender(tmp_path, "--write", write, "--lowat", "16384", seconds=8, rate=60_000)
    assert result["notices"], "a receiver at a quarter of the stream's rate never fell behind"
    assert [item for item in got if item[0] == "notice"] == [("notice", n["first_dropped"]) for n in result["notices"]]
    check_resumes_only_at_keyframes(got)
    for unit in result["units"]:
        if "taken" in unit:
            assert unit["taken"] - unit["queued"] <= AGE_BOUND_NS + 20_000_000, unit
    dropped = set(result["dropped"])
    assert not dropped & {u[1] for u in got if u[0] == "unit"}
    assert all(n["first_dropped"] in dropped for n in result["notices"])
    figures = summarize.summarize(result, [])
    assert figures["worst_wait_ms"] is not None and figures["worst_wait_ms"] > 500
    assert all(w["resumed_keyframe"] for w in figures["drops"] if "resumed_keyframe" in w)


def test_the_gateways_write_path_lets_unsent_bytes_pass_the_low_water_mark(tmp_path):
    # Why the gated arm exists: write then drain hands send() each unit at once, and macOS's send() takes bytes up to
    # the send buffer whatever TCP_NOTSENT_LOWAT says; only select() and kqueue honour the mark.
    result, _, _, _ = run_sender(tmp_path, "--write", "drain", "--lowat", "16384", seconds=8, rate=60_000)
    largest = max(u["bytes"] for u in result["units"]) + sender.MESSAGE_HEAD.size + sender.UNIT_HEAD.size
    assert max(s["unsent"] for s in result["samples"]) > 16384 + largest


def test_the_gated_writer_keeps_the_unsent_bytes_near_the_low_water_mark(tmp_path):
    result, _, _, _ = run_sender(tmp_path, "--write", "gated", "--lowat", "16384", seconds=8, rate=60_000)
    largest = max(u["bytes"] for u in result["units"]) + sender.MESSAGE_HEAD.size + sender.UNIT_HEAD.size
    peak = max(s["unsent"] for s in result["samples"])
    assert peak <= 16384 + largest, (peak, largest)


def test_a_budget_smaller_than_a_keyframe_still_relays_every_unit_to_a_fast_receiver(tmp_path):
    result, got, _, _ = run_sender(tmp_path, "--write", "gated", "--lowat", "16384", "--budget", "32768")
    assert max(u["bytes"] for u in result["units"] if u["keyframe"]) > 32768
    assert [u[1] for u in got if u[0] == "unit"] == list(range(180))
    assert result["dropped"] == [] and result["skipped"] == [] and result["notices"] == []
    assert result["budget"] == 32768
    assert result["samples"][-1]["unacked_app"] == 0


def test_a_budget_holds_the_unechoed_bytes_while_the_head_still_ages_and_drops(tmp_path):
    result, got, _, _ = run_sender(tmp_path, "--write", "gated", "--lowat", "16384", "--budget", "32768", seconds=8,
                                   rate=60_000)
    largest = max(u["bytes"] for u in result["units"]) + sender.MESSAGE_HEAD.size + sender.UNIT_HEAD.size
    peak = max(s["unacked_app"] for s in result["samples"])
    assert 0 < peak <= 32768 + largest, (peak, largest)
    assert result["notices"], "a receiver at a quarter of the stream's rate never fell behind"
    assert [item for item in got if item[0] == "notice"] == [("notice", n["first_dropped"]) for n in result["notices"]]
    check_resumes_only_at_keyframes(got)
    for unit in result["units"]:
        if "taken" in unit:
            assert unit["taken"] - unit["queued"] <= AGE_BOUND_NS + 20_000_000, unit
    figures = summarize.summarize(result, [])
    assert figures["budget"] == 32768
    assert figures["bytes"]["unacked_app_peak"] == peak
    assert figures["bytes"]["past_queue_peak"] is not None
    assert all(w["resumed_keyframe"] for w in figures["drops"] if "resumed_keyframe" in w)


def test_the_send_buffer_size_set_and_the_sizes_macos_kept_are_recorded(tmp_path):
    # Whether macOS keeps the size is what the iPhone runs measure, so no read-back value is pinned here.
    result, _, _, _ = run_sender(tmp_path, "--write", "gated", "--lowat", "16384", "--sndbuf", "32768")
    assert result["sndbuf_set"] == 32768
    assert isinstance(result["sndbuf_read"], int) and result["sndbuf_read"] > 0
    assert all(isinstance(s["so_sndbuf"], int) and s["so_sndbuf"] > 0 for s in result["samples"])
    figures = summarize.summarize(result, [])
    assert (figures["sndbuf_set"], figures["sndbuf_read"]) == (32768, result["sndbuf_read"])
    assert 0 < figures["bytes"]["so_sndbuf_least"] <= figures["bytes"]["so_sndbuf_peak"]
    assert figures["budget"] == 0 and figures["bytes"]["unacked_app_peak"] is None


def test_a_budget_without_the_gated_writer_is_refused_before_listening(tmp_path):
    process = subprocess.run(
        [sys.executable, str(HERE / "sender.py"), "--host", "127.0.0.1", "--port-file", str(tmp_path / "port"),
         "--mode", "video", "--streams", STREAMS, "--out", str(tmp_path / "result.json"), "--budget", "32768"],
        env=dict(os.environ, LINK_TOKEN=secrets.token_hex(16)), capture_output=True, text=True)
    assert process.returncode == 2
    assert "--budget waits in the gated writer; it needs --write gated, not --write drain" in process.stderr
    assert not (tmp_path / "port").exists()
