# Capture measuring helper

Throwaway, like the video decode spike beside it. It takes the measurements of section 6, items 1 to 5 and 8, of
[the phone video design](../../../docs/superpowers/specs/2026-12-04-phone-video-design.md) in one live session with
the owner, and items 13 and 14 in a later one. Nothing here is production code, and nothing here changes the daemon or
the gateway. Only `move_window.py` changes iTerm2: the frame of the one scratch window it names.

## Parts

- `CaptureMeasure.app`, a macOS app (XcodeGen `project.yml`, sources in `Sources/`), bundle id
  `com.hexul.agents-sidebar.capture-measure`, signed with the owner's team. macOS grants Screen Recording to an app
  identity, so the helper is an app and not a bare binary. It takes a mode and `--out <results.jsonl>` and writes
  one JSON object a line, only in the spike's `results/`: `build.sh` names that folder in the app's Info.plist,
  and the helper refuses any other `--out` before it writes anything, with exit 2 and no file. Every line has `kind` and `wall` (seconds since 1970). The first line, `start`, gives
  the helper's pid, its parent's and the pid macOS holds responsible for it. The last line is always
  `{"kind": "end", "status": "ok" | "refused" | "error"}`. A file without that line belongs to a helper that died.
  - `windows [--every s --seconds n]`: iTerm2's `SCWindow`s (windowID, frame, title, isOnScreen, isActive, layer,
    pid) and every display (`SCDisplay` frame and `CGDisplayBounds`), once or every s seconds.
  - `capture --window <CGWindowID> --frame x,y,w,h --marker <text> --seconds n [--fps 30] [--rect x,y,w,h]
    [--watch-onscreen]`: one iTerm2 window, with `sourceRect` when the run names `--rect`. One line per frame:
    status, dirty rects, content rect, content scale, scale factor, display time, buffer size and `t`, its seconds
    since `startCapture` returned. One line per second of the run with the counts by status, on that same clock; the
    end line's `beforeStart` and `afterEnd` count the frames outside it, so `totals` is the rows plus the two. With
    `--watch-onscreen`, the window's `isOnScreen` and frame once a second. With `--pause-at s --resume-at s`, both
    inside the run and in that order, decision 13's pause: `stopCapture` at the first, then `startCapture` on the
    same stream at the second, the window not read again; the lines `paused`, `resume_called` and `resumed`, or
    `resume_failed` with the error, give when the helper made each call and when it returned, on the frames' clock. A run that ends
    paused, or whose resume failed, does not stop the stream again.
  - `encode`: the same capture through the scale step and VideoToolbox's hardware H.264 encoder at the design's
    settings (High, real time, no reordering, 342 kbit/s, a keyframe at the start and at each 2 s tick when the pane
    changed since the last one, decision 3). It writes `<stream>.h264` and `<stream>.json` in the shape the video
    decode spike reads, and `<stream>.mp4`, the same frames at the encoder's own timestamps, so a player shows each
    picture as long as the capture held it. The helper stamps each frame and tick with its own time from the
    interval's start on a 90 kHz clock; the manifest's `index` is its position, which the spike paces by, and `time` that
    timestamp. Only what falls inside the counted interval reaches the encoder, the dirty-rect tally and the
    bitrate; a tick due at or after its end writes a `late` line instead. A pane still since before `startCapture`
    returned may give no frame inside the interval, and then the run ends `ok` with `frames: 0` and no stream. `--box w,h` is the phone's screen in pixels
    as held, and the encode size follows decision 4. The helper refuses an encode size under 1,152 pixels wide: the spike's
    reader traps on a picture narrower than its 36 marker blocks of 32 pixels. `--scaler sck` has ScreenCaptureKit
    crop with `sourceRect` and scale. `--scaler helper` captures the whole window and crops and scales in the helper
    with `VTPixelTransferSession`, the design's fallback if `sourceRect` does not apply to a window. The encoder
    takes only a `complete` frame, as decision 2 says. With `--dirty-filter on` (the default), only one whose dirty
    rects touch `--dirty-area` (the frame's pixels; by default the pane's crop in the window's pixels). Every frame's
    line gives `action` and `touchesPane` (true, false, or null when its dirty rects were missing or unreadable),
    with the filter off too (`outside the interval` for a frame outside it), and the end line's `dirtyRects` counts
    complete frames inside the interval by touches, misses and notRead. `--watch-onscreen` as for `capture`.
  - `content-cost --seconds n`: times one `SCShareableContent` read a second and this process's CPU for it.
  - `grant-watch --seconds n`: reads `CGPreflightScreenCaptureAccess` once a second.
  - `encode-synthetic --seconds n --source w,h --box w,h --stream <name> [--rect] [--still-after s]`: the encode
    path from drawn 420v frames instead of a capture: magenta outside the pane, green inside it, and a moving bar.
  - `peer --socket <absolute path>`: connects to a Unix socket and records the listener's pid (`LOCAL_PEERPID`), uid and
    executable.

  `--stream` is a bare name; the helper writes it beside `--out` and refuses a name with a folder in it. The
  capture, encode and content-cost modes write `interval_start` when `startCapture` returns (content-cost: when its
  reads begin) and `interval_end` after the last second, for the CPU sampler. `--window` is the id the owner
  confirmed once (`pick_window.py new`). `capture` and `encode` read the window again before capturing and refuse
  it unless exactly one iTerm2 window has `--marker` (8 characters or more) in its title, that window is
  `--window`, and its frame is still `--frame` to within half a point.

  The first four modes need the grant. Without it they write `refused` and stop before their first ScreenCaptureKit
  call, since an `SCShareableContent` read is what makes macOS ask. The helper never calls
  `CGRequestScreenCaptureAccess`. Before it reads the grant at all, it refuses unless macOS holds it responsible for
  itself (`responsibility_get_pid_responsible_for_pid`). A helper started from a shell reads, and would capture
  under, the terminal's grant. A parent of pid 1 does not prove a LaunchServices launch: a shell child whose shell
  has exited has parent 1 and still answers to the terminal (measured below).
- `build.sh` (`DERIVED_DATA=<folder> [LOCAL_XCCONFIG=<file>] build.sh`) generates the project and builds it under
  `taskpolicy -b` with `-jobs 7` (`JOBS` to change). When `phone-app/Local.xcconfig` is absent it copies the
  file `LOCAL_XCCONFIG` names into place for the build and deletes the copy on any exit. It refuses to build without
  it, since an ad hoc signature would give each build an identity of its own, and fails unless `codesign` shows one
  team and no ad hoc signature. It passes `CAPTURE_MEASURE_RESULTS`, this folder's `results/`, which the app's
  Info.plist carries as the one folder the helper writes in. It prints the app's path and nothing of the signature.
  It writes the project, `Generated/` and, under `DERIVED_DATA`, the build and its log.
- `run.sh` (`APP=<app> run.sh <results name> <mode> [options]`) makes `results/` if needed, launches the app with
  `open -n -g -W` and `--out results/<name>`, waits for its pid to end, prints the end line, and exits 0 for ok, 3
  for refused and 1 otherwise. It refuses a name with a folder in it and a results file that exists.
- `check_launch.sh` (`APP=<app> check_launch.sh`): the launch rule and the results-folder rule, with `grant-watch`
  only, which never calls ScreenCaptureKit (below).
- `pick_window.py new <before> <after> <marker>` chooses the scratch window once: from two `windows` results, it
  prints the id, title and frame of the one window listed after and not before, and fails unless exactly one window
  opened between them and its title holds the marker. It never searches by title, so a window of the owner's whose
  title holds the marker is never chosen. `pick_window.py frame <windows> <id> <marker>` prints that kept id's
  `x,y,w,h` from a `windows` read just before a capture, and fails, as the helper would refuse, unless the window
  appears in that read, its title holds the marker and no other window's does.
- `move_window.py <windows name> <CGWindowID> <marker> <iTerm2 window id> --out <name> --step <s>:x,y,w,h ...` (the
  session's venv312 Python, with `ITERM2_COOKIE` set as for `iterm_layout.py`) sets the scratch window's frame through
  iTerm2's API at each step's seconds after it starts, for item 13. A step's frame is in ScreenCaptureKit's
  coordinates, as `pick_window.py frame` prints them; the script converts it to iTerm2's Cocoa frame with the main
  display's height from the helper's read. Before the first step it refuses unless the helper's last read in
  `<windows name>` gives the marker to the `CGWindowID` and to no other window, exactly one iTerm2 window's title
  holds the marker and that window is the iTerm2 window named, and its frame, converted, is the read's frame for the
  `CGWindowID` to within half a point; it refuses a step's frame not wholly on that window's display, and before each
  later step a window not at the frame it last left or no longer carrying the marker. It writes each step's frame,
  iTerm2's frame read back, and `asked`, the wall time of the call.
- `iterm_layout.py` (the session's venv312 Python, with `ITERM2_COOKIE` set as below), read only:
  `snapshot --out <name>` writes the raw `list_sessions` hierarchy (each window's frame, and each session's frame
  and title), each window's `async_get_frame`, and every variable of each window, tab and session (iTerm2 answers
  `"*"` with every one; a window's include `title`). `watch --out <name> --seconds n [--title-window <iTerm2
  window id> --title-vars window:title,tab:title,session:name] [--title-every 0.1]` writes each layout notification
  with the hierarchy it carries, a `list_sessions` made just after it, and their window-by-window comparison; each
  `FocusMonitor` update; a `list_sessions` poll every 2 s; and each named title variable read every 0.1 s, one line
  a read, stamped when its answer came, or a line saying iTerm2 no longer lists the window, tab or session.
- `compare_titles.py <watch name> <windows name> <CGWindowID> [--tolerance 0.15] [--pairs <name>]`: for each title
  read and each lag of 0.1, 1 and 2 s, the first helper read at or after the lag, kept as a pair only within the lag
  plus the tolerance. Per variable and lag it counts same, differ, both absent, absent on one side, window not listed,
  late and no read after, and gives the range of the pairs' real lags; `--pairs` writes every pair.
- `cpu_sampler.py --helper <helper results name> --out <name> [--timeout 900]`: once a second, the share of a core
  of the helper (its pid from its start record), every `VTEncoderXPCService` and `WindowServer` (found with
  `pgrep -x`, read with `ps -o cputime=`), until a second after the helper's end line. Its summary counts only the
  samples inside the helper's interval, and WindowServer's samples before it as a baseline. WindowServer's figures
  are medians, since it serves every app and one app's busy second reads 70% or more beside a quiet screen's 1 to
  8%; the helper's and its encoder's are means. An encoder service counts
  as the helper's only when exactly one ran in the interval, a pid seen in a single sample included, and the samples
  before the helper started show no such service; with more it reads "shared, not attributable", and with
  one already running, or no sample before the helper, the path's total is not summed. For `content-cost`, which
  makes no encoder, the total is the helper and WindowServer over its baseline. A process with no pid reads absent,
  not zero.
- `peer_listen.py <parent folder> <app> --out <name>`: the listening end of the `LOCAL_PEERPID` check.
- `results_dir.py`: the Python scripts read and write measurement files only in `results/` (git-ignored; results
  hold window titles), made on first use, and refuse a name with a folder in it.
- `check_capture.py` (`python -m pytest -p no:cacheprovider check_capture.py`), `check_stream.py <stream>
  [--corners-green]`, `HelperCheck/` and `SizeCheck/` (built by `check_capture.py`), and `PlayCheck/`
  (`swiftc -o <scratch>/play-check ../VideoDecode/App/StreamFile.swift ../VideoDecode/App/Decoder.swift
  PlayCheck/main.swift`, then `play-check <folder> <stream name>`): the checks below.

## Ways it can fail without saying so, and the check for each

Entries 1 to 15 come from designing the helper, and this list after the code. Entries 16 to 24, and the parts of 1,
11 and 12 about the launch, the dirty rects' shape and the CPU interval, came from review; each of their checks came
first, and failed on the code it judges, before the fix, except entry 21's differing pair, which the code already
counted right and a copy with its differ branch broken failed. Where an entry names a broken copy that failed its
check, that copy ran.

1. A helper charged to another process's grant: started from a shell, or orphaned to launchd, it reads the
   terminal's grant and captures under it. The helper reads its responsible process before the grant and refuses
   unless that process is the helper. `check_launch.sh` runs it from the shell, orphaned (parent 1), and through `run.sh`. The
   build at 85ab48dd failed it: it read the terminal's grant before refusing the shell launch, and ran the orphaned
   one.
2. A ScreenCaptureKit call before the grant check makes macOS ask the owner. Every grant mode checks first; run
   without the grant, all four wrote `start`, `granted` and `end` lines and nothing else.
3. A results file that stops early reads as a short run. Every run ends with an end line; `run.sh` reports a file
   without one as a helper that died.
4. A build signed ad hoc gets a grant identity of its own. `build.sh` refuses without the team file and fails
   on an ad hoc signature, before anything runs.
5. The encode size loses a pixel to floating point, or ignores the bound. `SizeCheck/` checks seven worked
   examples of decision 4, one of which a scale held in doubles gets wrong (517 by 400 into a 490-wide box gives 488,
   not 490), and fails without the bound.
6. VideoToolbox falls back to a software encoder, which changes item 4's CPU. The helper reads
   `UsingHardwareAcceleratedVideoEncoder` back and stops unless it reads true; the manifest records it.
7. Keyframes fall where VideoToolbox chooses, or a tick's keyframe is not one. `check_stream.py` fails unless
   the helper forced every keyframe (start or tick) and every changed frame is not a keyframe. A build with the tick's
   keyframe flag cleared failed it (2 frames whose reason and flag disagree).
8. The Annex B bytes are wrong: a length prefix left in, parameter sets missing, offsets that do not tile the
   file. `check_stream.py` checks the bytes and that ffprobe decodes exactly the manifest's frames at its size;
   `PlayCheck` decodes every frame with the spike's own `StreamFile.swift` and `Decoder.swift`.
9. The helper crops the wrong place, for example with the vertical offset's sign reversed.
   `check_stream.py --corners-green` fails if any corner of any frame is not the synthetic pane's green. A build
   with the sign reversed failed it on every corner of every frame (304 pixels).
10. A stream the spike cannot play: its plan withholds position 100 as a P-frame and crashes on fewer than 101
    frames. The end line's `spikePlan` says `ok` or why not.
11. The dirty-rect filter judges nothing: rects in a shape the helper does not read count as touching the pane, so
    filter on and off agree whatever the rects say. The helper reads them as `SCStream.h` documents, CGRects boxed in
    `NSValue`, in pixels, and as real frames on macOS 27 carry them, `CGRect` dictionaries in pixels; the helper
    records anything else as `unreadable: ...`, encodes its frame, and counts it
    `notRead`. `HelperCheck` feeds it sample buffers made by hand; the build at 85ab48dd read the documented form
    as unreadable.
12. The CPU sampler reads 0 for a process that is not running, or counts another process's work. It marks an
    absent process absent, takes the helper's pid from its start record, and sums nothing when more than one encoder
    service ran, a pid seen once included, when the one service ran before the helper started, or when no sample
    came before the helper; `content-cost`'s total takes no encoder CPU; another app's busy second moves no
    WindowServer figure (`check_capture.py`, from worked figures). The sampler at 9221dbcb summed 16.0, 17.0 and
    19.0 for the first three, and at 1063bc65 read 7.5 over the baseline where the steady figures give 10.
13. The iTerm2 script changes something. `check_capture.py` fails if it calls any iTerm2 API outside a read-only
    list; a copy that calls `async_activate` failed it.
14. The iTerm2 script's layout or focus task dies, and its missing lines read as "iTerm2 sent nothing". The
    package drops what a notification task raises, so the script writes an `error` line, ends with `status:
    error` and exits 1. `check_capture.py` checks the line each kind of update and notification becomes.
15. The dirty-rect filter drops frames that changed, if the rects come in another space than the crop. Every
    frame's line records its rects, `action` and `touchesPane`; runbook step 10 runs the filter off and on with a
    repaint known to lie outside the pane.
16. A stream narrower than the spike's 1,152-pixel marker strip traps the spike's reader. The helper refuses such an
    encode size; `SizeCheck/` checks the edge, and `run.sh` with a 1000-wide encode wrote an `error` end line. A
    1000-wide stream from the build at 85ab48dd stopped `PlayCheck` at the reader's precondition.
17. The encoder takes a `started` frame, against decision 2. It takes only `complete` frames; `HelperCheck` checks
    each status.
18. Frame counts on one clock and the run's length on another, so frames fall outside every `second` row. One
    clock starts when `startCapture` returns; the helper counts frames before it and after the last second apart
    (`HelperCheck`).
19. The CPU summary averages seconds outside the capture. It counts only samples inside the helper's interval lines
    (`check_capture.py`).
20. The helper captures the wrong window, or a crop read before the window moved. The runbook chooses the window's id
    once, as the one window opened between two reads, and the owner checks its title and frame by sight; no step searches by
    title. Before each capture the helper reads the window again and refuses it unless one title holds the run's
    marker, that window is the one named, and its frame is the one given (`HelperCheck`, and `pick_window.py`'s
    checks). The picker at 9221dbcb, searching by title, named an owner's window whose title held the marker.
21. A title pair labelled with the wrong lag, or a missing title counted as a match or dropped. `compare_titles.py`
    pairs only within the lag plus a tolerance, keeps each pair's real lag, and counts absent titles and gone windows
    apart (`check_capture.py`, from worked figures, one pair of them differing; the old join counted a read 1.5 s
    later as 1 s later, and a copy whose differ branch answers "same" failed the check).
22. An mp4 that drops the encoder's timing, so the phone check cannot judge a still pane's 2 s cadence, or timing
    that drifts. The helper stamps each frame and tick with its own time on a 90 kHz clock, so one tick beside a frame moves
    nothing after it, and the mp4 keeps those steps. `check_stream.py` checks each packet's time against the
    manifest, and the manifest's ticks against when they were due, a whole number of `keyframeSeconds` from the
    interval's start, to within 20 ms (`HelperCheck` checks the clock). An `ffmpeg -r 30` remux of a stream still
    after 3 s failed the first: its tick keyframe at slot 91, where the manifest has 120. A 10 s synthetic encode at
    9221dbcb failed the second, its ticks 33 to 133 ms late, each one pushing every frame after it a slot.
23. A result written outside `results/`. `run.sh` and the Python scripts take bare names; the helper refuses any
    `--out` outside the folder `build.sh` named before it writes a line, and a `--stream` with a folder in it
    (`check_launch.sh`, `check_capture.py`, and the end line of a run given `../escape`). The helper at 9221dbcb
    wrote its launch refusal to an `--out` in a temporary folder and to `results/../`.
24. Frames outside the counted interval in the stream, the dirty-rect tally or the bitrate: a frame before
    `startCapture` returned, after the last second, or a tick due exactly at the end, as every even-length run has.
    The encode decides on each frame's place in the interval from one clock reading, and the stream clock refuses
    frames and ticks at or after the end (`HelperCheck`; `check_stream.py` refuses a frame past the end). A 10 s
    synthetic encode at 9221dbcb held four frames past its end, the last a tick at 10.133 s.

Entries 25 to 33 came before the code for section 6, items 13 and 14.

25. Item 13, a capture that keeps its status, content rect and buffer size after the window moves while its pixels
    show another part of the window, or a picture frozen at the move: the frame lines show neither. The move run
    encodes with the dirty filter off (with `--scaler sck` the filter judged every frame a miss, item 2), the pane
    repaints changing text throughout, and the runbook takes a still either side of the move and their difference
    image, in which a crop shifted by a pixel lights every edge and a frozen picture leaves the changing line dark.
26. A move that did not happen, or not when the stills assume: `move_window.py` writes each frame it set, iTerm2's
    frame read back after it, and the time, and `--watch-onscreen`, which `encode` now takes too, writes
    `SCWindow.frame` each second, so the runbook takes each still on the side of the move both clocks show.
27. One kind of move read as every kind: the script sets a frame at once, a jump; the owner's drag passes through
    many frames, and only the runbook's hand step tries it.
28. The wrong window moved: `move_window.py` moves only the iTerm2 window named, and refuses unless exactly one
    iTerm2 window's title holds the marker, that window is the one named, and its frame, converted to
    ScreenCaptureKit's coordinates, is the frame the helper's last read gives the kept `CGWindowID` to within half a
    point; it refuses a frame not wholly on that window's display, and before each later step a window not at the
    frame it last set. `check_capture.py` checks each refusal and the conversion against item 1's worked figures.
29. Item 14, the answer read from the wrong lines: a capture started on a hidden window may give its only frame,
    `suspended` or not, before `startCapture` returns, counted in `beforeStart` with no `t` and in no `second`
    row, so the rows read "no frame". The runbook reads the frame lines in order of `wall`, `interval_start`
    among them.
30. No frame read as the answer when the stream had died: each item 14 run ends with the window shown again, and a
    run with no `complete` frame after that answers nothing.
31. `isOnScreen` read as hidden: item 5 found it true through a move to another Space. The owner says what the
    screen showed; the results give the frames.
32. A pause that is not the design's: decision 13 stops the `SCStream` and starts it again. `capture`'s
    `--pause-at` and `--resume-at` call `stopCapture` and then `startCapture` on the same stream, never read the
    window again, and write `paused`, `resume_called` and `resumed`, or `resume_failed` with the error, on the
    frames' clock; the helper refuses a schedule out of order or outside the interval before the capture (`HelperCheck`).
33. A `suspended` frame after a resume that belongs to an earlier hide: the pause runs hide the window only after
    `paused`, so the stream carries no `suspended` from before the pause.

## Verified without the grant (2026-12-06, on this Mac, at dcf2a676)

- `build.sh` built and team-signed the app, with the results folder in its Info.plist; it deleted its copy of
  `Local.xcconfig` after.
- `check_launch.sh` passed: the helper refused an `--out` in a temporary folder and one through `results/../` with
  exit 2 and no file; started from the shell and orphaned (parent 1), the helper refused before reading the grant; through
  `run.sh` its responsible pid was its own. Through `run.sh`, `windows`, `capture`, `encode` and
  `content-cost` each wrote `start`, `granted` and a `refused` end line with the no-grant text, and exited 3.
- `encode-synthetic`, 9 s with the pane still after 5 s, source 1600 by 1000, pane 1400 by 800 at (100, 150), box
  1180 by 2556: 153 frames at 1180 by 674, keyframes at the start and the ticks at 2.003, 4.003 and 6.001 s, the
  tick at 8 s skipped as unchanged. `check_stream.py --corners-green` passed, the mp4 included, and `PlayCheck`
  decoded all 153 frames in one session. The mp4 plays 8.998 s from its first frame.
- `encode-synthetic`, 10 s, frames to the end: 300 frames and ticks at 2.005, 4.007, 6.005 and 8.004 s; the tick
  due at 10 s wrote a `late` line and reached no stream. `check_stream.py --corners-green` and `PlayCheck`
  passed.
- `cpu_sampler.py` beside synthetic encodes, no encoder service running before. 6 s: the helper at 4.6% of a core
  over the interval (its own `getrusage` said 4.4%), one `VTEncoderXPCService`, started after the helper, at 1.1%.
  60 s: the helper at 5.1% (its own 5.1%), the service at 1.2%, and every tick within 7.3 ms of when due, the
  one due at 60 s refused. WindowServer read 1 to 8% a second but for one second in each run, at 75% in the 6 s
  run's interval and 70% in the 60 s run's baseline, from no cause the run shows; their means put WindowServer 14.3
  points over its baseline in one and 6.1 under it in the other. The medians read 0.9 over and 2.2 under. A
  synthetic encode captures nothing, so about 2 points either way is this screen's noise in WindowServer's figure.
- The runbook's lines run as printed in zsh and in bash: `pick_window.py new` and `frame` on fixture reads;
  `before` stopped at its `windows` read, refused for the grant, with `FRAME` emptied and iTerm2 never asked;
  `cm capture` passed each value as its own argument, as the start line recorded, and the helper refused it for the
  grant through `run.sh` (exit 3).
- `check_capture.py`: 30 passed. A copy of the stream clock with the old slot rule failed `HelperCheck` (the tick
  at 4 s stamped 4.0333); a copy of `compare_titles.py` whose differ branch answers "same" failed its check.

## Verified without the grant (2026-12-10, on this Mac, at 17114152)

For items 13 and 14, without launching the helper: `build.sh` built and team-signed the app with `--pause-at`,
`--resume-at` and `encode`'s `--watch-onscreen`, and deleted its copy of `Local.xcconfig`; `check_capture.py`: 35
passed. A copy of the pause schedule taking a resume at the pause failed `HelperCheck`, and a copy of
`move_window.py` that let a step leave the display failed its check. `move_window.py` never ran against iTerm2, and the
`mover` function ran in zsh and bash against a stub. Live, nothing of items 13 and 14 has run.

Not verified: whether a still pane's first frame comes before `startCapture` returns. In each still run live, the helper
counted one complete frame, with a dirty rect of zero size, before the interval; `Capture.swift` sets the counting
origin on the capture queue after the await, so the order against the return stays open.

## Run live (2026-12-07, on the owner's Mac, at 7e22e8c)

The runbook below ran with the owner, steps 1 to 14, on scratch windows on a virtual display; the figures are in
the video spec, section 6, items 1 to 5 and 8, and its open question 7. The live run needed two fixes:

- The first capture aborted in `SLSGetDisplaysWithRect` (`CGS_REQUIRE_INIT`): a window's content filter needs a
  window server connection, which a helper with no `NSApplication` lacks. `main.swift` now sets
  `NSApplication.shared` to the prohibited activation policy before any capture (acc7605).
- Real frames carried their dirty rects as `CGRect` dictionaries, so every frame read `unreadable` and the filter
  judged none (entry 11). `FrameInfo` reads both forms; `HelperCheck`'s dictionary case now expects the rect read
  (7e22e8c), a check changed in the same commit as the code it judges.

Not done live: a display asleep (step 12, the owner's call), dragging a divider and dragging a tab to another window
(step 7). The grant survived both rebuilds, the step-3 one with no change to the code and the one after acc7605
(`results/grant-after-fix.jsonl`); a notarized update was not tried.
Step 13's landscape stream failed `check_stream.py` on one tick 37 ms late against its 20 ms bound.

## Run live (2026-12-10, on the owner's Mac, at bbddc983)

Steps 1, 2, 4 and 15 to 17 ran with the owner, on a scratch window on the virtual display; the figures are in the
video spec, section 6, items 13 and 14. Step 1: `build.sh` built the app, `check_capture.py` passed 35, `check_launch.sh`
passed, and the synthetic encode gave 153 frames at 1180 by 674 with keyframes at frames 0, 61, 122 and 152 on the hardware
encoder. The grant made on 2026-12-07 still held (`grant-now`). Notes from the run:

- The parent made the scratch profile, as an iTerm2 dynamic profile, and the scratch window, through the Python API's
  `async_create`, and deleted both after. In place of step 2's check by sight, the window's id came from `async_create`
  and the helper's frame matched the frame the parent set.
- A split made with the default profile retitled the window `Default`, and `pick_window.py` refused it ("window
  13089's title 'Default' does not carry 'cm-scratch-qmvle'; stop before any capture"). The parent split it again with
  the scratch profile.
- Step 15's drag by hand needed the owner to slide the virtual display so that it shared an edge with a real one. The
  first two runs (`drag`, `drag2`) caught no movement and are void; `drag` also failed `check_stream.py` on a tick
  299 ms after its due time ("tick 409 at 14.299 s, 299 ms from its 14 s"). The third (`drag3`) moved the window
  and, in the same gesture, widened it by 200 points.
- Steps 16 and 17 ran minimised only, the window minimised and shown again by AppleScript (`set miniaturized` of the
  window's id). On another Space they did not run: switching Spaces on the virtual display left the scratch window on
  screen (`resume-space` read `isOnScreen` true throughout, its frames unbroken), and the owner skipped them. This Mac
  has a Space for each display.

Not done live: a capture started or resumed on a window on a Space not shown. Step 18 ran: the DerivedData folder and
the scratch profile went after the run, and `results/` after the spec took its figures.

## Runbook

Times are estimates. **[grant]** needs Screen Recording for the helper. **[windows]** moves, resizes or rearranges
iTerm2 windows: only scratch windows the owner opens for this on the virtual display kept for scratch windows, never
the owner's own. **[owner's OK]** runs only after the owner says so. Run everything from this folder, in zsh or bash,
after these once:

```
export APP=<the path build.sh printed>
export PYTHONDONTWRITEBYTECODE=1
PY=<the session's venv312 python>
MARK=<the scratch profile's name, from step 2>
```

and these three shell functions, which run alike in zsh and bash. `layout` runs the iTerm2 script with its cookie.
`before <name>` names a capture and reads the kept window again, since a window moved or resized in an earlier step
makes an old frame and crop wrong. `cm <capture or encode> <options>` runs that capture on the kept window:

```
layout() { ITERM2_COOKIE="$(osascript -e 'tell application "iTerm2" to request cookie')" $PY iterm_layout.py "$@"; }
before() {
  N="$1"; FRAME=""
  ./run.sh "win-$N.jsonl" windows || return
  FRAME="$($PY pick_window.py frame "win-$N.jsonl" "$WIN_ID" "$MARK")" || return
  layout snapshot --out "layout-$N.jsonl"
}
cm() { ./run.sh "$N.jsonl" "$1" --window "$WIN_ID" --frame "$FRAME" --marker "$MARK" "${@:2}"; }
```

Each value goes to a command as one quoted argument. Every results name lands in `results/`, and each capture's
names are new: `run.sh` refuses a results file that exists. Before each capture (steps 8 to 13), `before
<name>`; the helper reads the window once more and refuses it if it has moved since or another window carries the
marker. When `pick_window.py` fails, `before` stops with `FRAME` empty, so the helper refuses the run; if it
says the window has gone, choose it again as in step 4. `<pane>` is the pane's frame in the window's points, from
`layout-$N.jsonl`.

1. **Build and check** (parent, 4 min). `DERIVED_DATA=<scratch>/dd LOCAL_XCCONFIG=<main checkout>/phone-app/Local.xcconfig
   ./build.sh`; `$PY -m pytest -p no:cacheprovider check_capture.py`; `./check_launch.sh`; `./run.sh
   synthetic.jsonl encode-synthetic --seconds 9 --still-after 5 --source 1600,1000 --rect 100,150,1400,800 --box
   1180,2556 --stream synthetic`, then `$PY check_stream.py results/synthetic --corners-green`.
2. **Scratch profile** (owner, 3 min). Make a scratch profile, not one the owner uses: item 2 turns its status bar's
   CPU graph on and off. Name it with a marker, `cm-scratch-` and a few random letters (the parent sets `MARK` to
   it), set its title to show only the profile name with applications not allowed to change it, and turn off the
   cursor's blink, so a still pane repaints only what the step means to. Open no window with it yet: step 4 chooses
   the scratch window by its opening.
3. **Item 3, the grant** (owner and parent, 5 min) **[grant]**. Parent: `./run.sh grant-watch.jsonl grant-watch
   --seconds 300`, left running. Owner: System Settings > Privacy & Security > Screen Recording. The helper never
   asked, so the list lacks it; add it with + from `$APP` (Cmd-Shift-G in the file sheet reaches `/private/tmp`),
   turn it on, and note the name and icon the list shows and any "quit and reopen" sheet. The `grant` lines show
   whether the running helper saw the grant (`changed: true`) without a relaunch. Then the parent rebuilds (step
   1's command) and runs `./run.sh grant-rebuilt.jsonl grant-watch --seconds 2` against the new build: granted or
   not says whether a rebuild with the same team keeps the grant. This session cannot measure a notarized Developer
   ID release, or whether macOS asks again after a period; the owner notes any prompt from the helper in the days
   after. If this macOS offers no + there, stop: the only other way onto the list is a request, which this helper
   never makes, and the parent decides what comes next.
4. **Choose the scratch window; item 1, frames, coordinates and the marker** (owner and parent, 4 min) **[grant]
   [windows]**. Parent: `./run.sh win-before-open.jsonl windows`. Owner: open one window with the scratch profile,
   move it onto the virtual display and maximise it there, and open nothing else meanwhile. Parent: `./run.sh
   win-after-open.jsonl windows`, right after it `layout snapshot --out layout-after-open.jsonl`, then
   `$PY pick_window.py new win-before-open.jsonl win-after-open.jsonl "$MARK"`. It prints the one window opened
   between the reads, its title and frame; the owner checks by sight that the title is the one on the window just
   opened and the frame is where it sits, and only then the parent sets `WIN_ID=<that id>`, kept for the whole
   session. If it fails because no title holds the marker, `SCWindow.title` does not show it: stop before any
   capture, since the helper can tell the scratch window from the owner's only by it. If it fails because more than
   one window opened, repeat the step. Then compare each `SCWindow.frame` in `win-after-open.jsonl` with
   iTerm2's window frame, read as is and converted with the displays' `cgBounds` on the guess that iTerm2's is
   Cocoa's, origin at the bottom left of the main display; whichever matches answers the coordinates question.
   `encode` refuses a stream under 1,152 pixels wide, so every pane passed to it needs 576 points of width on a 2x
   display; maximised, the window leaves room for the split panes of step 8.
5. **Item 1, ties** (owner and parent, 5 min) **[grant] [windows]**. Owner: a second scratch window, both maximised
   on the virtual display (same frame), then both in one native full-screen Space. Parent, at each: `./run.sh
   win-ties-<1 or 2>.jsonl windows` and `layout snapshot --out layout-ties-<1 or 2>.jsonl`.
6. **Item 1, titles** (owner and parent, 4 min) **[grant]**. Owner: in the scratch profile, let applications change
   the title again and add the session's title to it, then an agent working in the scratch window, or a loop that
   sets its title (`for i in $(seq 1 600); do printf '\e]0;title %s\a' $i; sleep 0.2; done`). Parent, together:
   `./run.sh windows-titles.jsonl windows --every 0.1 --seconds 120` and `layout watch --out titles.jsonl
   --seconds 120 --title-window <iTerm2 window id> --title-vars window:title,tab:title,session:name`; then
   `$PY compare_titles.py titles.jsonl windows-titles.jsonl "$WIN_ID" --pairs title-pairs.jsonl`. Owner, after:
   the title back to the profile name alone, unchangeable.
7. **Item 1, what the daemon hears** (owner and parent, 8 min) **[windows]**. Parent: `layout watch --out
   changes.jsonl --seconds 480`, and a line in `results/marks.txt` as the owner names each step (`echo
   "$($PY -c 'import time; print(time.time())') <step>" >> results/marks.txt`). Owner, on scratch windows only,
   about 20 s apart: select another tab; select another pane; split a pane; close a pane; maximise a pane; drag a
   divider; move the window; resize it; drag a tab from the second scratch window to the first, so the kept window
   stays open. Each step's `layout` and `focus` lines, or only a `poll`, say which notification reported it,
   and `comparison` whether the carried hierarchy matched `list_sessions`. Owner, after: close the second scratch
   window, so one window carries the marker.
8. **Item 1, sourceRect** (owner and parent, 4 min) **[grant] [windows]**. Owner: split the scratch window so one
   pane sits away from its top left, for example right and then bottom, and in that pane give it a color of its own
   (`printf '\e]11;#00aa00\a'`; `printf '\e]111\a'` puts it back), then keep it repainting during the captures
   (`while :; do date; sleep 0.5; done`). Parent, `--rect` that pane's frame: `before rect-capture`, `cm capture
   --seconds 5 --rect <pane>`; then `before rect-encode`, `cm encode --seconds 5 --scaler sck --rect <pane> --box
   1180,2556 --dirty-filter off --stream rect-encode` (the filter off, since step 10 has not yet found the dirty
   rects' space) and `ffmpeg -i results/rect-encode.mp4 -frames:v 1 results/rect-encode.png`. A green picture means `sourceRect` applies to a
   window and from the window's top left; another part of the window, or the window flipped top to bottom, gives
   the origin it uses; the whole window squeezed means it does not apply. If the window's origin is not it, repeat
   with the rect moved to the display's coordinates, under a new name. The `frame` lines' `contentRect` say the
   same in numbers.
9. **Item 2, a still pane** (owner and parent, 6 min) **[grant]**. Owner: the scratch pane at a prompt, nothing
   running, the pointer off the window; the status bar's CPU graph on, then off, as the parent asks. Parent, each 30
   s: run A, graph on, whole window: `before still-a`, `cm capture --seconds 30`, the graph's cadence (complete
   frames a second, their dirty rects on the status bar); run B, graph off, whole window, the baseline: `before
   still-b`, `cm capture --seconds 30`; run C, graph on: `before still-c`, `cm capture --seconds 30 --rect <the
   pane without the status bar>`; run D, graph off, `before still-d` and the same. The pane stays still in all four, so every complete frame in C beyond D's
   is a repaint outside the crop: about A's cadence means a `sourceRect` that leaves the status bar out still gets
   a frame for each, none means it does not. The `second` lines give the counts, the `frame` lines each frame's
   status and dirty rects. Write down two rates for step 10: the graph's frames a second uncropped, A's complete
   frames a second less B's, and cropped, C's less D's.
10. **Item 2, the dirty-rect filter** (owner and parent, 6 min) **[grant]**. Graph on. For each of `--scaler helper`
    and `--scaler sck`, the owner runs `for i in $(seq 1 60); do echo $i; sleep 0.5; done` in the pane while the
    parent runs `before dirty-off-<scaler>`, `cm encode --seconds 35 --rect <pane> --box 1180,2556 --scaler
    <scaler> --stream dirty-off-<scaler> --dirty-filter off`, then `before dirty-on-<scaler>` and the same with
    `--stream dirty-on-<scaler> --dirty-filter on`. Judge each filter-off run's `dirtyRects` against step 9's
    rate for the frames that scaler receives: `--scaler helper` captures the whole window, so its graph repaints
    arrive at the uncropped rate (A less B); `--scaler sck` crops with `sourceRect` as runs C and D did, so they
    arrive at the cropped rate (C less D). Expect about 60 or more `touches` (the echoes), `misses` near that
    scaler's rate times 35 s, and `notRead` 0; then the filter-on run encodes about the `touches` and drops the
    `misses`. A `notRead` above 0 leaves that many frames unjudged, so say so beside the figures. Where the rate
    is near 0, as when `sourceRect` keeps the graph's repaints from arriving, expect `misses` of 0, which says
    nothing about the rects' space: judge the space by the other scaler's run. `misses` of 0 where the rate is
    well above 0, with the graph repainting, means the rects are not in the crop's space: read their space from
    the `frame` lines and give it as `--dirty-area` in steps 11 and 13, or run both with the filter off and say so
    beside their figures.
11. **Item 4, CPU** (owner and parent, 12 min) **[grant]**. For each of still (a prompt) and scrolling (`while :; do
    ls -la /usr/bin; sleep 0.1; done`), and each scaler: `pgrep -x VTEncoderXPCService` must print nothing, else
    wait until an earlier encode's service has gone; `before cpu-<case>-<scaler>`; the parent starts `$PY
    cpu_sampler.py --helper "$N.jsonl" --out "sample-$N.jsonl"` in a second shell, with `N` set the same, and
    waits 15 s for its baseline and its samples before the helper, then runs `cm encode --seconds 60 --rect <pane>
    --box 1180,2556 --scaler <scaler> --stream "$N"`. Then the sampler the same way around `./run.sh
    content-cost.jsonl content-cost --seconds 60`, with `--helper content-cost.jsonl`; its total takes no encoder
    CPU.
    Compare each summary's `pathPercent` with section 7's 21%, and give it with WindowServer's share beside it:
    beside a synthetic encode, which captures nothing, that share read about 2 points either way. When the summary gives no total, its `path` says
    why: another encoder ran, one was already running, or the sampler started late; note what, and rerun once that has
    cleared. A still case can end with `frames: 0` when the pane's only complete frame came before the interval:
    its figure then holds no encode, and says so.
12. **Item 5** (owner and parent, 4 min) **[grant] [windows]**. Parent, three times, `before onscreen-minimise`,
    `before onscreen-space` and `before onscreen-sleep`, each followed by `cm capture --seconds 60
    --watch-onscreen`. Owner, one per run, at about 10 s and back at about 30 s: minimise the scratch window; move
    it to another Space; let the displays sleep without locking (the owner chooses how; the virtual display sleeps
    with the others).
13. **Item 8, text on the phone** (owner and parent, 10 min) **[grant]**. Parent: `before phone-portrait`, `cm encode
    --seconds 30 --rect <pane> --box <the phone's screen in pixels, portrait> --stream phone-portrait`, then `before
    phone-landscape` and the same with the box turned for landscape and `--stream phone-landscape`, while the owner scrolls text in the pane for the first 15 s and leaves it still for the rest;
    `$PY check_stream.py results/phone-portrait` and the same for `phone-landscape`. The owner opens each `.mp4` on the iPhone full screen, fit-width
    and pinched to 1:1. The mp4 holds the encoded frames at their own times, so the still half shows the 2 s
    keyframes as the phone would get them. The spike route (copy both files into `VideoDecode/App/Streams/`, add the
    name to `streams.json`, build, launch with `-streams <name>`) does not answer item 8: `run-on-device.sh`
    refuses any list but its thirteen, the spike paces frames by position, not by time, and shows the picture in a
    1.6:1 box with no zoom.
14. **Item 3, LOCAL_PEERPID** (parent, 1 min) **[owner's OK]**. No grant needed, but it opens a Unix socket between
    two processes. `$PY peer_listen.py "$TMPDIR" "$APP" --out peer-listen.jsonl` (it waits 60 s and writes the
    socket's path first), then `./run.sh peer-helper.jsonl peer --socket <that path>`. The socket sits in a 0700
    folder under `$TMPDIR`, not in `results/`: a Unix socket's path holds at most 103 bytes. `isHelper` in the
    listener's `peer` line answers decision 13's check; the helper's line names the listener.
15. **Item 13, a window moved and resized while captured** (owner and parent, 10 min) **[grant] [windows]**. Steps 1,
    2 and 4 first, in a session of their own: step 1's build and checks, the scratch profile, and the scratch window
    chosen and kept as `WIN_ID`. The grant from step 3 survived team-signed rebuilds (Run live, above); `./run.sh
    grant-now.jsonl grant-watch --seconds 2` must read granted before this step, else do step 3. Owner: split the
    scratch window and give one pane a color of its own, and keep that pane repainting, as in step 8. Parent: `layout snapshot --out
    layout-ids.jsonl`, and from it `ITERM_WIN=<the iTerm2 id of the window whose title variable holds $MARK>`, then,
    in each shell used below, after the exports and functions above:

    ```
    mover() { ITERM2_COOKIE="$(osascript -e 'tell application "iTerm2" to request cookie')" $PY move_window.py "win-$N.jsonl" "$WIN_ID" "$MARK" "$ITERM_WIN" "$@"; }
    ```

    `mover` reads the frame `before` just read, so each move follows a `before` with the same `N`; a step's frame is
    in the coordinates `before` prints, and must stay on the virtual display. A maximised window has nowhere to go:
    `before shrink`, then `mover --out mover-shrink.jsonl --step 0:<x,y,w,h>`, a frame a few hundred points smaller
    each way, then `before` again for the pane's new `<pane>` from its `layout-*.jsonl`.
    - **A move by the script.** First shell: `before move`, then `cm encode --seconds 20 --scaler sck --rect <pane>
      --box 1180,2556 --dirty-filter off --watch-onscreen --stream move`. As soon as it runs, second shell: `N=move`
      and `mover --out mover-move.jsonl --step 8:<the frame moved 300 points right and 200 down, same size>`.
    - **A drag by hand.** First shell: `before drag`, then the same `cm encode` with `--stream drag`; the owner, at
      the parent's word about 8 s in, drags the window by its title bar for two or three seconds, on the virtual
      display, and the parent writes a mark line as step 7 does (`results/marks.txt`) when the drag starts and ends.
    - **A resize, if time allows.** `before resize`, the same `cm encode` with `--stream resize`, and in the second
      shell `N=resize` and `mover --out mover-resize.jsonl --step 8:<the same origin, 200 points wider>`. The design
      answers a resize with a new `target` line, so this run only records what the old `sourceRect` shows after one.

    Then, for each stream `S`: `$PY check_stream.py results/$S`; a still a few seconds before the move (the
    `mover` line's `asked`, or the first mark) and one a few seconds after it, on the stream's time (the mp4
    starts at the first encoded frame; the `frame` lines' `t` and `wall` give the offset): `ffmpeg -v error -ss
    <before> -i results/$S.mp4 -frames:v 1 results/$S-before.png`, the same with `<after>` into `$S-after.png`, and
    `ffmpeg -v error -i results/$S-before.png -i results/$S-after.png -filter_complex blend=all_mode=difference
    -frames:v 1 results/$S-diff.png`. Item 13 holds for the move when the stream has frames on both sides of it,
    the `window_state` lines and the `mover` line show the window moved, the two stills show the pane, and the
    difference is dark but for the repainting text: an edge lit all round means the crop moved, no lit text a frozen
    picture (entry 25). Note each `frame` line's status, `contentRect` and `buffer` either side of the move.
16. **Item 14, a capture started on a hidden window** (owner and parent, 6 min) **[grant] [windows]**. After step 15,
    or after steps 1, 2 and 4. Twice, once minimised and once on another Space: owner, hide the scratch window
    (minimise it; or, from Mission Control, move it to another Space of the virtual display and show a different
    Space there), never one of the owner's own windows. Parent: `before start-minimised` (or `start-space`; `before`
    checks that the helper still lists the hidden window), then `cm capture --seconds 30 --watch-onscreen`;
    at the parent's word about 15 s in, the owner shows the window again, and the parent writes a mark line. Read
    the `frame` lines in order of `wall`, `interval_start` among them, since a frame before `startCapture` returned
    sits in `beforeStart` and in no `second` row (entry 29): up to the mark, a `suspended` frame, from which the
    design's helper reports `hidden`, no frame at all, or an error in the end line; after it, `complete` frames,
    without which the run answers nothing (entry 30). Write down what the screen showed; `isOnScreen` does not
    say (entry 31).
17. **Item 14, a capture resumed on a hidden window** (owner and parent, 8 min) **[grant] [windows]**. First the
    control, the window shown throughout: `before resume-shown`, `cm capture --seconds 20 --pause-at 5 --resume-at
    10`; `complete` frames after `resumed` show that the same stream starts again at all, and a `resume_failed`
    line that it does not, which answers how decision 13 can resume. Then twice, minimised and on another Space,
    as in step 16: `before resume-minimised` (or `resume-space`), `cm capture --seconds 40 --pause-at 5
    --resume-at 20 --watch-onscreen`; the owner hides the window at the parent's word about 10 s in, after the
    `paused` line, so the stream carries no `suspended` frame from before the pause (entry 33), and shows it again
    about 30 s in, with a mark line at each. Read the lines from `resume_called` to the second mark in order of
    `wall`: a `suspended` frame, no frame, or a `complete` frame while the window stayed hidden, which is a finding
    of its own; then `complete` frames after the window shows again (entry 30).
18. **After** (parent and owner, 2 min). Parent deletes the DerivedData folder and, once the parent has the
    figures, `results/`. The owner deletes the scratch profile and decides whether to turn the helper off or remove it in
    Screen Recording.
