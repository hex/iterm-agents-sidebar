# Terminal engine bench: results

The decision rests on one run on an iPhone (iPhone18,4, iOS 27.3), built in Release with coverage off
(`Results/iphone-run.json`), and its memory runs, one engine per launch (`Results/iphone-memory-*.json`). Simulator run 3 (`Results/simulator-run-3*`) adds what a Simulator can
show: each engine's memory alone in its process, the Ghostty view's drawing fix, and parse speed by
place. Every number below comes from a file in `Results/`, a recording in `Recordings/`, or
`Tools/summarize.py` run on them, except the independent check's rerun, which "Ghostty's missed frames"
labels as such. Each Simulator number says so where it appears.

## Recommendation

**Use SwiftTerm, with its Metal renderer, and keep Core Graphics one call away.**

1. **Correctness and keys are a tie, on fewer checks than the raw counts suggest.**
   - Screens: both engines match tmux's text on all 16 independent engine-screen pairs, on the iPhone and
     on the Simulator. The suite records 24 pairs, but SwiftTerm's two renderers share one terminal model,
     so its Metal pairs repeat its Core Graphics ones. The check reads each parser's text, not pixels.
   - Keys: 26 of the 54 recorded key pairs are checks, and all 26 send xterm's bytes. SwiftTerm has no
     encoder for Esc, Ctrl-C, Tab, Shift-Tab or Enter: the app picks those bytes, as SwiftTerm's own
     accessory view does. Those pairs, and the Metal repeats, check nothing.
2. **On the iPhone, the engines differ in CPU and in tmux's heaviest burst; none misses a frame while an agent streams.**
   - While Claude Code streams at its recorded pace, no engine misses a frame. In-process CPU is 3.57%
     of one core for SwiftTerm with Metal, 9.88% for Ghostty and 11.8% for SwiftTerm with Core Graphics.
   - Parse only, on tmux's stream of `seq 1 200000`, Ghostty parses 1.9 times faster than SwiftTerm when
     both parse first in their round (78.2 against 40.8 MB/s), and 3.1 times faster when both parse
     second (182 against 58.1 MB/s). On screen, SwiftTerm parses the 4.82 MB in 97.3 to 114 ms and
     Ghostty in 66.6 ms.
   - On the raw `seq` output, the engines tie parse only (1.0 at both places). On screen, all three
     parse the 1.49 MB within one 60 Hz frame (6.20 to 10.7 ms), so that row says nothing about throughput.
   - Ghostty missed 2 frames on tmux's stream on the iPhone. The bench's Ghostty view caused them: it
     made main wait for the parser's whole backlog. The code shows it, and on the Simulator the fixed view
     missed none; the iPhone has not run the fixed view yet (see "Ghostty's missed frames").
   - Every Ghostty figure on screen from the iPhone, its 66.6 ms and 9.88% included, comes from the view
     before that fix (`05b3382`).
3. **We measured Ghostty's costs, and they outweigh its parsing speed.**
   - libghostty-vt has no view. Our renderer still draws block glyphs with gaps, draws faint text at full
     brightness, and uses Ghostty's default palette (`Results/ghostty-claude-prompt.png`).
   - The renderer also has no selection, soft keyboard, input method editor (IME) or accessibility.
     SwiftTerm's view provides each of these.
   - The build needs the Zig 0.17 toolchain and a clone of a tagged Ghostty release.
   - The C API is a 1.0 release.
4. **Metal over Core Graphics: it saves about two thirds of the CPU for about 42 MB more per terminal on
   the iPhone. The owner kept Metal at that cost (2026-12-05).**
   - While Claude Code streamed on the iPhone, Metal used 3.57% of one core against 11.8%. The meter
     counts this process only: GPU and render-server work are not in it, and energy was not measured.
   - On the iPhone the process read 59.2 MB idle with Metal against 32.5 MB with Core Graphics. The
     suite mounts a new view for every workload in one process, so this is not one terminal's cost.
   - The memory runs give each engine its own process. On the iPhone, one terminal streaming Claude Code
     reads 75.0 MB with Metal, 33.5 MB with Core Graphics and 31.6 MB with Ghostty; Metal's 76.1 MB is
     there as soon as the view has drawn its first screen. On the Simulator the order is the opposite
     (Metal 23.5 MB), so the Simulator cannot size the iPhone's cost.
   - Change the default to Core Graphics if an energy reading shows the GPU work cancelling the CPU saving.

**Change to Ghostty if** SwiftTerm's 97 to 114 ms for tmux's 4.82 MB turns out to stall a real phone:
for example, a large redraw through tmux after a reconnect.

## Method

### The app

The bench is one Release app with three engine settings:
- `swiftterm`: SwiftTerm 1.99.5 `TerminalView`, drawn with Core Graphics.
- `swiftterm-metal`: the same view with `setUseMetal`.
- `ghostty`: libghostty-vt `vt-1.0.2` with the bench's own renderer.

The suite (`-suite`, `App/BenchSuite.swift`) runs 5 rounds. Each round runs every engine, starting
with a different engine each time. Every workload replays a recording of what a phone's tmux client
receives. All recordings are 60 columns by 32 rows, from tmux 3.8, `xterm-256color`.

| Workload | What it measures |
|---|---|
| First frame | Feed the stream up to Claude Code's or Codex's prompt in one write, then time until the next display-link frame is due after the parse |
| `seq 1 200000` through tmux | Feed tmux's stream of the run (4,818,665 bytes, to the recording's `heavy` mark) in 16 KiB pieces from a background thread. Time until the engine parsed the last byte and until the next frame is due, count missed display-link frames, take process CPU and the footprint at the end |
| `seq 1 200000` raw | The same, with the command's own output without tmux (1,488,917 bytes) |
| Claude Code streaming, paced | Replay Claude Code's streaming reply, 6,773 bytes in 19 reads over 1.66 s, at its recorded times, in a loop, for 6 s. Take CPU, missed frames and the footprint at the end |
| Idle | 6 s at Claude Code's prompt with nothing arriving. Take CPU and footprint |
| Parse only | Each engine's core with no view, on one thread, using the two `seq` streams. The engine that parses first alternates by round, and each sample's name carries its place in the round (1 to 4), because a round's first parse runs slower whatever the engine. Only samples from one place compare |
| Correctness | Replay each recording to each of 8 marks. Compare the engine's screen text with tmux's own capture at that mark |
| Keys | The bytes each engine's key path sends for Esc, Ctrl-C, Tab, Shift-Tab, Enter and the four arrows, before and after tmux's attach preamble, compared with xterm's. Each pair records whether the engine or the app chose the bytes |

The memory runs (`-memory <engine>`, `App/MemoryRun.swift`) launch the app once per engine. Each
mounts one view once, draws Claude Code's stream up to its cleared mark, replays the paced streaming
loop for 60 s with a footprint sample about every second, then sits idle for 6 s.

Settings were the same for every engine: one grid size, one font, the same recordings, the same
16 KiB pieces, one display link, and one process.

What the measures are:
- **Times.** "First frame" and "until the next frame is due" are the display link's `targetTimestamp`
  for the first tick after the parse: when that frame is due on screen, not pixels anyone observed. They
  come in steps of the link's frame. The app sets no `CADisableMinimumFrameDurationOnPhone`, so the
  iPhone's link runs at 60 Hz, and 33 ms means two frames.
- **CPU.** `getrusage(RUSAGE_SELF)`: this process's user and system time, on the iPhone and on the
  Simulator alike. GPU and render-server work are not in it.
- **Footprint.** `task_vm_info`'s `phys_footprint` for the whole process. In the suite it holds every
  view the process mounted so far. The memory runs hold one engine each.

### Runs

| | iPhone run | Simulator run 3 |
|---|---|---|
| Device | iPhone18,4, iOS 27.3 (`Results/iphone-run.json`) | iPhone 18 Pro Simulator, iOS 27.2, on eris, a Mac mini (Mac16,10, from `system_profiler` in a later eris job, `Results/ui-tests-stall.log`) |
| Build | Release, `generic/platform=iOS`, `-jobs 7`, `ENABLE_CODE_COVERAGE=NO`, `CLANG_COVERAGE_MAPPING=NO`, from `13882c7` plus the devicectl fix of `e6566d6`. An unsigned build with these settings at `8ef9297` has 0 `__profc_` symbols (`Results/device-build-and-ui-tests.log`) | Release, the same coverage settings, `ONLY_ACTIVE_ARCH=YES`, from `8ef9297`; 0 `__profc_` and 0 `___llvm_profile` symbols in the binary |
| Started by | `./run-bench.sh device` | `./run-bench.sh sim` (suite), then `./run-bench.sh --clean sim` (memory runs); both exited 0 |
| Rounds | 5 | 5 |
| Log | none committed | `Results/simulator-run-3.log` |

A cell in the suite's tables gives the median of its samples, with the lowest and highest in brackets.
A measure has one sample per round, 5 in all, except parse speed by place: there SwiftTerm's cells at
parses 1 and 3 and Ghostty's at parses 2 and 4 hold 3 samples (rounds 1, 3 and 5), and the other cells
hold 2 (rounds 2 and 4). The memory table gives one reading per launch, except its streaming row, the
median of 61 one-second samples.

eris's 1-minute load average read 51.6 when run 3's suite started and 3.83 when it ended, with a
5-minute average of 25.6. With load over 10, run 3's times and CPU figures are not evidence; its
counts (checks, key bytes, missed frames) and footprints are. Its memory runs started at a 1-minute load of 3.83 and
ended at 2.74.

Simulator runs 1 and 2 (`Results/simulator-run-1.json`, `-2.json`) came from a build made before
`run-bench.sh` turned coverage off (`63c304e`), from an uncommitted tree, and a person started them by hand.
Run 3 replaces them here.

## Results on the iPhone

`Tools/summarize.py Results/iphone-run.json` prints this table. That report predates the suite's
current metric names, so the tool renames its rows by what they measured:
- Its footprint came from a sample every 15 display-link frames. A `seq` replay lasts fewer frames,
  so its value is the footprint at about the workload's start; the streaming value is the highest of
  its samples.
- It gave on-screen parsing in MB/s. The tool turns that into ms with the stream sizes from
  `Recordings/`.

| Measure | Unit | SwiftTerm (Core Graphics) | SwiftTerm (Metal) | Ghostty |
|---|---|---|---|---|
| first frame, Claude Code prompt | ms | 33.2 (30.6–47.0) | 33.3 (31.5–50.1) | 34.2 (34.2–50.9) |
| first frame, Codex prompt | ms | 33.0 (30.0–48.7) | 32.7 (31.0–49.0) | 34.2 (34.2–50.9) |
| seq 1 200000 through tmux: until parsed | ms | 114 (93.3–119) | 97.3 (89.5–112) | 66.6 (58.5–68.4) |
| seq 1 200000 through tmux: until the next frame is due | ms | 145 (116–148) | 116 (116–132) | 101 (75.2–101) |
| seq 1 200000 through tmux: missed frames | frames | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) | 2.00 (1.00–2.00) |
| seq 1 200000 through tmux: CPU | % of one core | 99.1 (97.4–105) | 91.4 (86.7–99.7) | 85.1 (78.5–93.1) |
| seq 1 200000 through tmux: footprint about the workload's start, sampled every 15 frames | MB | 54.5 (47.8–152) | 143 (143–148) | 45.6 (39.6–46.1) |
| seq 1 200000 raw: until parsed | ms | 6.39 (6.08–6.72) | 6.20 (5.88–6.33) | 10.7 (9.08–11.1) |
| seq 1 200000 raw: until the next frame is due | ms | 32.7 (32.7–32.8) | 32.7 (32.6–32.8) | 34.3 (34.2–34.3) |
| seq 1 200000 raw: missed frames | frames | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) |
| seq 1 200000 raw: CPU | % of one core | 23.8 (23.0–25.3) | 21.8 (20.5–22.3) | 34.3 (29.6–36.5) |
| seq 1 200000 raw: footprint about the workload's start, sampled every 15 frames | MB | 64.7 (63.2–167) | 175 (175–180) | 45.2 (35.4–46.1) |
| Claude Code streaming, paced: CPU | % of one core | 11.8 (11.7–11.9) | 3.57 (3.54–3.76) | 9.88 (9.82–10.00) |
| Claude Code streaming, paced: missed frames | frames | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) |
| Claude Code streaming, paced: highest footprint, sampled every 15 frames | MB | 48.1 (44.3–152) | 209 (209–214) | 53.3 (47.3–53.8) |
| idle at the Claude Code prompt: CPU | % of one core | 0.37 (0.35–0.38) | 0.37 (0.35–0.41) | 0.36 (0.34–0.37) |
| idle at the Claude Code prompt: footprint | MB | 32.5 (32.3–43.5) | 59.2 (58.8–74.3) | 32.0 (32.0–32.0) |
| seq 1 200000 through tmux: parse only | MB/s | 41.2 (39.2–58.3) | – | 177 (78.1–184) |
| seq 1 200000 raw: parse only | MB/s | 342 (337–347) | – | 337 (326–341) |

Ghostty's column, parse only aside, comes from its view before `05b3382`, which made main wait for the
parser's backlog.

Parse only, by place in the round (rounds 1, 3 and 5 parsed SwiftTerm first, rounds 2 and 4 Ghostty):

| Stream and place | SwiftTerm | Ghostty | Ratio of medians |
|---|---|---|---|
| through tmux, parse 1 | 40.8 (39.2–41.2) MB/s | 78.2 (78.1–78.3) MB/s | 1.9 |
| through tmux, parse 2 | 58.1 (58.0–58.3) MB/s | 182 (177–184) MB/s | 3.1 |
| raw, parse 3 | 338 (337–343) MB/s | 330 (326–333) MB/s | 1.0 |
| raw, parse 4 | 344 (342–347) MB/s | 341 (337–341) MB/s | 1.0 |

## Results on the Simulator, run 3

Simulator only, and its times and CPU under the load described in "Runs".

| Measure | Unit | SwiftTerm (Core Graphics) | SwiftTerm (Metal) | Ghostty |
|---|---|---|---|---|
| first frame, Claude Code prompt | ms | 27.0 (12.5–30.1) | 14.8 (14.5–32.0) | 16.1 (16.0–16.2) |
| first frame, Codex prompt | ms | 14.8 (13.6–31.4) | 14.6 (13.9–29.4) | 16.1 (16.0–16.2) |
| seq 1 200000 through tmux: until parsed | ms | 87.3 (83.2–91.0) | 85.1 (77.9–91.0) | 51.8 (27.7–54.7) |
| seq 1 200000 through tmux: until the next frame is due | ms | 97.8 (97.4–98.1) | 96.4 (81.1–97.3) | 66.1 (32.8–66.1) |
| seq 1 200000 through tmux: missed frames | frames | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) |
| seq 1 200000 through tmux: CPU | % of one core | 110 (104–111) | 110 (106–117) | 105 (97.2–107) |
| seq 1 200000 through tmux: footprint at end | MB | 48.6 (47.4–48.9) | 30.6 (29.4–30.8) | 48.1 (41.8–48.8) |
| seq 1 200000 raw: until parsed | ms | 5.93 (5.79–6.07) | 5.50 (5.39–5.65) | 7.43 (6.10–8.79) |
| seq 1 200000 raw: until the next frame is due | ms | 15.1 (15.0–15.1) | 14.6 (14.4–14.6) | 16.2 (16.2–16.2) |
| seq 1 200000 raw: missed frames | frames | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) |
| seq 1 200000 raw: CPU | % of one core | 47.4 (46.7–48.8) | 46.8 (46.0–48.1) | 46.9 (38.8–55.5) |
| seq 1 200000 raw: footprint at end | MB | 39.3 (38.4–39.6) | 30.4 (29.0–30.6) | 32.9 (31.2–33.1) |
| Claude Code streaming, paced: CPU | % of one core | 7.87 (7.04–8.02) | 3.02 (2.95–4.02) | 6.72 (5.74–7.09) |
| Claude Code streaming, paced: missed frames | frames | 0.00 (0.00–0.00) | 0.00 (0.00–0.00) | 0.00 (0.00–2.00) |
| Claude Code streaming, paced: footprint at end | MB | 48.5 (47.2–48.9) | 30.5 (29.1–30.6) | 48.5 (46.8–48.9) |
| idle at the Claude Code prompt: CPU | % of one core | 0.42 (0.38–0.63) | 0.40 (0.31–0.48) | 0.54 (0.33–0.61) |
| idle at the Claude Code prompt: footprint | MB | 39.1 (37.8–39.5) | 30.4 (29.0–30.6) | 39.2 (38.8–39.4) |
| seq 1 200000 through tmux: parse only, parse 1 of the round | MB/s | 46.1 (45.9–47.2) | – | 94.5 (93.0–95.9) |
| seq 1 200000 through tmux: parse only, parse 2 of the round | MB/s | 62.1 (61.8–62.3) | – | 178 (175–179) |
| seq 1 200000 raw: parse only, parse 3 of the round | MB/s | 310 (306–321) | – | 308 (306–310) |
| seq 1 200000 raw: parse only, parse 4 of the round | MB/s | 306 (297–315) | – | 324 (314–327) |

Parse only, ratio of medians, Ghostty over SwiftTerm: 2.0 at parse 1 and 2.9 at parse 2 through tmux;
1.0 at parse 3 and 1.1 at parse 4 on the raw stream.

### Memory, one engine per launch

`Tools/summarize.py` prints this table from `Results/iphone-memory-*.json`. iPhone18,4, iOS 27.3, Release.

| One engine per launch | Unit | SwiftTerm (Core Graphics) | SwiftTerm (Metal) | Ghostty |
|---|---|---|---|---|
| before mounting the view | MB | 11.0 | 11.1 | 11.0 |
| mounted, Claude Code's screen drawn | MB | 24.3 | 76.1 | 22.3 |
| streaming, 1 s samples | MB | 33.5 (33.5–34.4) | 75.0 (75.0–75.7) | 31.6 (31.6–32.5) |
| streaming, samples taken |  | 61 | 61 | 61 |
| after streaming | MB | 33.5 | 75.0 | 31.6 |
| idle 6 s after streaming | MB | 23.3 | 68.7 | 21.3 |
| streaming CPU, in-process | % of one core | 11.1 | 3.58 | 9.22 |
| streaming missed frames | frames | 0 | 0 | 0 |
| streaming time | s | 61.4 | 61.4 | 61.4 |

`Tools/summarize.py` prints the next table from `Results/simulator-run-3-memory-*.json`. Simulator only:
Metal draws through the Mac's GPU there, and its order is the opposite of the iPhone suite's.

| One engine per launch | Unit | SwiftTerm (Core Graphics) | SwiftTerm (Metal) | Ghostty |
|---|---|---|---|---|
| before mounting the view | MB | 17.3 | 17.3 | 18.2 |
| mounted, Claude Code's screen drawn | MB | 28.7 | 20.6 | 28.4 |
| streaming, 1 s samples | MB | 38.0 (31.1–40.5) | 23.5 (20.8–23.6) | 36.9 (27.5–37.7) |
| streaming, samples taken |  | 61 | 61 | 61 |
| after streaming | MB | 40.5 | 23.5 | 36.9 |
| idle 6 s after streaming | MB | 31.1 | 23.4 | 27.4 |
| streaming CPU, in-process | % of one core | 7.81 | 2.57 | 6.21 |
| streaming missed frames | frames | 0 | 0 | 2 |
| streaming time | s | 61.4 | 61.4 | 61.4 |

### Ghostty's missed frames

The bench's Ghostty view asked for its render-state copy with `parser.sync` on main at every
display-link tick after a write. The feeder queues tmux's whole stream on the parser queue at once, so
that call waited behind the whole backlog, and main missed frames. SwiftTerm parses on the feeding thread
and never made main wait.

`05b3382` moves the copy to the parser queue: a tick asks for one, the parser makes it right after the
current write, and main redraws once the copy ends. Main waits only while one copy runs, and Ghostty
no longer waits for the end of a burst to draw.

| tmux's stream, missed frames | SwiftTerm (Core Graphics) | SwiftTerm (Metal) | Ghostty |
|---|---|---|---|
| iPhone, view before the fix | 0 (0–0) | 0 (0–0) | 2 (1–2) |
| Simulator run 1, view before the fix, coverage build | 0 (0–0) | 0 (0–0) | 1 (0–2) |
| Simulator run 2, view before the fix, coverage build | 0 (0–1) | 0 (0–0) | 2 (0–2) |
| Simulator run 3, view after the fix | 0 (0–0) | 0 (0–0) | 0 (0–0) |

In run 3, SwiftTerm's zeros on tmux's stream are the control for load. In run 3's paced streaming,
Ghostty missed 2 frames in one of five rounds (round 1) and 2 in its 60 s memory run; both SwiftTerm
views missed none in either. The iPhone run shows whether that remains on a device.

A separate observation, not in `Results/`: the independent check reran the suite and the memory runs at
`b6a9654` on eris, in a job whose 1-minute load average peaked at 84. In that rerun's paced streaming,
every engine missed frames. The check reports 1 and 1 for SwiftTerm with Core Graphics, 2 for Metal and
5 for Ghostty, whose 5 fell in round 1. In its memory runs, Metal missed 6 and Ghostty 3.

### Correctness

The comparison reads each engine's parser text: 31 rows for each pair. It does not compare pixels,
colours, attributes or the recorded cursor.

| Recording and mark | SwiftTerm | Ghostty |
|---|---|---|
| Claude Code: prompt, menu, multiline edit, cleared, streaming | 5 of 5 | 5 of 5 |
| Codex: prompt | 1 of 1 | 1 of 1 |
| Shell: prompt, after `seq 1 200000` | 2 of 2 | 2 of 2 |

The iPhone run and Simulator run 3 give the same 16 of 16. SwiftTerm with Metal matched on every pair
too, but it parses with the same terminal model as Core Graphics, so the count leaves it out.

How sensitive the check is (`Results/screen-check-mutants.txt`, mutant 2, which
`Results/screen-check-mutants.swift` prints): we fed SwiftTerm's headless core each recording up to
each mark, once without every `ESC [ C` (one-cell cursor forward) and once without every
`ESC [ <n> C`.
- Without `ESC [ C`, Claude Code's prompt, menu, multiline edit and streaming marks fail with 3 to 9
  rows each. Claude Code's cleared screen and Codex's prompt still match, so no character still on
  those screens depends on an `ESC [ C`. The first half drops the same bytes per mark as mutant 1 in
  the same file (48, 51, 102, 102, 411, 45 and 0).
- Without every cursor-forward, the cleared screen fails at one row: `0 tokens` is missing from row 8.
  That screen's stream has 34 `ESC [ C` and 19 longer cursor-forwards, and the last of those,
  `ESC [ 22 C`, comes directly before `0 tokens`.
- Codex's prompt has 15 cursor-forwards, all `ESC [ C`, and still matches without them.
- The shell's prompt has none. Its `seq` screen has two `ESC [ 2 C` and still matches without them.
- A mark checks only the sequences that drew what is still on screen at that mark.

Run 3's screenshots show what text comparison cannot (`Results/ghostty-claude-prompt.png` and
`Results/swiftterm-metal-claude-prompt.png`):
- Ghostty's renderer draws the block glyphs of Claude Code's logo with gaps.
- It uses Ghostty's built-in palette, so tmux's green status line reads as olive.
- It draws faint text at full brightness: Claude Code's grey placeholder prompt comes out white.
  SwiftTerm draws it grey.
- Cell backgrounds meet without seams since `cc5597a` snaps them to device pixels.

### Keys from the key bar

The suite records 54 pairs: 9 keys, 2 states, 3 engines. 26 of them are checks, and all 26 match:

| | Pairs | Checks | Why |
|---|---|---|---|
| Ghostty | 18 | 18 | libghostty-vt's key encoder picks every byte from the terminal's modes |
| SwiftTerm, Core Graphics | 18 | 8 | Only the arrows come from SwiftTerm (`sendKeyUp` and the others read the cursor-key mode). For Esc, Ctrl-C, Tab, Shift-Tab and Enter the app sends fixed bytes, as SwiftTerm's accessory view does |
| SwiftTerm, Metal | 18 | 0 | The same key path and terminal model as Core Graphics |

The bytes:

| Key | Fresh | After tmux's attach (application cursor keys) |
|---|---|---|
| Esc | `1b` | `1b` |
| Ctrl-C | `03` | `03` |
| Tab | `09` | `09` |
| Shift-Tab | `1b 5b 5a` | `1b 5b 5a` |
| Enter | `0d` | `0d` |
| Up, Down, Right, Left | `1b 5b 41`, `42`, `43`, `44` | `1b 4f 41`, `42`, `43`, `44` |

With SwiftTerm, the phone app owns the bytes of those five keys.

### Keys from a hardware keyboard (XCUITest)

`UITests/HardwareKeyTests.swift` presses each key on a hardware keyboard into each engine and checks the
bytes, fresh and after the attach. It has no result from a logged run.
- The first run on eris (`Results/device-build-and-ui-tests.log`) printed nothing from 20:19 to 20:33,
  and `wh stop` ended it. That log keeps no line of xcodebuild's own output, so it does not show
  whether the tests' build ended.
- `Results/ui-tests-stall.log` shows `** TEST BUILD SUCCEEDED **` from `build-for-testing`. Two
  `test-without-building` runs then began no test in 240 s: A through the project and scheme, B
  through the `.xctestrun` file the build wrote, which reads neither. Both stalled the same way, so
  reading the project and scheme at test time is not the cause. Both ran the same built products.
- In both, at 60 s xcodebuild had no child process, and the Simulator held neither the test runner
  (`com.hexul.agents-sidebar.termbench.uitests.xctrunner`) nor the app. Its screen showed the home
  screen.
  The Simulator's testmanagerd logged a session from xcodebuild, "Waiting for harness to handle response
  to session initiation", and nothing more until the stop.
- On the Mac, a `SecurityAgent` process was alive at 60 s in both runs. The job took no reading of it
  before the runs, so it may have been there before either began. Another session's UI-test job ran on
  eris at the same time, so it may have been that job's.
- The job ran in a `Background` launchd session, and `DevToolsSecurity` reported developer mode
  disabled. Our reading, not shown: xcodebuild waited for an authorization that no one could answer from
  that session. If so, the tests need a Mac where a person can answer it, or eris with developer mode
  enabled, which changes the host and was not done here.
- Unmeasured: the cause, and the hardware-keyboard path.

### App size

| Part | Size | Source |
|---|---|---|
| libghostty-vt, iOS arm64 static library | 12,627,688 B on disk | `Results/simulator-run-3.log` |
| libghostty-vt code and data in that library | 2,111,019 B `__TEXT`, 97,496 B `__DATA`, all objects summed, before dead stripping | `Results/simulator-run-3.log` |
| Release Simulator app binary, both engines | 7,348,144 B | `Results/simulator-run-3.log` |
| Release Simulator app bundle | 8,354,590 B, the sum of its files | `Results/simulator-run-3.log` |
| Release iPhone app binary, both engines, unsigned, no coverage | 7,352,712 B: `__TEXT` 3,670,016 B, `__DATA_CONST` 163,840 B, `__DATA` 294,912 B; 0 `__profc_` symbols | `Results/device-build-and-ui-tests.log` |
| Release iPhone app bundle, unsigned | 8,355,815 B, the sum of its files | `Results/device-build-and-ui-tests.log` |

The split between SwiftTerm, libghostty-vt and the app was not measured: it needs a link map.

### Build steps per engine

| | SwiftTerm | Ghostty |
|---|---|---|
| Source | SwiftPM package, pinned to 1.99.5 | `git clone --depth 1` of the `vt-1.0.2` tag, commit checked |
| Toolchain | Xcode | Xcode, plus Zig 0.17.x (the spec's "Zig 0.16" no longer builds this tag) |
| Build | Builds with the app | `build-ghostty.sh` produces `Vendor/ghostty-vt.xcframework` for macOS, iOS and the Simulator. The Simulator slice is arm64 only, so Simulator builds need `ONLY_ACTIVE_ARCH=YES` |
| Friction | Its build-tool plugin (`SwiftTermBuildInfoPlugin`) needs `-skipPackagePluginValidation` on the command line. On eris the sandboxed plugin has stopped responding while listing `.git` in its checkout | Our own renderer, palette, keyboard, input method and accessibility code to write and keep up to date |

Note: the spec still names SwiftTerm v1.15.0. The bench uses 1.99.5.

## The `/term/<id>/ws` client

`Sources/TermBenchKit` contains the client, built from the spec's message table and §2. `swift test`
covers its wire format: the kit's 12 tests pass (`Results/simulator-run-3.log`). It has never connected
to a gateway, because this stream was not allowed to start a server and has no paired identity.

## Not verified

- **Each engine's memory on the iPhone.** The memory runs have run only on the Simulator.
- **Energy,** and the GPU and render-server work the CPU meter leaves out.
- **Whether Ghostty's fixed view misses frames on the iPhone.**
- **The hardware-keyboard tests:** on eris, runs A and B stalled before xcodebuild installed the test runner (see "Keys from a hardware keyboard").
- **`run-bench.sh --clean device`:** the device uninstall has not run.
- **The soft keyboard, input methods,** and locking then returning to the app.
- **The live WebSocket client.**
- **Each engine's share of the app size.**

## Running it again

```sh
./build-ghostty.sh                                                  # once, with TERM_BENCH_WORK set (README)
./run-bench.sh device <device-id> out/iphone-memory memory          # one engine per launch
./run-bench.sh --clean device <device-id> out/iphone suite           # then uninstall, delete DerivedData
./run-bench.sh --clean sim <simulator-udid> out/sim suite
python3 -I Tools/summarize.py out/iphone/termbench-results.json out/iphone-memory/termbench-memory-*.json
```

Each run writes its reports and consoles to the output folder (README, "Run").
`Tools/summarize.py` prints every table above from the reports.