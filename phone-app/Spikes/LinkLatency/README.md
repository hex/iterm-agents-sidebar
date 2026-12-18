# Link latency spike

Throwaway. It answers section 6, item 9 of
[the phone video design](../../../docs/superpowers/specs/2026-12-04-phone-video-design.md):
how late the picture is on a link throttled below the stream's rate, with and
without `TCP_NOTSENT_LOWAT` on the video socket; whether macOS then keeps
unsent bytes in the sender's own queue, where decision 7's 500 ms age bound
counts them; how large the send buffer grows; and the worst wait of decision 3
for a phone that fell behind, against the 3.2 s that decision works out.
A second round answers Open questions 10: against the gated writer, two caps
on the bytes sent and not yet acknowledged, a small `SO_SNDBUF` on the socket
and a budget on the bytes of units the phone has not echoed.

## Parts

- `make-streams.sh` builds the video decode spike's generator and writes three
  synthetic streams into `Streams/` (git-ignored; `STREAMS` moves it):
  `pane-phone`, the 1600 by 1000 pane scaled to 1180 by 738 (the size decision
  3 builds its 3.2 s on), `idle`, `stream` and `flood`, at
  `BITRATE=1500000` (decision 3's ruled target), 30 fps, 10 s, a keyframe
  every 2 s. The generator captures nothing from the screen. Each frame's marker carries
  its index. The run's log gives each stream's rate and keyframe sizes.
- `sender.py` is the Mac side, Python asyncio. It listens on one address and
  a port the system picks (never the gateway's), accepts the first connection
  whose first 33 bytes are the run's token (32 hex characters from
  `LINK_TOKEN` and a newline), closes any other, stops listening, and exits
  when the run ends. It loops the stream in real time, queueing unit `seq`
  at its due time, stamped then, into `phone_queue.PhoneQueue`, decision 7's
  queue (500 ms age drop of the unit and every unit behind it, one
  `catching_up` notice at the head, nothing until the next keyframe).
  `--write drain` (default) writes each unit as the gateway's `written()`
  does, `writer.write` then `await writer.drain()`. `--write gated` also keeps
  the head in the queue, its age still counting, until `select()` reports
  the socket writable, polled every 2 ms: not the gateway's path (below).
  `--lowat <bytes>` sets `TCP_NOTSENT_LOWAT` (0x201 in the SDK's
  `netinet/tcp.h`); 0 leaves it unset. `--sndbuf <bytes>` sets `SO_SNDBUF`
  before the hello and records the size read back right after it
  (`sndbuf_read`, read in every run); 0, the default, leaves the buffer to
  grow as macOS grows it. `--budget <bytes>`, with `--write gated` only, also
  keeps the head in the queue, its age still counting, while the bytes of the
  units sent and not yet echoed, `phone_queue.Outstanding`, are at or over
  the budget; a unit larger than the budget goes out when they are under it.
  The app's echo of each unit is its acknowledgement, so the app needs no change.
  Notices and pings are not counted, but a notice at the head waits behind the
  budget as a unit does. Every 100 ms it samples `SO_NWRITE`
  (0x1024, `sys/socket.h`), `SO_SNDBUF`, `TCP_CONNECTION_INFO` (0x106), the
  transport's write buffer, the queue's units, bytes and oldest age, the bytes
  past the queue (`past_queue`: the transport's buffer and `SO_NWRITE`) and the
  unechoed bytes (`unacked_app`, with a budget only). It
  pings the phone before and after the video. Results hold no address and no
  token.
- `App/` is the iPhone side (XcodeGen, bundle id
  `com.hexul.agents-sidebar.link-latency-spike`, built against
  `../VideoDecode/App/Decoder.swift` and `StreamFile.swift` by path). Launched
  with `-host`, `-port` and `-token`, it connects with Nagle off, sends the
  token, decodes each unit with a `VTDecompressionSession`, reads its marker,
  and echoes `{seq, marker, received at, decoded at}` on the same connection,
  stamped on `CLOCK_MONOTONIC_RAW`. It decodes a keyframe always and a P-frame
  only right after the unit before it decoded (decision 11). It answers a
  ping with its clock and a `catching_up` with the time it read it, keeps the
  screen on, and exits at the run's end.
- `summarize.py <result> [--rtt <before> --rtt <after>]` prints the figures
  as JSON (below).
- `run.sh <udid> <label> rtt|video [sender options]` runs one run: it picks
  the Mac's `en0` address (`HOST` overrides), a fresh token, starts the
  sender, launches the app with them through `devicectl`, and waits for
  `results/<label>.json`. It needs `PYTHON`. `build-app.sh <udid>` builds,
  signs with `phone-app/Local.xcconfig` and installs the app.
- `check_queue.py` and `check_loopback.py`
  (`python -m pytest -p no:cacheprovider check_queue.py check_loopback.py`,
  with `LINK_STREAMS` naming the streams) check the queue and the budget, and run the sender
  on loopback against a Python receiver standing in for the phone, and
  against the app's own `Link.swift` built for the Mac with `swiftc` from
  `LinkCheck/main.swift`, so its wire, decode and marker code has run before
  the iPhone runs it. Results go under `--basetemp` when given.
- `loopback_ab.py <scratch folder>` runs the three write arms against the
  slow loopback receiver and writes `results/loopback-<date>-<arm>.json` and
  `.summary.json`.
- `shaped-run.sh <user> <work dir>`, run with `sudo`, runs the in-flight cap
  runbook below on one Mac with no phone: the sender on `127.0.0.1` port
  47123 and `LinkCheck` (the app's `Link.swift` and decode, built for the
  Mac) in the phone's place, both as `<user>`. It sets `lo0`'s MTU to 1500
  (Wi-Fi's packet size, not loopback's 16 KB) and sends only the sender's data
  through dummynet pipe 47123 (pf anchor `com.apple/linklatency`), the
  mechanism Network Link Conditioner shapes with, configured per profile with
  the bandwidth and delay of the runbook's profiles and a 512 KB queue
  (`QUEUE` changes it). The rtt runs go through the pipe unlimited. A 10 s run
  at 500 kbit/s comes first and stops the script unless the rate the receiver
  echoed back is at most 600 kbit/s. `<work dir>` holds `python`,
  `link-check` and `Streams/`; results go to `results/mac-<date>-<profile>-<arm>.json`
  (`PROFILES`, `SECONDS_PER_RUN` and `DAY` change the run). On exit it puts the
  MTU back and removes the pipe and the anchor.
- A run that fails, or outlives `--deadline` (by default the video's length
  and 180 s, as when the phone stops reading), still writes what it recorded,
  with an `error`, and the sender exits 1.

Python: the mise 3.11 interpreter, with `PYTHONDONTWRITEBYTECODE=1`.

## How it could mislead, listed before the code

1. **The write path never waits.** `drain()` waits only while asyncio's
   transport holds over 64 KiB; if `send()` takes every byte, `TCP_NOTSENT_LOWAT`
   changes nothing and the A/B reads flat for the wrong reason. Measured on
   loopback before writing the sender: macOS's `send()` takes bytes up to
   `SO_SNDBUF` whatever the mark, and only `select()` and kqueue honour it;
   through `writer.write` and `drain()`, `SO_NWRITE` reached `SO_SNDBUF`
   with the mark at 16,384 bytes as without it.
   `test_the_gateways_write_path_lets_unsent_bytes_pass_the_low_water_mark`
   keeps that fact checked, and the gated arm is the write path the mark can
   act on. Each unit records how many bytes the transport held after its
   write and how long `drain()` waited. On loopback (`loopback_ab.py`,
   `results/loopback-2026-12-10-*.summary.json`) the unsent bytes peaked at
   171,564 with the mark unset and at 171,564 with it at 16,384 under
   `--write drain`, the transport holding up to 67,316 more, and at 26,631
   under `--write gated`, the transport holding none.
2. **A unit stamped when written, not when queued**, never ages and never
   drops. `check_queue.py` stamps at the offer; the loopback check asserts the
   writer took no unit over 500 ms (plus 20 ms) after its queue stamp.
3. **A drop that resumes at a P-frame**, or a notice behind other units:
   `check_queue.py`, and on loopback a keyframe follows every notice, and every
   other unit is the one after the last.
4. **Bytes waiting in a place no figure counts.** Three places sit outside the
   age bound: the transport's buffer (up to 64 KiB and one unit), the
   socket's unsent bytes, and its unacknowledged ones. `SO_NWRITE` is unsent
   and unacknowledged together; unsent is the bytes handed to the socket
   less `tcpi_txbytes - tcpi_txretransmitbytes`. The loopback check asserts it
   reads 0 once drained. That `tcpi_txbytes` counts retransmissions comes
   from the header's names, not a measurement: loopback retransmits nothing.
5. **The pacing falls behind real time**, so a slow sender looks like a slow
   link. Each unit keeps its due time; the summary gives the latest.
6. **Two clocks.** Record-to-decode is the phone's decode stamp mapped to the
   Mac's clock minus the queue stamp. The mapping comes from the ping with the
   shortest round trip in the unthrottled `rtt` runs before and after,
   interpolated between them: its error stays within half that round trip, the
   summary's `clock.bound_ms`, and `offset_change_ms` shows any drift between
   the two. The echo's arrival at the Mac bounds it from above.
7. **The echo delayed on its way back.** The throttle is downlink only, so
   echoes travel the free direction, but their ACKs come back behind the
   video: with Nagle on, each echo would wait for one. The app turns Nagle
   off, and the phone's own stamps do not depend on the echo's trip.
8. **The phone, not the link, falls behind.** Each echo carries the receive and
   decode stamps; the summary gives the decode time apart.
9. **Loopback is not a link.** The loopback receiver reads slowly through a
   32 KiB receive window: it checks the sender's logic, not how a throttled
   Wi-Fi link queues. The gated arm's 2 ms poll adds up to 2 ms.
10. **Not the gateway.** The video goes in the spike's own framing over plain
    TCP, not the gateway's WebSocket, one phone, no keys, no helper, no
    keyframe requests. The 2 MiB memory guard is not modelled: at these rates
    500 ms of video is under 200 KB.
11. **A unit larger than the budget is never admitted**, and the run stops at
    its first keyframe (59,442 to 90,458 bytes in the scrolling stream, 159,194
    idle, against a 32 KB budget). `Outstanding`
    admits a unit whenever the outstanding bytes are under the budget, so one
    unit of any size goes out, and nothing more until echoes bring them back
    under. `check_queue.py` checks it.
12. **The budget waits outside the queue.** A unit held back by the budget must
    still age and drop. The head stays in `PhoneQueue`, with `expire()`
    running at each poll, exactly as the gated writer keeps it there for
    writability; the loopback check asserts the slow receiver still loses units
    by age and resumes at a keyframe.
13. **An echo counted wrong.** An echo for a seq never sent, or a second echo
    for one, would quietly shrink the count and let more through. `Outstanding`
    raises with the seq instead; `check_queue.py` checks both. The budget wait
    re-raises the reader's error, so the run fails on the seq, not at its
    deadline.
14. **A small `SO_SNDBUF` that macOS ignores or grows back** reads as a cap
    that worked. The results record the size set (`sndbuf_set`), the size read
    back right after setting it (`sndbuf_read`), and the summary the least and
    largest `SO_SNDBUF` over the samples.
15. **A cap that only drops more** looks better on p99. The summary keeps the
    relayed units, the relayed kbit/s, the drops, the worst wait and the longest
    gap between decodes beside the p99.
16. **Bytes moved into asyncio's transport** escape every other figure: with a
    small `SO_SNDBUF`, `send()` takes part of a keyframe and the transport
    holds the rest. Each sample adds `past_queue` (the transport's buffer and
    `SO_NWRITE`, every byte past the queue that TCP has not acknowledged) and
    `unacked_app` (the bytes of units whose echo has not come back); the
    summary gives the peak of each.
17. **The echo comes after decode**, so the budget counts the phone's decode
    time as well as the link: a median of about 1.7 ms on the owner's iPhone
    (`phone_decode_ms`), small beside a 32 KB budget's 260 ms at 1000 kbit/s.

## The figures (`summarize.py`)

`record_to_decode_ms` (median, p90, p99, max); `clock` (its bound);
`round_trip_ms`; `record_to_echo_at_mac_ms` (the upper bound);
`phone_decode_ms`; `sndbuf_set`, `sndbuf_read` and `budget`; `bytes` (peaks
of `SO_SNDBUF`, `SO_NWRITE`, unsent, in flight, the transport's buffer, the
queue's bytes and oldest age, the bytes past the queue and the unechoed bytes,
and the least `SO_SNDBUF`);
`send_buffer_drained_after_end_ms` (how long the socket took to empty after
the last unit); `units` (queued, relayed, dropped, skipped while waiting for
a keyframe, `relayed_kbit_s`, the bytes taken for the socket over the run's
seconds, and `delivered_kbit_s`, the bytes echoed over the time from the
first unit taken to the last echo, which on a throttled link leaves out what
was still in flight when the run ended); `markers` (each echoed unit's marker: read and right, wrong,
corrupt, unread, decode error, not decoded); and `drops`: for each notice,
how soon the phone read it, and the wait decision 3 sums, from the first
dropped unit's queue stamp to the decode of the keyframe that resumed it,
with its parts; `worst_wait_ms` is the longest.

## Runbook (the parent's runs, with the owner)

Before: the iPhone unlocked, on the Mac's Wi-Fi, `xcrun devicectl list devices`
shows it available. `./make-streams.sh` (keep its output), then
`./build-app.sh <udid>` with `phone-app/Local.xcconfig` copied in, and deleted
after. The first launch asks for Local Network access: the owner taps Allow,
and the parent repeats the run that asked if it timed out. Set
`PYTHON=$(mise which python)`.

Network Link Conditioner on the iPhone: Settings > Developer > Network Link
Conditioner. Add four custom profiles, downlink only; leave the uplink
bandwidth unlimited (its field empty or at its largest), with no uplink delay
or loss, and no downlink loss:

| Profile | Downlink bandwidth | Downlink delay |
| --- | --- | --- |
| dl1000-d0 | 1000 Kbps | 0 ms |
| dl1000-d50 | 1000 Kbps | 50 ms |
| dl500-d0 | 500 Kbps | 0 ms |
| dl500-d50 | 500 Kbps | 50 ms |

The scrolling stream at 1500 kbit/s runs at about 1.6 Mbit/s and the flood at
2.4 (`make-streams.sh`'s log), above both bandwidths.

The unthrottled baseline is the same steps with no profile turned on (`p` is
`none`, steps 2 and 6 skipped). For each profile `p`, in order (`d` the date):

1. Throttle off: `./run.sh <udid> d-p-rtt-before rtt`
2. The owner turns the profile on in Settings. `run.sh` relaunches the app;
   the phone stays unlocked with the app in front for the whole run.
3. `./run.sh <udid> d-p-drain-off video --lowat 0`
4. `./run.sh <udid> d-p-drain-on video --lowat 16384`
5. `./run.sh <udid> d-p-gated-on video --write gated --lowat 16384`
6. The owner turns the throttle off.
7. `./run.sh <udid> d-p-rtt-after rtt`
8. For each video run:
   `$PYTHON summarize.py results/d-p-<arm>.json --rtt results/d-p-rtt-before.json --rtt results/d-p-rtt-after.json > results/d-p-<arm>.summary.json`

Each video run lasts 60 s (`--seconds`) and the scrolling stream
(`--stream pane-phone-idle` sends the idle pane, whose keyframes reach
159,194 bytes). What to read: `record_to_decode_ms` against the queue's 500 ms;
`bytes.unsent_peak` and `bytes.so_sndbuf_peak` against `bytes.queue_bytes_peak`,
which says where the backlog sat; `drops` and `worst_wait_ms` against
decision 3's 3.2 s; `phone_heard_after_notice_taken_ms` for how soon a
`catching_up` arrives; `send_buffer_drained_after_end_ms` for what the
socket still held; and the same figures across the three arms.

## Runbook for the in-flight cap (Open questions 10)

The same setup, profiles and summaries as above, with five video arms, all on
the gated writer with the mark at 16,384 bytes. For each profile `p` in
`none`, `dl1000-d0`, `dl1000-d50`, `dl500-d0` and `dl500-d50`, in order
(`none` skips steps 2 and 8):

1. Throttle off: `./run.sh <udid> d-p-rtt-before rtt`
2. The owner turns the profile on in Settings.
3. `./run.sh <udid> d-p-gated-a video --write gated --lowat 16384`
4. `./run.sh <udid> d-p-sndbuf video --write gated --lowat 16384 --sndbuf 32768`
5. `./run.sh <udid> d-p-budget video --write gated --lowat 16384 --budget 32768`
6. `./run.sh <udid> d-p-budget128 video --write gated --lowat 16384 --budget 131072`
7. `./run.sh <udid> d-p-gated-b video --write gated --lowat 16384`
8. The owner turns the throttle off.
9. `./run.sh <udid> d-p-rtt-after rtt`
10. For each video run:
   `$PYTHON summarize.py results/d-p-<arm>.json --rtt results/d-p-rtt-before.json --rtt results/d-p-rtt-after.json > results/d-p-<arm>.summary.json`

The gated writer runs first and last, so a link that changed over the five
runs shows as a difference between `gated-a` and `gated-b`. `run.sh` refuses a
label whose results exist, so on a day that already has `d-p-rtt-before` and
`d-p-rtt-after` for a profile, the rtt runs take `-cap` after the label
(`d-p-rtt-before-cap`), and step 10 names those.

The second budget, 131,072 bytes, is over the stream's largest keyframe
(90,458 bytes). On loopback against the slow receiver (60,000 bytes a second,
8 s, `loopback_ab.py`, `results/loopback-2026-12-10-cap-*.summary.json`, run on
a second Mac), the 32 KB budget relayed 4 units, the keyframes alone, with a
p99 of 1.6 s and a worst wait of 3.6 s; 131,072 bytes relayed 25 with 2.9 and
4.3 s; the gated writer relayed 116 with 9.1 and 10.5 s. The 32 KB `SO_SNDBUF`
read back as 32,768 in every sample and relayed what the gated writer did, since
the receiver's 32 KiB window already held the bytes in flight to 20,777.

The arithmetic. A 32 KB cap (32,768 bytes, 262,144 bits) is 0.26 s of a 1000
kbit/s link and 0.52 s of a 500 kbit/s one, over decision 7's 500 ms. On a
link that is not throttled, a sender held by a window carries at most the cap
times 8 over the round trip: with the round trips of the 2026-12-10 `none` rtt
runs, 41 Mbit/s at their least (6.4 ms), 31 at the before run's median
(8.5 ms), 4.4 at the after run's median (60 ms), and 1.4 at 182 ms, their
largest, under the scrolling stream's 1.6 Mbit/s. Pings during that profile's
video runs reached 207 ms. For the budget the round trip also holds the phone's
decode (item 17). A keyframe over the budget goes out alone, and the next unit
waits for its echo.

What to read: `record_to_decode_ms` p99 and `worst_wait_ms` against the two
gated runs', with `units.relayed`, `units.relayed_kbit_s`, `units.dropped`
and `longest_gap_between_decodes_ms` beside them (item 15); for the
`sndbuf` run, `sndbuf_read`, `bytes.so_sndbuf_least` and
`bytes.so_sndbuf_peak` against the 32,768 set (item 14); `bytes.past_queue_peak`
and `bytes.unacked_app_peak` for where the bytes in flight waited (item 16);
and on `none`, `units.delivered_kbit_s` against the gated runs' for the rate a
cap leaves a link that is not throttled.

On one Mac, 2026-12-10 (`shaped-run.sh` on the second Mac, an M4 on macOS
27.2.1, at 60 s a run, the 512 KB queue; `results/mac-2026-12-10-*`), with
no phone: every run exited 0 and the script put `lo0`'s MTU back to 16384.
Each figure is one run; `gated-a` and `gated-b` show how far two runs of
one writer differ. Delivered is `units.delivered_kbit_s`.

| link | arm | relayed | delivered kbit/s | p99 ms | worst wait ms | longest gap ms | in flight peak |
|---|---|---|---|---|---|---|---|
| 1000 | gated-a / gated-b | 992 / 1021 | 947 / 950 | 10,742 / 11,532 | 9,597 / 8,357 | 4,844 / 7,718 | 950,968 |
| 1000 | sndbuf | 326 | 586 | 965 | 2,525 | 1,702 | 32,768 |
| 1000 | budget | 105 | 380 | 779 | 2,723 | 2,168 | 90,474 |
| 1000 | budget128 | 826 | 864 | 1,802 | 2,724 | 1,532 | 211,792 |
| 1000, 50 ms | gated-a / gated-b | 1027 / 995 | 956 / 957 | 8,577 / 8,690 | 8,928 / 8,940 | 4,358 / 4,326 | 950,968 |
| 1000, 50 ms | sndbuf | 329 | 578 | 1,011 | 2,674 | 1,901 | 32,768 |
| 1000, 50 ms | budget | 30 | 317 | 807 | 2,774 | 2,257 | 90,474 |
| 1000, 50 ms | budget128 | 826 | 864 | 1,852 | 2,776 | 1,532 | 213,250 |
| 500 | gated-a / gated-b | 362 / 406 | 419 / 479 | 23,431 / 23,625 | 25,460 / 25,321 | 16,616 / 8,792 | 991,928 / 1,008,312 |
| 500 | sndbuf | 112 | 390 | 1,901 | 3,460 | 2,401 | 32,768 |
| 500 | budget | 30 | 313 | 1,508 | 3,475 | 2,514 | 90,474 |
| 500 | budget128 | 201 | 479 | 2,810 | 4,223 | 1,534 | 160,344 |
| 500, 50 ms | gated-a / gated-b | 361 / 414 | 478 / 472 | 21,245 / 25,014 | 20,965 / 24,933 | 12,949 / 16,218 | 983,736 / 975,544 |
| 500, 50 ms | sndbuf | 80 | 364 | 1,934 | 3,542 | 2,533 | 32,768 |
| 500, 50 ms | budget | 30 | 313 | 1,555 | 3,522 | 2,514 | 90,474 |
| 500, 50 ms | budget128 | 198 | 478 | 2,852 | 4,148 | 1,525 | 151,033 |

On `none` every arm relayed all 1800 units at 1,620 kbit/s with a p99 of 4
to 5 ms. Loopback's round trip there is under 1 ms, so no cap's window bound
came into play, and the rate a cap leaves a link that is not throttled stays the
arithmetic above.

What the table shows. The 32 KB budget relayed 30 units on three of the four
links, one every 2 s: keyframes alone. The 32 KB `SO_SNDBUF` read back as
32,768 in every sample and had the lowest p99 on every link, but delivered 60
to 62% of the gated writer's rate at 1000 kbit/s and relayed 326 and 329 units
there, and 112 and 80 at 500, 54% and 80 to 86% of their bytes keyframes. Its
units also waited in asyncio's transport: the sender wrote 47 to 232 units
while earlier ones were still there, holding up to 79,012 bytes (the gated
writer alone held up to 64,748 there), so the bytes past the queue reached
104,389 to 111,780, outside the age bound. The 131,072-byte budget held what it left in flight under the
pipe's queue on all four links (no bytes retransmitted, as with the
`SO_SNDBUF`), delivered 90 to 91% of the gated writer's rate at 1000 kbit/s and
the same rate at 500, and no gap between decodes passed 1,534 ms. The worst
waits of the three caps sit near a floor: the 2 s keyframe period and a
90,458-byte keyframe's time on the link, 0.72 s at 1000 kbit/s and 1.45 s at
500, so 2.7 and 3.4 s.

How far the stand-in is from the phone. The gated writer's bytes in flight
reached 950,968 to 1,008,312 here, the send buffer's own peak, against
323,712 to 515,344 on the iPhone under the conditioner (1.8 to 3.1 times, link
by link), and its p99 was 8.6 to 25.0 s against 3.9 to 13.1 s, so a cap compared with this table's
gated runs looks better than it would on the phone. The caps kept their bytes
in flight under the pipe's queue, so its size did not bind them. Against the
iPhone's own gated runs (same stream, same profiles, a different machine and
link), the 131,072-byte budget's p99 was 1.8 s against 3.9 s at 1000 kbit/s,
1.9 against 6.1 with 50 ms, 2.8 against 12.2 at 500 and 2.9 against 13.1
with 50 ms. The stand-in lacks Wi-Fi's jitter and loss, the phone's radio
queue, and the iPhone's decode time in the echo. No `SO_SNDBUF` near 131,072
bytes ran, so the budget and the socket buffer differ in size as well as in
kind.
