# ABOUTME: The Mac side of the link latency spike: a one-phone listener that paces a generated H.264 stream in real time
# ABOUTME: through decision 7's queue, writes it as the gateway's written() does or under a cap on the bytes in flight, and
# ABOUTME: records where the bytes wait.
import argparse
import asyncio
import hmac
import json
import os
import platform
import select
import socket
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from phone_queue import AGE_BOUND_NS, CatchingUp, Outstanding, PhoneQueue, Unit

#: From the macOS SDK headers (MacOSX27.2.sdk): netinet/tcp.h and sys/socket.h.
TCP_NOTSENT_LOWAT = 0x201
TCP_CONNECTION_INFO = 0x106
SO_NWRITE = 0x1024
if hasattr(socket, "TCP_NOTSENT_LOWAT") and socket.TCP_NOTSENT_LOWAT != TCP_NOTSENT_LOWAT:
    sys.exit(f"socket.TCP_NOTSENT_LOWAT is {socket.TCP_NOTSENT_LOWAT:#x}, the SDK header says {TCP_NOTSENT_LOWAT:#x}")

#: The head of struct tcp_connection_info: state, two window scales and a pad byte, thirteen 32-bit fields (options
#: through the bit field), then txpackets, txbytes and txretransmitbytes, each 64-bit and 8-aligned.
CONNECTION_INFO = struct.Struct("<4B13I3Q")

#: Every message, both ways: kind (1 byte), payload length (4 bytes, big-endian), payload.
MESSAGE_HEAD = struct.Struct(">BI")
HELLO, UNIT, NOTICE, PING, END = 0, 1, 2, 3, 4
ECHO, PONG, HEARD = 0x10, 0x11, 0x12
UNIT_HEAD = struct.Struct(">QHB")  # seq, frame index, keyframe
NOTICE_BODY = struct.Struct(">Q")  # first dropped seq
PING_BODY = struct.Struct(">I")  # ping id
ECHO_BODY = struct.Struct(">QiQQ")  # seq, marker, received at, decoded at (phone ns)
PONG_BODY = struct.Struct(">IQ")  # ping id, phone ns
HEARD_BODY = struct.Struct(">QQ")  # first dropped seq, phone ns
#: The phone's first bytes: the run's token as 32 hex characters and a newline.
TOKEN_LENGTH = 33
#: How often the gated writer asks select() whether the socket is writable: added latency of at most this much.
GATE_POLL_S = 0.002
SAMPLE_S = 0.1


def now() -> int:
    return time.monotonic_ns()


def message(kind: int, payload: bytes) -> bytes:
    return MESSAGE_HEAD.pack(kind, len(payload)) + payload


@dataclass(frozen=True)
class Frame:
    index: int
    keyframe: bool
    data: bytes


def load_stream(folder: Path, name: str) -> tuple[dict, list[Frame]]:
    """A generated stream as the sender loops it: it must start on a keyframe, have one every 2 s and nowhere else,
    last a whole number of 2 s periods, and fit the marker's index bits, so the loop keeps the period."""
    manifest = json.loads((folder / f"{name}.json").read_text())
    data = (folder / f"{name}.h264").read_bytes()
    records = manifest["frames"]
    fps = manifest["fps"]
    period = 2 * fps
    indices = [record["index"] for record in records]
    if indices != list(range(len(records))):
        raise ValueError(f"{name}: frames {indices[:5]}... are not every index from 0; the encoder dropped some")
    if len(records) % period or len(records) > 1 << manifest["markerIndexBits"]:
        raise ValueError(f"{name}: {len(records)} frames is not a whole number of 2 s periods within the marker's index")
    keyframes = [record["index"] for record in records if record["keyframe"]]
    if keyframes != list(range(0, len(records), period)):
        raise ValueError(f"{name}: keyframes at {keyframes}, expected every {period} frames from 0")
    frames = []
    for record in records:
        chunk = data[record["offset"]:record["offset"] + record["length"]]
        if len(chunk) != record["length"] or not (chunk.startswith(b"\0\0\1") or chunk.startswith(b"\0\0\0\1")):
            raise ValueError(f"{name}: frame {record['index']} is not an Annex B unit inside the stream's bytes")
        frames.append(Frame(record["index"], record["keyframe"], chunk))
    return manifest, frames


def sysctl(name: str) -> int:
    return int(subprocess.run(["/usr/sbin/sysctl", "-n", name], check=True, capture_output=True, text=True).stdout)


class Run:
    """One phone's connection for one run: the queue, the writer, the reader of echoes, and the sampler."""

    def __init__(self, args, manifest, frames, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.args = args
        self.manifest = manifest
        self.frames = frames
        self.reader = reader
        self.writer = writer
        self.sock = writer.get_extra_info("socket")
        self.queue = PhoneQueue()
        #: With --budget, the units sent whose echo has not come back; None runs with no budget.
        self.outstanding = Outstanding(args.budget) if args.budget else None
        self.queue_changed = asyncio.Event()
        self.producing = False
        self.bytes_written = 0
        self.units: dict[int, dict] = {}
        self.notices: list[dict] = []
        self.samples: list[dict] = []
        self.pings: list[dict] = []
        self.pending_pings: dict[int, asyncio.Future] = {}
        self.ping_id = 0
        self.ended = False
        self.lowat_read: int | None = None
        self.sndbuf_read: int | None = None
        self.drain_ns: int | None = None
        self.tasks: list[asyncio.Task] = []

    # Writing

    async def send(self, payload: bytes) -> tuple[int, int]:
        """Writes as phone_gateway.written does: write, then drain. Returns how many bytes the transport held after
        the write and how long drain waited, in ns."""
        self.writer.write(payload)
        self.bytes_written += len(payload)
        held = self.writer.transport.get_write_buffer_size()
        began = now()
        await self.writer.drain()
        return held, now() - began

    def writable(self) -> bool:
        return bool(select.select([], [self.sock.fileno()], [], 0)[1])

    def admits(self) -> bool:
        """Whether the budget lets the next unit go; always, with no budget. A reader that ended would never bring the
        bytes back under the budget, so its error is raised here rather than at the run's deadline."""
        if self.outstanding is None:
            return True
        reader = self.tasks[0]
        if reader.done():
            reader.result()
            raise RuntimeError("the phone's reader ended while units waited for their echoes")
        return self.outstanding.admits()

    async def relay(self) -> None:
        """Takes the queue's head for the socket until production has ended and the queue is empty."""
        while self.producing or self.queue:
            if not self.queue:
                self.queue_changed.clear()
                await self.queue_changed.wait()
                continue
            if self.args.write == "gated":
                # The head stays in the queue, where its age counts, until the socket says it is writable and the
                # budget, if any, admits it.
                while self.queue and not (self.writable() and self.admits()):
                    self.queue.expire(now())
                    await asyncio.sleep(GATE_POLL_S)
            item = self.queue.take(now())
            if item is None:
                continue
            taken = now()
            if isinstance(item, CatchingUp):
                self.notices.append({"first_dropped": item.first_dropped, "taken": taken, "dropped_by_then": len(self.queue.dropped)})
                await self.send(message(NOTICE, NOTICE_BODY.pack(item.first_dropped)))
                continue
            record = self.units[item.seq]
            record["taken"] = taken
            payload = message(UNIT, UNIT_HEAD.pack(item.seq, item.frame, item.keyframe) + item.data)
            if self.outstanding is not None:
                # Counted before the write, so an echo that comes back while drain() waits finds it outstanding.
                self.outstanding.sent(item.seq, len(payload))
            held, waited = await self.send(payload)
            record["transport_held"] = held
            record["drain_wait"] = waited

    async def produce(self, seconds: float) -> None:
        """Queues the stream's units at the stream's frame rate, looped, each stamped when queued."""
        fps = self.manifest["fps"]
        count = round(seconds * fps)
        start = now()
        for seq in range(count):
            due = start + seq * 1_000_000_000 // fps
            wait = due - now()
            if wait > 0:
                await asyncio.sleep(wait / 1e9)
            frame = self.frames[seq % len(self.frames)]
            queued = now()
            self.units[seq] = {"seq": seq, "frame": frame.index, "keyframe": frame.keyframe, "bytes": len(frame.data),
                               "due": due, "queued": queued}
            self.queue.offer(Unit(seq, frame.index, frame.keyframe, frame.data, queued), queued)
            self.queue_changed.set()
        self.producing = False
        self.queue_changed.set()

    # Reading

    async def read_phone(self) -> None:
        while True:
            try:
                head = await self.reader.readexactly(MESSAGE_HEAD.size)
                kind, length = MESSAGE_HEAD.unpack(head)
                body = await self.reader.readexactly(length)
            except (asyncio.IncompleteReadError, ConnectionResetError):
                if not self.ended:
                    raise RuntimeError("the phone closed the connection before the run ended")
                return
            arrived = now()
            if kind == ECHO:
                seq, marker, received, decoded = ECHO_BODY.unpack(body)
                record = self.units.get(seq)
                if record is None or "taken" not in record:
                    raise RuntimeError(f"the phone echoed unit {seq}, which was never sent")
                record.update({"echo_arrived": arrived, "marker": marker, "phone_received": received, "phone_decoded": decoded})
                if self.outstanding is not None:
                    self.outstanding.acknowledged(seq)
            elif kind == PONG:
                ping, phone = PONG_BODY.unpack(body)
                self.pending_pings.pop(ping).set_result((arrived, phone))
            elif kind == HEARD:
                first, phone = HEARD_BODY.unpack(body)
                notice = next(n for n in self.notices if n["first_dropped"] == first and "heard_arrived" not in n)
                notice.update({"heard_arrived": arrived, "phone_heard": phone})
            else:
                raise RuntimeError(f"the phone sent a message of unknown kind {kind}")

    async def ping(self, count: int, gap_s: float) -> None:
        """Round trips with no video moving: each ping waits for its pong before the next."""
        for _ in range(count):
            self.ping_id += 1
            future = asyncio.get_running_loop().create_future()
            self.pending_pings[self.ping_id] = future
            sent = now()
            await self.send(message(PING, PING_BODY.pack(self.ping_id)))
            arrived, phone = await asyncio.wait_for(future, timeout=5)
            self.pings.append({"id": self.ping_id, "sent": sent, "arrived": arrived, "phone": phone,
                               "phase": "before" if not self.units else "after"})
            await asyncio.sleep(gap_s)

    # Sampling

    def sample(self) -> dict:
        info = CONNECTION_INFO.unpack_from(self.sock.getsockopt(socket.IPPROTO_TCP, TCP_CONNECTION_INFO, 512))
        cwnd, snd_wnd, sbbytes, srtt = info[9], info[10], info[11], info[14]
        txbytes, retransmitted = info[18], info[19]
        held = self.writer.transport.get_write_buffer_size()
        to_kernel = self.bytes_written - held
        unsent = to_kernel - (txbytes - retransmitted)
        so_nwrite = self.sock.getsockopt(socket.SOL_SOCKET, SO_NWRITE)
        t = now()
        return {"t": t, "so_nwrite": so_nwrite,
                "so_sndbuf": self.sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF), "sb_bytes": sbbytes,
                "unsent": unsent, "in_flight": sbbytes - unsent, "cwnd": cwnd, "snd_wnd": snd_wnd, "srtt_ms": srtt,
                "retransmitted": retransmitted, "transport_held": held, "queue_units": self.queue.waiting_units(),
                "queue_bytes": self.queue.waiting_bytes(), "queue_head_age": self.queue.head_age(t),
                "past_queue": held + so_nwrite,
                "unacked_app": self.outstanding.bytes if self.outstanding is not None else None}

    async def sampler(self) -> None:
        while not self.ended:
            self.samples.append(self.sample())
            await asyncio.sleep(SAMPLE_S)

    async def drained(self, limit_s: float) -> int | None:
        """Waits until the transport and the socket hold nothing unacknowledged; ns taken, or None past the limit."""
        began = now()
        while now() - began < limit_s * 1e9:
            last = self.sample()
            if last["transport_held"] == 0 and last["sb_bytes"] == 0:
                return now() - began
            await asyncio.sleep(0.01)
        return None

    async def echoes_in(self, limit_s: float) -> None:
        began = now()
        while now() - began < limit_s * 1e9:
            if all("echo_arrived" in r for r in self.units.values() if "taken" in r):
                return
            await asyncio.sleep(0.05)

    # The run

    async def run(self) -> dict:
        if self.args.sndbuf:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, self.args.sndbuf)
        self.sndbuf_read = self.sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        if self.args.lowat:
            self.sock.setsockopt(socket.IPPROTO_TCP, TCP_NOTSENT_LOWAT, self.args.lowat)
        self.lowat_read = self.sock.getsockopt(socket.IPPROTO_TCP, TCP_NOTSENT_LOWAT)
        self.tasks = [asyncio.create_task(self.read_phone()), asyncio.create_task(self.sampler())]
        await self.send(message(HELLO, json.dumps(dict(self.manifest, frames=[])).encode()))
        await self.ping(self.args.pings, 0.1)
        if self.args.mode == "video":
            self.producing = True
            self.tasks.append(asyncio.create_task(self.relay()))
            await self.produce(self.args.seconds)
            await self.tasks[-1]
            self.drain_ns = await self.drained(120)
            await self.echoes_in(10)
            await self.ping(self.args.pings, 0.1)
        self.ended = True
        await self.send(message(END, b""))
        await self.tasks[1]
        self.samples.append(self.sample())
        self.writer.close()
        await self.tasks[0]
        return self.results()

    async def stop(self) -> None:
        """Ends a run that failed: its tasks are cancelled and their outcomes collected, so none is left unread."""
        self.ended = True
        self.writer.close()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def results(self) -> dict:
        """What the run recorded so far: all of it at the end, or up to a failure, which the caller names."""
        return {
            "mode": self.args.mode, "write": self.args.write, "lowat_set": self.args.lowat, "lowat_read": self.lowat_read,
            "sndbuf_set": self.args.sndbuf, "sndbuf_read": self.sndbuf_read, "budget": self.args.budget,
            "gate_poll_s": GATE_POLL_S if self.args.write == "gated" else None, "age_bound_ns": AGE_BOUND_NS,
            "seconds": self.args.seconds if self.args.mode == "video" else 0,
            "stream": {k: v for k, v in self.manifest.items() if k != "frames"},
            "keyframe_bytes": sorted({len(f.data) for f in self.frames if f.keyframe}),
            "send_buffer_drained_after_ns": self.drain_ns,
            "dropped": self.queue.dropped, "skipped": self.queue.skipped, "notices": self.notices,
            "units": list(self.units.values()), "pings": self.pings, "samples": self.samples,
        }


async def serve(args) -> dict:
    token = os.environ.get("LINK_TOKEN", "")
    if len(token) != TOKEN_LENGTH - 1 or any(c not in "0123456789abcdef" for c in token):
        raise SystemExit("LINK_TOKEN must hold the run's token, 32 lowercase hex characters")
    manifest, frames = load_stream(Path(args.streams), args.stream)
    phone: asyncio.Future = asyncio.get_running_loop().create_future()

    async def accept(reader, writer):
        if phone.done():
            writer.close()
            return
        try:
            first = await asyncio.wait_for(reader.readexactly(TOKEN_LENGTH), timeout=10)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionResetError):
            first = b""
        if not hmac.compare_digest(first, (token + "\n").encode()) or phone.done():
            print("sender: a connection did not send the run's token; closed it", flush=True)
            writer.close()
            return
        phone.set_result((reader, writer))

    server = await asyncio.start_server(accept, args.host, args.port)
    port = server.sockets[0].getsockname()[1]
    Path(args.port_file).write_text(f"{port}\n")
    print(f"sender: listening on port {port}", flush=True)
    try:
        reader, writer = await asyncio.wait_for(phone, timeout=args.accept_timeout)
    except asyncio.TimeoutError:
        raise SystemExit(f"sender: no phone sent the token within {args.accept_timeout} s")
    finally:
        server.close()
    run = Run(args, manifest, frames, reader, writer)
    deadline = args.deadline if args.deadline is not None else (args.seconds if args.mode == "video" else 0) + 180
    try:
        result = await asyncio.wait_for(run.run(), timeout=deadline)
    except Exception as error:  # the run failed or outlived its deadline: keep what it recorded, and say why
        await run.stop()
        result = run.results()
        result["error"] = f"{type(error).__name__}: {error}" if str(error) else f"{type(error).__name__} (deadline {deadline} s)"
    result["mac"] = {"python": platform.python_version(), "macos": platform.mac_ver()[0],
                     "tcp_sendspace": sysctl("net.inet.tcp.sendspace"),
                     "tcp_autosndbufmax": sysctl("net.inet.tcp.autosndbufmax")}
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="One run of the link latency spike, for one phone.")
    parser.add_argument("--host", required=True, help="the address to listen on")
    parser.add_argument("--port", type=int, default=0, help="the port, by default one the system picks")
    parser.add_argument("--port-file", required=True, help="where to write the port listened on")
    parser.add_argument("--mode", choices=["video", "rtt"], required=True)
    parser.add_argument("--write", choices=["drain", "gated"], default="drain",
                        help="drain: write then drain, as phone_gateway.written; gated: also wait for select() to "
                             "report the socket writable before taking each unit from the queue")
    parser.add_argument("--lowat", type=int, default=0, help="TCP_NOTSENT_LOWAT in bytes; 0 leaves it unset")
    parser.add_argument("--sndbuf", type=int, default=0, help="SO_SNDBUF in bytes, set before the hello; 0 leaves it "
                                                              "as macOS sets it")
    parser.add_argument("--budget", type=int, default=0, help="with --write gated, the bytes of units sent and not yet "
                                                              "echoed that the next unit waits under; 0 sets none")
    parser.add_argument("--streams", required=True, help="the folder of generated streams")
    parser.add_argument("--stream", default="pane-phone-stream")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--pings", type=int, default=20, help="round trips before the video and after it")
    parser.add_argument("--accept-timeout", type=float, default=180)
    parser.add_argument("--deadline", type=float, help="seconds the run may take once the phone is in; by default the "
                                                       "video's length and 180 s")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.sndbuf < 0 or args.budget < 0:
        parser.error(f"--sndbuf {args.sndbuf} and --budget {args.budget} must be 0 or above")
    if args.budget and args.write != "gated":
        parser.error(f"--budget waits in the gated writer; it needs --write gated, not --write {args.write}")
    out = Path(args.out)
    if out.exists():
        raise SystemExit(f"{out} exists; each run writes a file of its own")
    result = asyncio.run(serve(args))
    out.write_text(json.dumps(result) + "\n")
    print(f"sender: wrote {out}", flush=True)
    if "error" in result:
        raise SystemExit(f"sender: the run failed: {result['error']}")


if __name__ == "__main__":
    main()
