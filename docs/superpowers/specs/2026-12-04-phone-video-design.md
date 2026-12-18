# Phone video: one iTerm2 pane as live video in the app

Drafted 2026-12-04, for section 7 and section 5 item 9 of the phone access
design (`2026-11-05-phone-access-design.md`, "the phone access spec" below).
No part of it exists but its measuring spikes: the decoder spike,
`phone-app/Spikes/VideoDecode/`, run on the Simulator and the iPhone
(section 8), the capture helper, `phone-app/Spikes/CaptureMeasure/`, and the
link spike, `phone-app/Spikes/LinkLatency/`, the last two measured for
section 6. The owner ruled on its questions on
2026-12-04, and on what the live session changed on 2026-12-07; each ruling
sits in the decision it settles, with the alternative it beat, and what is
still open is under Open questions.

The phone access spec's scope (ruled 2026-11-05) names "a custom voxl that
streams only the iTerm2 window, cropped to a tab or pane, typing through
iTerm2's send-text". This design says how, inside that spec's security model:
mutual TLS 1.3 with both ends pinned, the gateway's ports and leases, no new
crypto dependency.

## What video adds, and what it does not

The text terminal (decisions 6 to 8 of the phone access spec) attaches to a
session's tmux pane. Video adds:

- **A session not under tmux.** The text terminal refuses one; video shows
  any iTerm2 pane.
- **The pane as the Mac draws it**: iTerm2's own rendering, inline images,
  its status bar, a TUI exactly as laid out for the Mac's width.
- **No resize.** The tmux attach shrinks the Mac's pane to the phone's size
  while the phone is attached (decision 7 there); video only reads pixels.

It does not give text the phone can select or search, it costs a Mac core
share and bandwidth the terminal does not, and it cannot show a background
tab: a tab has no pixels until it is selected (section 7 there, measured
2026-11-05), so **Watch** selects it on the Mac (decision 1).

## 1. Known before the design

From section 7 of the phone access spec, prototyped 2026-11-05 with voxl
patched to capture one iTerm2 window by window id with an optional crop; the
prototype's files are gone and only its table remains:

- Only the iTerm2 window: yes, and another window covering it does not show.
- One pane: yes, cropped to the pane's frame from iTerm2's API.
- A background tab: no.
- Readable at 390 points wide: the pane crop yes, about 11 CSS px text; the
  whole window about 6.
- Cost while streaming: 41% of a core for the window, 21% for a pane.
- Bitrate: 826 kbit/s for the window, 342 kbit/s for a pane.
- A locked Mac keeps streaming through a 30 s lock.
- The iTerm2 window repaints 46 to 60 times a second even when nothing
  changes, likely its status bar's CPU graph, and voxl encoded every frame.

The prototype recorded no pixel sizes. This design and the spike assume a
pane of 800 by 500 points at 2x (1600 by 1000 pixels) and a window of 1512 by
945 points at 2x (3024 by 1890 pixels), a full-width window on a 14-inch
Retina display (assumed, section 8).

Measured on 2026-12-04 by the spike's generator (section 8; the spike's
`results/encode-60fps-simulator-run1.log`), with VideoToolbox's hardware
H.264 encoder at 60 fps, from drawn text, no
capture, on a second Mac (an Apple M4, 10 cores), driven from the Mac that
wrote this draft: three text seeds (`SEED=1` to `3`) for each
of the nine streams, each run uncapped and again under `DataRateLimits`,
54 streams in all, with ranges over the seeds, with the spike's first,
16-block frame marker. Its one-minute load average was 2.6 at the start,
and every stream held real time (10.0 to 10.1 s of wall time for 10 s of
video). Three more generations of seed 1 that afternoon, with the 36-block
marker of section 8, made the streams the Simulator rounds of section 8
played; they repeat the bitrates to the byte from one generation to the
next, and give the encode times below.

- **The hardware encoder takes at most 4096 pixels on either side.** The
  generator's probe made a session at 3024 by 1890, 4096 by 2304, 1000 by
  4096 and 4096 by 4096, and the encoder refused one at 4098 by 2304, 5120
  by 1000, 5120 by 2880 and 1000 by 4098 (status -12903; the heights in a
  later run at 30 fps, below). A pane wider or taller than 2048 points on a
  2x display cannot be encoded at its own pixels (decision 4).
- The encoder runs in `VTEncoderXPCService`, a process of its own, not in
  the process that calls it. The generator's own CPU outside drawing was
  1.6% to 7.8% of a core over the 54 streams; the service's CPU was not
  logged. The hardware encode is not what cost section 7's 41% of a core;
  the cost was elsewhere in the prototype (capture, colour conversion, the
  page), which the lost files no longer show (inferred).
- From submit to output, a stream's median frame took 5.4 to 5.7 ms at 1180
  by 738, 8.9 to 10.4 ms at 1600 by 1000, and 42.6 to 43.1 ms at 3024 by
  1890 over the three seeds; the three later generations of seed 1 gave
  2.9 to 5.7 ms, 5.1 to 10.4 ms and 14.5 to 43.6 ms. The time moves with
  the host between runs more than with the stream. At 3024 by 1890 it can
  be longer than a 60 fps frame, though every window stream gave all 600
  frames back within its 10 s, so the encoder works on more than one frame at
  once (inferred from the timing).
- **Idle holds the target over 10 s, not over each second.** An idle pane
  sent 341 to 349 kbit/s against 342, the pane scaled to 1180 by 738 286
  to 317, and an idle window 827 to 829 against 826. Second by second, an
  idle pane ranged from 40 to 997 kbit, the scaled pane from 31 to 880 and
  the window from 85 to 2,526. The top seconds hold a keyframe (the first
  frame's, and the one forced at frame 300); the bottom ones, 31 to 86
  kbit, are the 32-pixel strip alone once the still text is sharp (with the
  16-block marker; the 36-block one settles at 60 to 117), which is what an
  idle pane costs when settled; in between, the encoder spends its budget
  sharpening a picture that does not change.
- Text scrolling 20 lines a second overshoots: 382 to 390 kbit/s for a pane
  (12% to 14% over), 442 to 443 for the scaled pane (about 30%), and 1,050
  to 1,073 for the window (27% to 30%).
- A screen of new text every frame does not hold the target at all: 6.6 to
  6.7 Mbit/s for a pane (about 19 times its target), 4.4 to 4.5 for the
  scaled pane (13 times) and 13.5 to 13.6 for the window (16 times), every
  second about alike, since `AverageBitRate` alone is a long-run average.
  The highest single second was 13,997 kbit, a window flood.
- **A hard limit does not hold it either.** With `DataRateLimits` at twice
  the target over one second (`RATE_LIMIT_FACTOR=2`), the flood ran 4.6
  times over the limit for a pane (3,143 to 3,171 kbit/s against 684), 4.0
  times for the window (6,541 to 6,593 against 1,652) and 2.7 times for the
  scaled pane (1,838 to 1,858 against 684), every second about alike, and
  the encoder dropped no frame in any of the 27 capped streams. The idle and
  scrolling streams stayed under the limit over 10 s (210 to 399 kbit/s for
  the panes, 753 to 882 for the window), but not every second: a second
  that held a keyframe reached up to 697 kbit against a pane's 684, and
  1,898 against the window's 1,652. The limit halved the first keyframe
  (22 KB for a pane, 44 KB for the window).
- A keyframe of a text screen is 28 to 29 KB at the first frame of the
  scaled pane, 43 to 44 KB for a pane and 78 to 81 KB for the window. A
  keyframe forced 5 s into a still picture is larger, since the rate
  control had sharpened it by then: 91 to 119 KB for an idle pane, 66 to
  102 KB for the scaled one and 182 to 239 KB for an idle window; into
  scrolling text, 40 to 54 KB for a pane and 200 to 213 KB for the window.
  At 60 fps the largest is 254,380 bytes, a keyframe forced into an idle
  window in a later generation of seed 1; at 30 fps it is larger (below).
- The generator sleeps to each frame's due time but does not hold real time
  where drawing and encoding take longer than a frame: in an earlier run on
  the second Mac, loaded far past its cores by other jobs, window streams
  took longer than their 10 s of video (that run's log was not kept), so
  the encoder's rate control saw a slower stream than a capture would give.
- The profile is High (100); the level the encoder picks is 3.2 at 1180 by
  738, 4.2 at 1600 by 1000 and 5.2 at 3024 by 1890 and 60 fps.
- **At 30 fps, the cap of decision 2**, measured the same way later the
  same day (the spike's `results/encode-30fps.log`: `FPS=30`, seeds 1 to 3,
  uncapped, and seed 1 again under
  `DataRateLimits` at twice the target; the 36-block marker; one-minute
  load average 16.0 at the start and 7.4 at the end; every stream 10.0 s of
  wall time): an idle pane sent 344 to 358 kbit/s, the scaled pane 286 to
  291 and an idle window 762 to 772; scrolling text 386 to 400 for a pane
  (13% to 17% over), 358 to 359 for the scaled pane (5%) and 941 to 951 for
  the window (14% to 15%). A flood ran at about half its 60 fps rate: 3.39
  to 3.41 Mbit/s for a pane (about 10 times its target), 2.27 to 2.30 for
  the scaled pane (6.6 to 6.7 times) and 6.84 to 6.88 for the window (8.3
  times). Under `DataRateLimits` at twice the target it still ran over the
  limit: 1,617 kbit/s against 684 for a pane (2.4 times), 960 for the scaled
  pane (1.4 times) and 3,328 against 1,652 for the window (2.0 times). A
  keyframe forced into a still picture was larger than at 60 fps: up to
  141,259 bytes for a pane, 102,792 for the scaled pane and 303,315 for a
  window, the largest of any run. The levels were 3.1, 4.0 and 5.1, and a
  stream's median encode, over all 36 streams, 3.0 to 6.0 ms, 5.0 to
  10.7 ms and 14.2 to 30.4 ms.
- **A regular keyframe, at 30 fps**, measured later again on the second
  Mac (the spike's `results/encode-keyframe-period.log`:
  `FPS=30 SECONDS=30 KEYFRAME_PERIOD=<n>`, seed 1,
  the pane and the scaled pane, uncapped, with n of 30, a keyframe at the
  start only, then 10, 5 and 2; the 36-block marker; one-minute load
  average 2.9 as the first set began, 111.5 from other jobs at the
  second, 14.6 at the third (the 5 s period), 3.9 at the fourth and 3.0 at
  the end; every stream 30.0 s of wall time). Over 30 s, in
  kbit/s, with no period, then 10, 5 and 2 s: an idle pane 252, 280, 337
  and 380; a scrolling pane 349, 352, 378 and 403; an idle scaled pane
  163, 196, 289 and 368; a scrolling scaled pane 349, 349, 349 and 354; a flood
  within 3.2% of its rate with none. A keyframe forced into an idle
  picture grows with the time the rate control has had to sharpen it: up
  to 141,259 bytes for a pane and 144,573 for the scaled pane at 5 s,
  245,603 for a pane and 144,561 for the scaled pane at 10 s, and 96,842
  and 83,941 at 2 s. On the scrolling scaled pane the regular keyframes
  were 35,020 to 39,077 bytes at 5 s and 24,674 to 33,450 at 2 s.
- **A tall pane at 1890 by 3024**, the largest portrait size of decision 4,
  in the same log (`FPS=30 SIZES=pane-tall`, seed 1, 10 s): level 5.1, as
  at 3024 by 1890; 395 kbit/s idle, 586 scrolling and 11,271 for a flood
  against 342; keyframes up to 213,864 bytes; a median encode of 30.7 ms.

## 2. Decisions

Each names the pick and the alternative it beat. Where the owner ruled, on
2026-12-04 or 2026-12-07, the decision says so.

1. **Capture with ScreenCaptureKit and encode with VideoToolbox, in a small
   helper app of our own, which holds the Screen Recording grant** (ruled
   2026-12-04). One `SCStream` per capture, and one capture per watched
   session (decision 6), its filter the one iTerm2 window
   (`SCContentFilter(desktopIndependentWindow:)`, which keeps a covering
   window out, as section 7 measured), its `sourceRect` the pane's frame,
   its output 420v pixel buffers scaled (decision 4) and handed straight to
   a `VTCompressionSession`. Beat: patching voxl again, whose page and
   listener this design would replace with the gateway's route, leaving only
   the capture and encode that the two system frameworks give directly, and
   which would bring a third-party program into the gateway's trust;
   `CGWindowListCreateImage`, which macOS has deprecated in favour of
   ScreenCaptureKit; capture from Python in the gateway, which needs PyObjC,
   a dependency the pinned runtime does not carry; a capture child of the
   daemon, which iTerm2 starts, so the grant would go to iTerm2 and every
   process run in any iTerm2 terminal could record the screen without
   asking; and a child of the gateway, whose grant would name the gateway's
   Python runtime, so any script that runtime runs might record the screen,
   and each new pinned runtime would need a new grant (both inferred from how
   the grant is attributed; section 6, item 3). Decision 13 states the risk
   the helper app brings.
   The daemon, which holds the iTerm2 connection, says what to capture: for
   each video the gateway opens a streaming lease on `daemon.sock`,
   `GET /video-target` with the session id, the watching phone's name and
   its pairing's id, on which the daemon sends one JSON line when the lease
   opens, whenever the target changes, and after every `changing` (below)
   even when the target is the same: the window (iTerm2's window id, its
   frame, and its title where one can be read), the session's tab
   (iTerm2's tab id), the session's frame in the window's points from its
   top left, title bar included, and whether its tab is selected.
   **The daemon builds that frame only for the layout section 6, item 1
   measured** (ruled 2026-12-07), a window with its tab bar at the top:
   `Session.frame` within its split, plus the split's offset, plus 38
   points down for the title and tab bar, which on the owner's Mac captured
   exactly the pane (section 6, item 1). Any other layout, a tab bar at the
   bottom or the left, no tab bar, or native full screen, is refused until
   section 6, item 16 measures it: in place of the target line the daemon
   sends `{"stopped": "window layout not supported"}` and ends the lease,
   which the gateway answers as it does the helper's `stopped` (decision
   13), with 503 at a `POST /video` and 1011 once the video plays, and
   the app shows "This iTerm2 window's layout can't be shown on the phone
   yet. Show its tab bar at the top and take it out of full screen, then
   tap Watch again." (the cause proposed; the line ruled 2026-12-07). How
   the daemon tells the measured layout from the others is proposed and
   part of item 16. Its hierarchy gives the window's frame and each
   session's, so it can refuse a window whose width differs from the tab's
   content width (the largest x + w among the tab's sessions, each placed
   by its split's offset), as a tab bar at the left would make it
   (inferred), and one whose height less the tab's content height (the
   largest y + h) is other than 38 points, as no tab bar would (inferred).
   Those sizes do not say where the extra height sits, so a tab bar at the
   bottom of the same height passes them, and what native full screen
   gives was not measured. A tab bar at the bottom of the same height is
   left to item 16, which must find a signal that reliably tells it from
   one at the top before the build ships (ruled 2026-12-07); item 16 also
   finds what native full screen gives. The gateway hands the window and the
   frame to the helper (decision 13), which never talks to iTerm2. None of
   this is built, and it rests on parts that are not built either
   (section 9).
   - **Watch selects the tab** (ruled 2026-12-04). A tab that is not
     selected has no pixels (section 7 of the phone access spec). When the
     daemon opens a target lease for a session whose tab is not selected, it
     selects that tab with `Tab.async_activate(order_window_front=False)`
     before its first line: the tab comes forward in its window, the window
     does not come in front of other apps, and the tab's active pane does
     not change (read in `iterm2` 2.14, not run; section 7 checks it on the
     owner's Mac). It does this only when a lease opens, so a phone's
     **Watch** selects the tab once; if the owner then selects another tab,
     the video pauses (section 4) until the tab is selected again, by the
     owner at the Mac or by the phone's **Watch**.
     Beat: saying "select this tab on the Mac" and waiting, which leaves a
     phone away from the Mac unable to watch; and `Session.async_activate`,
     the panel's `focus`, which also brings the window in front and makes
     the pane the active one.
   - **One tab a window across phones** (ruled 2026-12-04). Before it
     selects anything, the daemon refuses a lease for a session in a window
     where an open target lease of another pairing watches a session in
     another tab that is selected, with 409 `another phone watches a tab in
     this window`, which the gateway gives as its answer to `POST /video`;
     the first phone keeps its picture. The check runs in one step of the
     daemon's loop against its own open leases and the tabs its last
     hierarchy marks selected, so two **Watch**es cannot both pass it. The
     daemon marks a tab selected in that record in the step that selects it
     for a lease, before any notification or poll reports it, so the check
     for a later **Watch** counts the tab it selected (proposed; section 7
     tests it). A
     lease of the same pairing does not count, since that phone's earlier
     video ends once this one starts (decision 6). Sessions of one tab, or
     of two windows, are never refused. Beat: letting the second **Watch**
     select its tab, which sends the first phone's video to the background
     and leaves two phones taking the window from each other.
   - **A paused video releases its window** (ruled 2026-12-04). A lease
     whose tab is no longer selected, the daemon's sign of a video paused
     because the owner selected another tab (section 4), does not count in
     that check, so another phone may watch another tab of the window. If
     the owner selects the paused tab again at the Mac, its video resumes
     and the other phone's pauses in turn. While its tab is not selected
     the paused phone shows **Watch** again, also once its app returns from
     the background, and the daemon refuses a tap on it with that 409 while
     another phone's tab there stays selected. Beat: a paused lease holding the
     window, which leaves every other phone refused there for as long as a
     phone whose tab the owner has already left stays open.
   - **Where the route lives.** `Sidebar.route` answers one
     `(status, content type, body)` and cannot stream, so
     `GET /video-target` is a streaming route of `LeaseListener`, beside
     `/live`. Lease kinds live in the gateway, and the daemon never sees
     one: on the gateway's side the lease is of a new kind,
     `LeaseKind.VIDEO`, held under the phone's pairing, and `SHUTS` needs
     no new rule, since a Forget shuts every `REQUEST` lease and only the
     forgotten pairings' others, as for `/live`, and a suspension shuts
     every lease.
   - **How late the line is.** The daemon rebuilds at a layout notification
     (`LayoutChangeMonitor`, which the `iterm2` package documents as
     changes to the composition of sessions, tabs and windows, and to the
     size of a session or a window) or at its next poll (`POLL_SECONDS`,
     2 s). It hears no focus change today: `sidebar.py` runs no
     `FocusMonitor`, and the `iterm2` package's `App` subscribes to focus
     notifications only to update its own record of what has focus (read
     2026-12-04, `iterm2` 2.14). The daemon gains a `FocusMonitor` for
     `selected_tab_changed`, and at that notification sends
     `{"changing": true}` at once on the target leases of sessions in the
     window whose tab changed.
   - **A layout change pauses only the windows it changed** (ruled
     2026-12-04). The layout notification carries the whole new hierarchy
     (`list_sessions_response`: each window's id and frame, its tabs, and
     each session's frame), which the package's own `App` reads at
     `_async_handle_layout_change`; `LayoutChangeMonitor` drops it, since
     its `async_get` returns nothing (read 2026-12-04, `iterm2` 2.14, not
     run). The daemon therefore subscribes through
     `iterm2.notifications.async_subscribe_to_layout_change_notification`,
     the call `LayoutChangeMonitor` makes, and keeps each window's part of
     the last hierarchy. At each notification it sends `{"changing": true}`
     at once on the target leases whose watched session's window differs
     from its last part, or which the session has left; leases in other
     windows get nothing, and their videos and captures go on. The full
     line follows the rebuild, or, when the rebuilt window's layout is one
     this decision refuses, `{"stopped": "window layout not supported"}`
     in its place, and the gateway holds frames and keys from `changing`
     to that line or that `stopped` (section 4). One of the two always
     follows, so a video never stays paused by a change that left its pane
     where it was. A
     layout change therefore pauses the videos in the windows it touched
     until that line and costs each of their captures a keyframe; selecting
     another pane in a tab moves no rectangle and sends nothing. A change
     that neither notification reports waits for the poll, up to 2 s plus
     the rebuild, and in that gap the capture can show a pane other than the
     one keys go to. On the owner's Mac a split, closing a pane, maximising
     and restoring a pane, resizing the window and closing a window each gave
     one layout notification, 0.05 to 0.8 s after the action, whose hierarchy
     matched a `list_sessions` call made just after it; selecting a tab gave
     `FocusMonitor`'s updates; moving the window gave none, and only the poll
     saw it; dragging a divider or a tab to another window was not tried
     (section 6, item 1). Beat: `changing` on every target
     lease at any layout notification, which pauses every video and costs
     every capture a keyframe when a tab opens in another window.
   - **When the lease ends.** A target lease that ends while its video
     plays (the daemon crashed, was restarted, or was stopped by an Update,
     which a phone can start) ends the video with 1011 `the Mac's panel
     stopped`: the gateway sends the helper `stop` for the capture first
     when no other lease holds it, so the helper never captures a rectangle
     nobody keeps current. The phone can Watch again once its `/live` is
     back.
   **What iTerm2 gives is not what ScreenCaptureKit takes.** The `iterm2`
   package's `Window.window_id` is iTerm2's own string and
   `window_number` its own number, neither a `CGWindowID`, and the
   coordinate space of `Session.frame` is not documented. The target line
   therefore carries what iTerm2 gives, and the helper, the only process
   that sees ScreenCaptureKit's windows, matches it among the windows
   iTerm2 owns (decision 13 gives the rule); iTerm2's window id tells the
   helper when the session has moved to another window. On the owner's Mac
   iTerm2's window frame matched `SCWindow.frame` to the point once converted
   from Cocoa's coordinates (decision 13 says how), two windows could tie on
   frame and title, and a `sourceRect` in the window's points from its top
   left, title bar included, captured exactly the pane (section 6, item 1).
2. **Encode a frame when its scaled pixels changed, and for 1 s after the
   last change, at most 30 a second** (the cap ruled 2026-12-04; the
   compare, the settle window and the mark ruled 2026-12-07). The stream's
   `minimumFrameInterval` of 1/30 s caps delivery at 30 fps, and a frame
   whose `SCStreamFrameInfo` status is not `complete` (ScreenCaptureKit
   marks an unchanged frame `idle`) is never encoded. The helper then
   scales each complete frame (decision 4) and compares that buffer, the
   one it would encode, with the kept buffer: the last scaled frame of the
   capture's current crop, which the new buffer then replaces. A buffer
   that differs is a change, encoded and marked `changed`; so is a frame
   with no kept buffer to compare with, a capture's first and the first
   after the kept buffer is dropped (below; proposed), so a settle window
   follows the start keyframe too. For 1 s after the
   last change, counted on the frames' presentation times up to and
   including 1 s (proposed), the helper goes on
   encoding the identical frames, marked `settle`: a settle window in
   which the encoder sharpens the still picture. After it, each identical
   frame is dropped before the encoder until a frame differs. The mark is a
   byte of the helper's record (decision 13), read by the gateway's skip
   (decision 3) and never sent to a phone. H.264 needs nothing for an
   unchanged picture: the phone keeps showing the last frame.
   **A keyframe asked for is the kept buffer, encoded at once** (ruled
   2026-12-07). A join, a phone's request or a tick the gateway does not
   skip (decision 3) makes the helper encode the kept buffer with
   `ForceKeyFrame` when the `keyframe` line arrives, inside the settle
   window or past it, and on a pane still changing too: the keyframe is an
   extra unit of the last scaled frame, and the next frame is encoded as
   it would have been. Past the settle window nothing else would be encoded
   until the pane next changes. The helper drops the kept buffer at five
   events, the drops the rest of this spec points to: a `target` whose
   iTerm2 window id differs from the last, even for a window of the same
   frame and a rect of the same coordinates; a `target` whose rect
   differs; a `target` whose encoded size differs (these three ruled
   2026-12-07, as a new crop or size); a matched window that is gone and
   matched again; and `pause`, since the pane can change while its stream
   is stopped (these two proposed). A `target` that repeats the last
   window id, rect and size drops nothing. Until the first complete frame
   after a drop arrives, a keyframe asked for waits for that frame, which
   is encoded as the keyframe, so no keyframe shows a picture from before
   the drop; another asked for meanwhile adds nothing (proposed). How
   short that wait is depends on iTerm2: on the owner's Mac a still key
   window delivered a complete frame about 29 times a second (section 6,
   item 2), which makes it short there; it is not a bound.
   A change is a difference in the scaled pixels, not a
   repaint: iTerm2 repaints a still window about 29 times a second (section
   6, item 2), and a repaint that leaves the scaled pixels as they were is
   no change; that a still pane's repaints scale to equal buffers is not
   measured. What does change the
   pixels inside the crop, a blinking cursor or a status bar graph, keeps
   the pane from ever being still. What the compare costs the Mac is
   measured at the build's live check (section 6, item 12). The status
   alone does not find a still pane: on the owner's Mac, for a still key
   iTerm2 window, ScreenCaptureKit delivered a complete frame about 29 times
   a second, each counted frame with one dirty rectangle, the whole buffer
   (section 6, item 2).
   Beat: dropping a frame whose dirty rectangles all miss the crop, the
   earlier draft's third layer, which would have dropped none of the frames
   counted on the owner's Mac, each carrying a whole-buffer rect (the one
   frame before each counted interval carried a rect of zero size; section
   6, item 2); iTerm2's screen-change notifications, which report
   only the terminal's text and would tie the capture to iTerm2's screen
   stream; encoding every frame, under which a still pane costs a keyframe
   every 2 s and pulses, as judged on the owner's iPhone (section 6, item 8);
   15 fps, which would halve the Mac's work again for text; and 60 fps, which
   matches section 7's repaints; and, inside the settle window, encoding
   the next complete frame as the keyframe, with a timer at the window's end
   for the kept buffer when only `idle` frames came, which delayed a
   keyframe up to 1 s and, after a `target`, could encode the previous
   crop (ruled out 2026-12-07).
3. **Encoder settings, and a regular keyframe every 2 s** (the regular
   keyframe, its period and the still pane's skip ruled 2026-12-04; what a
   still pane is, and the bitrate, ruled 2026-12-07; the 2 s period on every
   pane, idle ones included, and the 1 Mbit/s link the waits rest on,
   ruled 2026-12-10; the settings proposed): H.264 High, hardware only
   (`RequireHardwareAcceleratedVideoEncoder`), real time, no frame reordering,
   so decode order is display order and each frame shows as it arrives;
   `AverageBitRate` 1500 kbit/s at every scaled size, portrait and
   landscape, which the owner picked from an A/B on a real pane at 342, 700
   and 1500 kbit/s judged on the iPhone (section 6, item 11, ruled
   2026-12-07). Over 30 s of text scrolling for 15 s and then still, against
   those three targets the encoder sent 279, 335 and 349 kbit/s at 1180 by
   610 (portrait), and 349, 612 and 668 at 2260 by 1170 (landscape): under
   the 700 and 1500 targets at both sizes, and at 342 under it in portrait
   and 7 kbit/s over it in landscape. The keyframe sizes this decision,
   decision 7 and Open questions 3 and 4 give were measured at the earlier
   targets and stand as measured there: 342 kbit/s for a pane, and
   826 kbit/s for the one window stream's keyframe, 303,315 bytes at 3024
   by 1890 (section 1); the waits and link speeds they give are arithmetic
   from those sizes. On the generator at 1500 kbit/s they were larger
   (section 6, item 15, measured 2026-12-10), and each place below gives the
   1500 kbit/s figure beside the earlier one, labelled with its target.
   - **When keyframes come.** At the start; at each 2 s tick of the capture's
     clock, which the gateway keeps and sends the helper as `keyframe`; at a
     change every phone of the capture needs (a new size, and the return to
     `shown` after `changing`, `background` or `hidden`); and at a phone's
     request when it joins a running capture or finds a gap in the numbers
     (decision 11), at most one a second for a capture (proposed; section 4).
     The owner ruled the 2 s period and a tick for every capture whose pane
     has changed since its last keyframe, even when no phone waits for one.
     The owner ruled separately, the same day, that the gateway skips the tick
     on a capture whose pane has not changed since its last keyframe, with no
     phone waiting for one: nobody needs it, and a still pane then costs
     nothing. A pane has changed since its last keyframe when an access unit
     strictly after that keyframe carries the helper's `changed` mark, a
     frame whose scaled pixels differed from the kept buffer (decisions 2
     and 13, ruled 2026-12-07); the keyframe's own mark is never read. The
     gateway counts only those: the settle window's `settle` units are no
     change. So with no phone waiting, a tick that falls inside the settle
     window brings the still picture's keyframe when a `changed` unit came
     strictly after the last keyframe, and is skipped when none did (a
     phone's join brought a keyframe after the last change, say), since
     that keyframe already shows the still picture; on a pane that stays
     still, either way the tick after it is skipped. With a phone waiting,
     the tick's keyframe is the kept buffer, encoded at once inside the
     settle window or past it, or, after one of decision 2's drops, the
     first complete frame after the drop (decision 2). No
     tick goes to a capture whose videos are not shown
     (`background`, `hidden`, `changing`): no unit reaches a phone then, and
     the return to `shown` brings its own keyframe.
   - **What a phone's request costs.** A join or a gap costs every phone of
     the capture a keyframe. The gateway grants at most one request a second
     for a capture, counted from the last grant (section 4), and the helper
     answers a grant with one keyframe, the kept buffer encoded at once
     (decision 2). A paired phone that asked every second would therefore
     cost each watcher one keyframe a second, on top of the ticks and the
     keyframes of capture-wide changes. After one of decision 2's drops, a
     granted keyframe waits for the first complete frame after the drop, so
     it can land less than a second before the next grant's; a grant made
     while it waits adds no keyframe of its own. With the largest
     phone-sized keyframe of
     the earlier runs at 342 kbit/s, 144,573 bytes at a 5 s period, a
     keyframe a second is 1.16 Mbit/s (arithmetic). At 1500 kbit/s the
     largest phone-sized keyframe on the generator was 159,194 bytes, at the
     2 s period, so a keyframe a second is 1.27 Mbit/s (arithmetic), and a
     phone-sized stream with a keyframe every second sent 1,297 kbit/s idle
     and 1,519 scrolling, against 765 and 1,521 at the 2 s period (section 6,
     item 15, measured). What bounds it at any size is the gateway's 1 MiB
     ceiling on a unit it forwards (decision 7), 8.39 Mbit/s at one a second
     (arithmetic). A join is rare and a gap is a bug (decision
     11), so this draft keeps the request for them (proposed, Open
     questions, 1). The gateway ignores `{"keyframe"}` from a phone it has
     marked catching up, so the app's own request never brings that phone's
     keyframe forward. A `{"screen"}` that changes the box, or **Watch**
     again, still brings one for every watcher, the first at most once a
     second per phone and the second's request at most once a second per
     capture (section 4); the app sends neither to catch up.
   - **A phone that fell behind waits for the next regular keyframe** (ruled
     2026-12-04), or for any keyframe the capture makes before it (a join, a new
     size, a return to `shown`). It never asks for one. While the pane changes,
     the tick comes anyway, so one phone's slow link costs the other phones of
     its capture nothing. On a still pane the tick that the skip would drop is
     sent for it: at most one keyframe every 2 s, never more than a tick on
     every pane would cost. The keyframe of the buffer kept on a still pane,
     given every 2 s ten times on the generator, reached 30,519 bytes
     phone-sized, about 122 kbit/s, where the idle phone-sized pane's regular
     keyframes reached 83,941 bytes, about 336 kbit/s (section 1). At the
     bounds it reached 137,628 and 143,422 bytes at 1890 by 3024, idle and
     scrolling, about 551 and 574 kbit/s, over the 342 kbit/s target, and
     82,541 and 86,261 bytes at 3024 by 1890, about 330 and 345 kbit/s, the
     second just over it. These are the largest of ten ticks, not bounds
     (section 6, item 10, from the spike's
     `phone-app/Spikes/VideoDecode/results/encoder-2026-12-06-run2.log`;
     arithmetic; Open questions, 3). At 1500 kbit/s it reached 151,316 bytes
     phone-sized, about 605 kbit/s, 178,605 and 321,816 bytes at 1890 by
     3024, idle and scrolling, about 714 and 1,287 kbit/s, and 224,063 and
     336,260 at 3024 by 1890, about 896 and 1,345 kbit/s, all under the
     1500 kbit/s target (section 6, item 15, generator; arithmetic). What a kept
     keyframe's picture looks like was not measured.
   - **Its worst wait** is the 500 ms age bound; then the longer of the
     time to the next tick and the time the socket's send buffer takes to
     drain what it held at the drop, since the buffer drains while the
     phone waits; then the time its link takes to carry the keyframe. On a
     1 Mbit/s link, with the default send buffer of 131,072 bytes (1.05 s,
     decision 7) and the largest phone-sized keyframe at 2 s, 83,941 bytes
     (0.67 s, section 1), that is 0.5 + 2 + 0.67 s, about 3.2 s, with keys
     refused throughout (decision 8); at 1500 kbit/s, with the generator's
     largest phone-sized keyframe at 2 s, 159,194 bytes (1.27 s), about
     3.8 s (section 6, item 15; arithmetic). The sum leaves out the encode: the
     tick's keyframe is the kept buffer, encoded when the `keyframe` line
     arrives, inside the settle window or past it (decision 2), and that
     encode takes time. At 30 fps a stream's median encode was 3.0 to
     6.0 ms at 1180 by 738, 30.7 ms at 1890 by 3024 and 14.2 to 30.4 ms at
     3024 by 1890 (section 1, measured), medians over whole generated
     streams and not a keyframe's own encode. Each wait here is therefore
     the arithmetic sum plus such a median, not a bound, and still about
     3.2 s phone-sized. Only after one of decision 2's drops (another
     window id, rect or size, a window matched again, or `pause`) does the
     keyframe also wait for the first complete frame after the drop, a
     wait the figures here, in section 4 and in Open questions, 4 leave
     out; on the owner's Mac a still key window delivered one about every
     1/29 s (section 6, item 2), not a bound. At the larger sizes decision 4 allows,
     the regular keyframes at 2 s were up to 196,350 bytes at 1890 by 3024
     (1.57 s on such a link) and 108,037 at 3024 by 1890 (0.86 s), so the wait
     there is about 4.1 and 3.4 s (section 6, item 10, from the spike's
     `results/encoder-2026-12-06-run2.log`; arithmetic; Open questions, 4). At
     1500 kbit/s they were up to 510,548 and 345,451 bytes (4.08 and 2.76 s),
     so about 6.6 and 5.3 s (section 6, item 15; arithmetic). A send
     buffer grown to 4,194,304 bytes takes
     33.6 s on that link before the keyframe, at any period. On the owner's
     iPhone, with the generator's scrolling phone-sized stream at
     1500 kbit/s, which sent 1,619 kbit/s, the measured worst wait was 3.6 to
     6.7 s on a link throttled to 1000 kbit/s and 8.3 to 16.3 s at 500, the
     send buffer reaching 361,144 to 634,120 bytes (section 6, item 9); the
     sums above stay arithmetic. Decision 3 keeps working its waits on a
     1 Mbit/s link (ruled 2026-12-10; Open questions, 9).
   - **What the period costs**, measured at 30 fps over 30 s, seed 1, one
     run per period (section 1), in kbit/s with no period, at 5 s and at
     2 s: a scrolling pane scaled to a phone 349, 349 and 354; a scrolling
     1600 by 1000 pane 349, 378 and 403; an idle 1600 by 1000 pane 252, 337
     and 380; and an idle phone-sized pane 163, 289 and 368 (an idle
     stream's only change is a 32-pixel strip). Against no period the 2 s
     period costs 5, 54, 128 and 205 kbit/s; against 5 s, 5, 25, 43 and 79,
     which is 1.4% to 27% more. At 2 s the four ran 3.5% to 17.8% over the
     342 kbit/s target; at 5 s, from 15.5% under it to 10.5% over. Where
     the rate held, on the scrolling phone-sized pane, the encoder paid in
     keyframe size instead: its regular keyframes were 24,674 to 33,450
     bytes at 2 s against 35,020 to 39,077 at 5 s, and the owner judges
     what that does to the text on the phone (section 6, item 8). At
     1500 kbit/s, on the generator, the same four sent 1,521, 1,453, 1,219
     and 765 kbit/s at 2 s against 1,522, 1,352, 688 and 398 at 5 s (no run
     without a period), and the scrolling phone-sized pane's regular
     keyframes were 76,309 to 87,091 bytes at 2 s against 84,116 to 88,872
     at 5 s (section 6, item 15). A flood
     moved by at most 3.2% at any period.
   No encoder setting is relied on to hold a flood of new text: at 30 fps
   `AverageBitRate` alone let a pane's run 6.6 to 10 times over its target, and
   the tall pane's 33 times (11,271 kbit/s against 342), and `DataRateLimits` at
   twice the target still let it run 1.4 times over the limit at 1180 by 738,
   2.4 times at 1600 by 1000 and 7.8 times at 1890 by 3024 (5,360 kbit/s
   against 684; section 1; section 6, item 6). What bounds a flood for a slow
   phone is the gateway's age bound (decision 7): the phone's link, not the
   encoder, decides how much of it goes. Of the settings tried on the
   generator, none held a flood near the target: `DataRateLimits` at 1.5 and
   1.25 times the target sent what twice did, with nearly every slice at QP 51,
   H.264's highest, and a frame rate lowered to 15 fps for a whole stream cut
   the rate in proportion, so under a limit of 1.5 times the target the
   phone-sized flood averaged 506 kbit/s, under its 513 kbit/s limit and 1.48
   times the target, though its first and sixth seconds carried 743 and
   546 kbit (section 6, item 6, from the spike's
   `results/encoder-2026-12-06.log` and `-run2.log`). A frame rate lowered
   only while frames are large, and any other setting, was not tried (Open
   questions, 5). Beat: no period, with the gateway forcing a keyframe for each phone
   that fell behind, under which a slow phone asks again as each keyframe drains
   and every phone of the capture pays for it (ruled out 2026-12-04); a tick
   only while a phone waits, which costs nothing while every phone keeps up but
   lets one phone's link decide when every watcher of the capture pays for a
   keyframe (ruled out 2026-12-04 with the period for a pane that changes; the
   skip, ruled separately, keeps it for a still pane, where that cost is at most
   a keyframe every 2 s, above); a 5 s period (ruled out 2026-12-04, and on idle panes again 2026-12-10), which
   costs 5 to 79 kbit/s less, but whose keyframes, up to 144,573 bytes
   phone-sized against 83,941, need 2.31 Mbit/s rather than 1.34 to arrive
   within the age bound, so a link between the two can fall behind at a regular
   keyframe at 5 s that it carries in time at 2 s, and whose worst wait on a
   1 Mbit/s link is about 6.7 s (0.5 + 5 + 1.16 s), 7.2 and 7.9 s at the larger
   sizes (with the keyframes forced 5 s into a 10 s stream, 213,864 bytes at
   1890 by 3024 and 303,315 at 3024 by 1890 in a window stream at its
   826 kbit/s target, section 1), and at 1500 kbit/s, on the generator,
   whose keyframes idle were no larger than the 2 s period's (159,185 bytes
   phone-sized against 159,194, both needing 2.55 Mbit/s) but scrolling were
   up to 88,872 phone-sized against 87,091 and 300,244 at 1600 by 1000
   against 216,502 (4.80 Mbit/s rather than 3.46), and whose wait is about
   6.8 s phone-sized and 7.9 s at 1600 by 1000 (section 6, item 15; Open
   questions, 9); a 10 s period, which costs less again (the idle phone-sized pane
   172 kbit/s less than at 2 s) but leaves a phone that fell behind waiting
   about 11.7 s on that link (0.5 + 10 + 1.16 s, its largest phone-sized
   keyframe 144,561 bytes), 11.8 s at 1500 kbit/s (159,171 bytes); a tick on every pane every 2 s, still or not (ruled
   out 2026-12-04 with the skip), which costs a still pane a keyframe of its
   kept buffer every 2 s for nobody, up to 30,519 bytes phone-sized in ten
   ticks, about 122 kbit/s, and about 551 to 574 kbit/s at 1890 by 3024
   (section 6, item 10, from the spike's `results/encoder-2026-12-06-run2.log`),
   and at 1500 kbit/s up to 151,316 bytes, about 605 kbit/s, and 714 to
   1,287 kbit/s at 1890 by 3024 (section 6, item 15);
   and `DataRateLimits` as the bound, which the
   measurement does not support.
4. **The Mac scales the pane to fit the encoder and the phone's screen; the
   phone zooms the decoded picture** (ruled 2026-12-04). A capture of a pane
   `W` by `H` pixels is encoded at `W·s` by `H·s`, rounded down to
   even numbers (4:2:0 needs them), where `s` is the least of 1,
   `Bw`/`W`, `Bh`/`H`, `Lw`/`W` and `Lh`/`H`.
   - **The box** `Bw` by `Bh` is the largest width and the largest
     height among the screens of the phones watching the capture, each
     phone's screen in pixels as it is held, which it sends in `POST
     /video` and again after each rotation (decision 5), each side a whole
     number from 320 to 4096 (proposed: a smaller box would scale a pane
     past reading, and the floor keeps `s` above zero). A phone that
     starts or stops watching, or turns, can change the box; a changed size
     starts a new compression session with a keyframe (section 4).
   - **The bound** `Lw` by `Lh` is 3024 by 1890 for a pane at least as
     wide as it is tall, the size the spike decoded at 60 fps, and 1890 by
     3024 for a taller one, the builder's, which the Simulator confirmed by
     counts only, with no timings (section 8), and which the iPhone
     confirms before the build (section 6, item 10). Two
     phones, one held upright and one on its side, make a square box as
     large as their long sides, so the box alone would let a large pane
     through at sizes the decoder was never run at. The bound keeps every
     encode size within 3024 by 1890 or 1890 by 3024, which the spike
     decoded on the Simulator, the first at 60 fps and the second at 30 fps
     (section 8), and within level 5.1 at 30 fps, which the encoder chose at
     both (section 1). It is also under the hardware encoder's 4096 pixels on
     either side (section 1), so no size reaches that limit, and no pane is
     refused for its size.
   The picture is never scaled up. The spike's `pane-phone` stream, a 1600
   by 1000 pane scaled to 1180 by 738, is a portrait-sized case (section
   8). The cost of this choice: scaling
   blurs the Mac's 2x text before the phone can zoom in, and zooming to 1:1
   shows the scaled pixels, not the Mac's. Beat: the pane's own pixels with
   the phone zooming, which sends and decodes pixels a phone screen cannot
   show at fit-width; refusing a pane over 4096 pixels, which leaves a large
   pane unwatchable; a size per phone, which would need a capture per phone
   (decision 6); 4096 on either side as the only bound, which admits sizes
   to 4096 by 4096, beyond the 36,864 blocks of 16 pixels a frame that the
   H.264 standard's level table allows levels 5.1 and 5.2 (read, not run),
   and beyond anything the spike decoded; and
   3024 by 1890 whatever the pane's shape, which scales a pane taller than
   1890 pixels on a phone held upright further than its screen needs.
   **Panes only** (ruled 2026-12-04): a video always shows one pane, never
   the whole window. Beat: the whole window as well, which section 7 found
   unreadable on a phone at about 6 px text, as the spike's Simulator
   screenshot did (section 8).
5. **Two routes on the panel port, on the terminal's model** (decision 8 of
   the phone access spec). `POST /video` with `{"session_id": "<id>",
   "screen": [w, h]}` creates a video with a 128-bit id bound to the
   caller's pairing and answers `{"id": "<video id>"}`; the session must be
   a row of the last frame the gateway relayed to that phone, the same rule
   as a terminal's pane, and `screen` two whole numbers from 320 to 4096
   (decision 4). Its data flows only over `/video/<id>/ws` on the panel
   port, from the same pairing's certificate.
   - From the Mac, a binary message is an 8-byte big-endian sequence
     number, then one access unit in Annex B, with the SPS and PPS before
     each keyframe. The helper numbers a capture's access units from 0, one
     more for each, and never reuses a number; the gateway passes the number
     through unchanged, whatever it drops, so a phone that joins a shared
     capture starts at a keyframe past 0 (decision 11 reads the gaps). A
     text message is one JSON object: `{"shown": true}` once the pane is
     on screen; `{"shown": false, "why": "<why>"}` with `background` while its
     tab is not selected (no pixels), `hidden` while the window's stream is
     suspended (as for a minimised window; decision 13 and section 4), or
     `changing` from a layout or focus change until the target line after it
     (decision 1);
     `{"size": [w, h]}` before the first keyframe of a new size;
     `{"catching_up": <n>}` when the gateway has dropped this phone's
     units, `n` the sequence number of the first unit it dropped, after
     which its next binary message is a keyframe (decision 7); and
     `{"refused": "<reason>", "n": [<numbers>]}` for keys messages the
     gateway did not type (decision 8). While the last `shown` said false,
     the gateway relays no access unit at all (section 4).
   - From the phone, a text message is one JSON object:
     `{"keyframe": true}`; `{"keys": "<text>", "n": <number>}` with at
     most 1024 characters, `n` rising by one from 1 for each keys message
     of the socket; or `{"screen": [w, h]}` after a rotation, applied at
     most once a second per phone, a later one in the same second replacing
     the one waiting, since each change of the box can start a new
     compression session and a keyframe for every watcher. Anything
     else, a binary message included, closes the socket with 1008 `bad
     message`. The phone-to-Mac frame limit is the shared parser's 64 KiB
     (`LIVE_FRAME_LIMIT`).
   - The Mac closes the socket with 1000 and `exited` when the session
     closes, or `replaced` when the same phone taps **Watch** again
     (decision 6); with 1008 and `video is off on the Mac`, `typing
     backlog` or `bad message`; and with 1011 and the cause when capture
     fails (`screen recording not allowed`, `window not found`,
     `window ambiguous`, `rect outside window`, `window layout not
     supported`, `frame too large`, `capture stopped`, `the Mac's panel
     stopped`; section 4).
   - `POST /video` answers 403 while Video is off or Screen Recording is
     not granted (decision 10), 409 `another phone watches a tab in this
     window` (decision 1), and 503 `too many videos on the Mac` (decision
     6) or with the helper's cause (decision 13) or the daemon's
     `window layout not supported` (decision 1).
   - A video nobody attaches to within 30 s is ended, as a terminal is.
   Video keeps a WebSocket of its own beside `/live` on the panel port and
   its TLS (ruled 2026-12-04; the phone access spec's Setup says so).
   Beat: carrying video on the `/live` socket, which would put megabits
   behind the panel's frames on one TCP stream; and a third port, which
   needs a second TLS policy and a new row in every listener's caps.
6. **One capture per session, shared by every phone watching it, and more
   than one session at a time** (ruled 2026-12-04), except another tab of a
   window whose selected tab another phone watches (decision 1). A capture
   belongs to a session, not to a phone: a
   second phone that watches a session the Mac already captures joins that
   capture, gets a keyframe it asks for, and from then on the same access
   units. The encode size is the one decision 4 gives for all its
   watchers. Each phone keeps its own queue, drop and keys (decisions 7
   and 8). A capture stops within 1 s of its last video going.
   **At most four captures on a Mac and one video a phone** (ruled
   2026-12-04). At section 7's 21% of a core for a pane, four captures
   would take 84%; a **Watch** that would start a fifth answers 503 `too
   many videos on the Mac`. A second `POST /video` from a phone that holds
   a video closes the first with 1000 `replaced` once the second's target
   lease has sent its first line; a second that is refused leaves the
   first playing. A video holds a slot of its pairing beside its `/live`
   and four terminals (the phone access spec's per-pairing limit names
   it), so it never takes one of the 16 not-yet-admitted slots. A capture
   paused because the owner selected another tab still holds its slot
   among the four, though no longer its window (decision 1).
   Beat: a capture per phone, which captures and encodes one window once
   for each phone; one video in all, which leaves a second phone unable to
   watch another session; no cap, which lets phones load the Mac past a
   core; and more than one video a phone, which a phone's screen shows one at a
   time.
7. **A slow phone loses frames by age, and a byte cap guards only memory**
   (ruled 2026-12-04). The gateway keeps one queue of access units for each
   phone, each unit stamped when the gateway reads it from the helper, and
   hands them to the phone's socket in order. A unit that has waited in
   that queue longer than 500 ms is dropped with every unit behind it. The
   gateway queues `{"catching_up": <n>}` for that phone, `n` the number of
   the first unit dropped, and then relays it nothing until the capture's
   next keyframe, the regular one at the latest (decision 3), which it does
   not ask for and ignores the phone's own `{"keyframe"}` for, so the
   phone never decodes a P-frame whose reference it lost, and one phone's
   link adds no keyframe to a changing capture (ruled 2026-12-04;
   decision 3 bounds what it adds to a still one). With the numbers:
   - **The age bound, 500 ms**, is the ruling's figure. It counts time in
     the gateway's queue only. Bytes the operating system has taken into
     the socket's send buffer wait outside it: on the Mac that wrote this
     draft the default send buffer (`net.inet.tcp.sendspace`) is 131,072
     bytes and buffers grow up to `net.inet.tcp.autosndbufmax`, 4,194,304
     bytes (`sysctl`, 2026-12-04), which at 342 kbit/s, the pane's earlier
     target (decision 3), are 3.1 s
     and 98 s. On macOS `send()` takes bytes up to the send buffer whatever
     `TCP_NOTSENT_LOWAT` says, and only `select()` and kqueue honour the
     mark, so a writer that writes and then drains, as the gateway's
     `written()` does, lets unsent bytes leave its queue past the mark
     (section 6, item 9). On the owner's iPhone, over a link throttled to
     1000 or 500 kbit/s, no unit waited in the queue much past 500 ms while
     the median unit decoded 1.2 to 5.4 s after its record (section 6,
     item 9).
   - **The writer, and the bytes in flight** (ruled 2026-12-10). The
     gateway takes a unit from a phone's queue only when that phone's
     socket is writable, with `TCP_NOTSENT_LOWAT` set, so the bytes not yet
     sent wait in the queue, where the age bound counts them; this draft
     proposes the spike's mark, 16,384 bytes. On the owner's iPhone
     that writer held the fewest unsent bytes and the lowest median on every
     throttled link and the lowest worst wait at 1000 kbit/s, but not at
     500, and the lowest p99 on none (section 6, item 9). What it leaves outside the bound is the bytes sent and not yet
     acknowledged, 279,280 to 515,344 bytes on those links, 2.3 to 7.7 s at
     the rate each run carried (arithmetic), so before the build a spike
     measures a cap on them, a small `SO_SNDBUF` or the gateway pacing on
     what the phone acknowledges (ruled 2026-12-10; Open questions, 10).
     Measured on one Mac standing in for the phone (section 6, item 9),
     this draft proposes the pacing: the gateway takes a unit only while
     the bytes of the units the phone has not yet acknowledged are under
     131,072, one unit over that going out alone, for the rate and the
     units it relays. A 32 KB `SO_SNDBUF` had a lower p99 but delivered 60
     to 62% of the rate at 1000 kbit/s, a 32 KB budget relayed keyframes
     alone, and a `SO_SNDBUF` of the budget's size was not measured (not
     ruled; Open questions, 10).
     Beat: write then drain, under which the mark held no unsent bytes back
     on loopback (on the iPhone it lowered their peak, one run each) and
     unsent bytes reached 172,784 to 345,602 bytes on the iPhone; and the
     gated writer with no cap, whose p99 was the lowest on no throttled link
     and whose worst wait at 500 kbit/s was over write then drain's.
   - **The memory guard, 2 MiB a phone.** The highest rate measured in any
     one second, at either frame rate, is 13,997 kbit (a window flood at
     60 fps, section 1), so
     500 ms of it is 874,812 bytes, and one unit can be up to 1 MiB (below);
     2 MiB (2,097,152 bytes) holds both. A queue that reaches it drops as at
     the age bound.
   - **A unit over 1 MiB ends the capture's videos** with 1011 `frame too
     large`. The largest measured is 303,315 bytes, a window's keyframe at
     826 kbit/s (section 1). At 1500 kbit/s the largest on the generator is
     563,740 bytes, a keyframe forced 5 s into an idle 1890 by 3024 pane, 54%
     of the ceiling (section 6, item 15; Open questions, 9).
   - **What a slow link sees.** A keyframe is sent whole once queued, but
     units that queue behind it age while it goes. A phone-sized keyframe
     was up to 83,941 bytes at the 2 s period (section 1), which needs
     1.34 Mbit/s to arrive within 500 ms; on a slower link each regular
     keyframe can put the phone behind again, so it shows one picture per
     regular keyframe, every 2 s, each current when it left the Mac, and
     refuses keys between them (decision 8). At the bounds the largest
     regular keyframes at 2 s were 196,350 bytes at 1890 by 3024 and 108,037
     at 3024 by 1890, which need 3.14 and 1.73 Mbit/s (section 6, item 10,
     from the spike's `results/encoder-2026-12-06-run2.log`; arithmetic; Open
     questions, 4). At a 5 s period that took
     2.31 Mbit/s (144,573 bytes), one reason for the 2 s period (decision
     3). At 1500 kbit/s, on the generator, a phone-sized keyframe was up to
     159,194 bytes at 2 s and 159,185 at 5 s, both needing 2.55 Mbit/s; a
     1600 by 1000 pane's, the size a landscape phone's box takes whole, up to
     279,878 bytes idle at 2 s (4.48 Mbit/s), and scrolling 216,502 at 2 s
     against 300,244 at 5 s (3.46 and 4.80 Mbit/s); and at the bounds
     510,548 and 345,451 bytes at 2 s, needing 8.17 and 5.53 Mbit/s (section
     6, item 15; arithmetic; Open questions, 9). On the owner's iPhone,
     behind the scrolling phone-sized stream at 1500 kbit/s, the units aged
     outside the queue: under write then drain the unsent bytes peaked at
     172,784 to 345,602 while the queue held at most 189,708, and under the
     gated writer the unsent bytes fell to 73,573 to 106,264 while the bytes
     in flight rose (section 6, item 9).
   - **How soon the phone hears.** `{"catching_up"}` goes to the head of
     the emptied queue, so it is the next thing the socket takes; bytes the
     send buffer already holds go before it, 131,072 bytes by default and
     up to 4,194,304 as the buffer grows (above), so on a slow link it
     arrives seconds late: on the owner's iPhone 176 ms to 3.4 s after the
     queue took it at 1000 kbit/s, and up to 11.6 s at 500 (section 6,
     item 9).
     The app marks the picture "catching up" when it arrives (decision 11).
     Beat: no message, which leaves the picture frozen with no sign until a
     key is refused.
   This drop is also the only bound on a flood of new text (decision 3): a
   phone on a fast link gets what the encoder sends, and a slow one what its
   link drains. Beat: a byte bound of 512 KiB on the socket's unsent bytes,
   which is 12.3 s of a pane at 342 kbit/s and 5.1 s of a window at
   826 kbit/s, so it bounded the Mac's memory but not how late the picture
   was; queueing, which holds seconds of video for a phone on a weak link
   and shows them late; and dropping single P-frames, which breaks every
   frame after them until a keyframe.
8. **Typing goes through a route of its own, which types into a remote pane
   as into a local one** (the remote pane ruled 2026-12-04). The gateway
   forwards each batch of keys as a lease request `POST /video-keys` with
   `{"session_id", "text"}` on `daemon.sock`. The daemon types it through
   `type_keys`, which is
   iTerm2's `async_send_text` with the lease's admission before each
   stroke and a 50 ms pause after each (`pause=0.05`), and `keystrokes`,
   which sends a trailing Enter on its own. `type_keys` stays the only
   place the daemon types: it takes whether the remote pane rule
   (`typing_refusal`) applies as an argument, and only this route turns
   it off. `/video-keys` is answered only on a gateway lease, the gateway
   sends it only from a video socket, it is not among the routes a phone's
   request may reach (`ROUTES` in `phone.py`), and the local listener
   refuses it to the page. Video keys do not go through Reply's
   `prompt_refusal_in`: they are a terminal's raw input, as the panel's
   `send` is.
   **Risk, as ruled.** `typing_refusal` holds a remote pane to one answer
   key because "a line, or any other key, could be run by a shell there or
   end what runs in it" (`sidebar_rules.py`). Video typing lifts that for
   the watched session: whoever holds a paired phone can type any line into
   a remote pane. What differs from the panel's `send` is that the phone
   sees the pane as it types, and keys are refused whenever the picture is
   not current (below).
   Beat, for the remote pane: the remote pane rule kept for video, one
   answer key, which leaves a phone watching an agent on another host
   unable to type the line it asks for; and no typing into a remote pane
   at all, which makes video watch-only for those sessions. Beat, for the
   route: the panel's `send` verb through `/action`, which the remote pane
   rule limits to one answer key and which a phone's panel can send as
   well, so the rule could not be lifted for video alone; and a flag in the
   `/action` body, which a phone's own `/action` could carry.
   **Keys are refused while the picture is not current** (ruled
   2026-12-04). When the gateway is about to forward a batch, it refuses
   the batch if the video's last `shown` is false (`background`,
   `hidden`, `changing`), or if the phone is waiting for the regular
   keyframe after a drop (decision 7; ruled 2026-12-04 with the rest), and
   sends `{"refused": "<reason>", "n": [...]}`
   with the numbers of the batch's keys messages; the reasons are `the tab
   is in the background on the Mac`, `the window is hidden on the Mac`,
   `the pane is changing on the Mac` and `the video is catching up`. The
   app puts the refused messages' text back in its composer, in order, and
   shows the reason. A refused key-bar press (an arrow, Enter, ^C) has no
   composer text: the app shows the reason and does not send it again,
   since the same key later would act on another picture. The app also
   sends no keys while its own picture is not current (the app in the
   background, the video view hidden, or catching up after a gap or a
   `{"catching_up"}`), and keeps them in the composer. Keys a forward
   has already started to type when the state changes are typed. Beat:
   typing through, which types against a picture of another pane or an old
   one; holding keys until the picture returns, which types them after
   the owner has stopped looking at what they were for; and typing through
   while a phone catches up, which types at a picture up to about 3.2 s
   old on a 1 Mbit/s link, and older on a slower link or behind a grown
   send buffer (decision 3).
   **Keys wait as batches.** Each forward costs at least 50 ms, so a key
   held at 30 repeats a second would outrun one forward per message. While a
   forward runs, the messages that arrive join one waiting batch, in order:
   a batch takes messages until it holds 1024 characters or a message that
   ends with Enter, since `keystrokes` treats only a final Enter as the
   Enter key and one joined in the middle would become a pasted line break.
   At most 16 batches wait; a 17th closes the socket with 1008 `typing
   backlog`. A held arrow then costs one forward per 50 ms whatever its
   rate. Each Enter closes its batch, so a repeated Enter is never joined:
   the daemon types about 20 a second, and Enter repeated at 30 a second
   reaches the 17th batch in under 2 s and closes the socket. The app's key
   bar therefore sends one Enter per press and does not repeat it while
   held; only a hardware keyboard's repeat can reach that bound. Forwards
   for one video go one at a time, in order. Each takes one of the phone's
   `PHONE_FORWARD_LIMIT` (8) places while it runs, as any forwarded
   request does, so a video holds at most one; while all 8 are taken, its
   next batch waits for a place. The app's key bar is the terminal's (Esc,
   ^C, Tab, Shift-Tab, arrows, Enter, next window).
   **Order within one video holds already.** `_forward` in
   `phone_ports.py` holds the forward's lease until the daemon has ended
   what it ran under it, so a gateway that starts the next forward only
   after the previous lease has ended keeps one video's keys in order.
   **Across sources it does not.** The 50 ms pause after each stroke lets
   keys from another source (a second phone watching the same session, or
   the Mac's panel) land between one message's text and its Enter (read in
   the code on 2026-12-04, not run). The daemon change for that case: a
   FIFO lock per session around `type_keys`'s strokes, which keeps arrival
   order between sources. The Mac's panel has the same gap today for two
   quick sends to one session.
   Beat: `tmux send-keys`, which reaches no session outside tmux, the case
   video adds; synthesised key events (`CGEventPost`), which need the
   Accessibility permission and type into whatever is frontmost on the Mac,
   not the pane; and keys over a second socket, which splits one viewer's
   state over two connections.
9. **Revocation, Off and the rest close the video as a phone socket**
   (proposed, from the phone access spec's section 2 and section 10). The
   video socket is a phone connection of its pairing, so Forget closes it
   in step (3) and shuts the leases its typing holds; a suspension, Off,
   Reset and the gateway's stop close every video; an address that goes
   closes the videos that arrived on it, as it does `/live` and terminals.
   A Forget of another phone leaves this phone's video open, but stops a
   keys forward it has under way: a Forget shuts every `REQUEST` lease,
   whichever pairing holds it (`SHUTS` in `phone_pairing.py`), and the
   daemon's per-stroke check then stops typing between two strokes (section
   5).
   The gateway stops a capture within 1 s of its last video going. The
   helper runs while **Video** is on, with no capture while no phone
   watches; turning Video off, Off, and the gateway's stop close its link,
   and it exits when its link ends. A `{"keys"}` message that arrives after the
   revocation is marked never reaches the daemon, and a stroke the daemon
   has not sent when the lease shuts is never sent (the existing per-stroke
   check).
10. **A switch of its own, and a mark on the watched card** (the phone
    access spec's Setup: "it stays a separate, later switch"; the mark ruled
    2026-12-04). Under Mobile access, **Video**, off by default, saved as
    `phone_video`; a phone's `/settings` save that names it gets 403, as
    `phone_access` does. While it is off, `POST /video` answers 403
    `video is off on the Mac` and the helper does not run. Turning it on
    starts the helper on the Mac, which asks macOS for Screen Recording
    (`CGRequestScreenCaptureAccess`) when it does not hold it, so the
    prompt appears to the owner at the Mac; a gateway that starts with Video
    on starts it too. The helper reports its grant when it connects and
    again when it changes, read once a second
    (`CGPreflightScreenCaptureAccess`). Whether macOS reports a grant made
    in System Settings to a running app without a relaunch is measured
    (section 6, item 3); if it does not, the row's button relaunches the
    helper once the owner has granted it. Turning it off while videos play
    closes every video socket with 1008 `video is off on the Mac` and
    stops their captures within 1 s, as Off does (decision 9); keys not yet
    typed are dropped. The gateway learns `phone_video` as it learns
    `phone_access`: it reads both from the settings file at its start, at
    each `/hello` and when the daemon says `switch` on the presence
    connection, which a save that changes `phone_video` says as one that
    changes `phone_access` does today; a file that cannot say reads as
    off. The `/settings` check that answers a phone 403 for
    `phone_access` and `phone_networks` names `phone_video` too. The
    switch gates the gateway, not the helper app: decision 13 says what a
    process that drives the helper directly can do.
    The row shows Screen Recording's state for the helper: granted, not
    granted (with a button that opens the System Settings pane), or not yet
    asked. The app's card menu gains **Watch**, shown while the frame says
    video is on.
    **The mark.** While a phone watches a session, the session's card
    carries an eye glyph (Phosphor's `eye`, from the set the page already
    uses) and the phone's name as a chip in the card's facts line, in the
    facts line's grey; two phones read `2 phones`, with their names in
    the chip's tooltip. It shows only while the session is watched and adds
    no row to the card. The daemon knows it from the open target leases,
    each of which names its phone (decision 1). Beat: macOS's recording
    indicator alone, which says that something records but not which
    session or which phone; and a row on the card, which the panel keeps
    for what the owner acts on.
11. **The app gives the compressed frames to an
    `AVSampleBufferDisplayLayer`, which decodes and shows them, and finds a
    lost frame by its number** (proposed; on the Simulator, section 8). Each
    access unit becomes a sample buffer under the format its last keyframe's
    SPS and PPS describe, enqueued at once (`DisplayImmediately`), so the
    picture is always the latest frame and no clock is kept. **Loss is read
    from the sequence numbers, not from the decoder.** On the Simulator a
    withheld P-frame gave no decoder error at all: VideoToolbox reported
    `noErr` for every later frame while 51 to 110 of them showed a
    corrupt frame marker, and the display layer showed as many corrupt
    pictures without entering its failed state (section 8). The app therefore
    checks each binary message's number: one more than the last is decoded;
    a keyframe is decoded whatever its number, since it needs no earlier
    frame (the first message of a phone that joins a shared capture is
    one); any other number is a gap. On a gap the app stops enqueueing,
    keeps the last good picture under a "catching up" mark, holds its keys
    (decision 8), sends `{"keyframe": true}` and decodes again from the
    next keyframe; the gateway holds that request until its once-a-second
    window ends rather than dropping it, except from a phone it has marked
    catching up, which waits for the next keyframe anyway (decision 7,
    section 4). TCP loses nothing, and the
    gateway resumes a phone only at a keyframe after a drop or a return to
    `shown` (decision 7, section 4), so a gap is a bug in the gateway or
    the helper; the rule keeps it a pause rather than a wrong picture. The
    layer's failed state is the second trigger: the app flushes the layer
    and asks for a keyframe. A `{"catching_up"}` is not a gap: the app
    puts up the same mark and holds its keys, but asks for nothing, since
    the gateway sends the next regular keyframe (decisions 3 and 7); the
    mark goes when that keyframe is decoded. The view opens at fit-width,
    zooms by pinch up to 1:1 pixels and pans with one finger, and a double
    tap toggles fit-width and 1:1; this is the phone's zoom of ruling 5
    (decision 4).
    Beat: a `VTDecompressionSession` whose decoded frames the app
    enqueues, which the spike measured on the Simulator at about the layer's
    CPU or more (section 8) and whose per-frame status turned out to report
    nothing for a lost reference, so it adds a session and its format checks
    and detects nothing the numbering does not; the gateway's
    drop-then-keyframe alone, which is correct only while the gateway and
    the helper have no bug; and a Metal view, which draws what the layer
    already draws.
12. **Background and foreground.** iOS suspends the app's sockets in the
    background, and the `LAContext` is invalidated there (decision 10 of
    the phone access spec). Going to the background closes the video
    socket; coming back opens a new one, whose first frame is a keyframe.
    Beat: keeping the socket and reading it late, which shows a frozen
    picture until a keyframe.
13. **The helper's link to the gateway** (proposed, for the helper app of
    decision 1).
    - **Transport.** The helper app is not the gateway's child: the gateway
      starts it through LaunchServices (`open -g` on its bundle) when
      **Video** turns on or a `POST /video` finds it gone, and it connects
      to a Unix socket the gateway listens on in its own folder (mode
      0700). The gateway checks the peer with `getpeereid` (the owner's
      uid) and `LOCAL_PEERPID` (a process running the helper's bundle);
      the helper checks its peer the same way, against the gateway's pinned
      runtime. The helper opens no other socket and listens nowhere.
    - **Risk, not accepted.** No check either end can make proves the peer.
      Any process of the owner's can, at any time and not only while the
      gateway is down, unlink the socket's path in the 0700 folder and bind
      its own there, and it can run the same runtime; it can also start the
      helper itself, as the gateway does. The **Video** switch lives in a
      settings file any process of the owner's can write, so it gates none
      of this, and the helper holds the grant whether the switch is on or
      off. What still holds is the window check of this decision: such a
      process can make the helper capture iTerm2's windows, any of them,
      but no other app's and not the whole screen, and macOS's recording
      indicator shows every capture the helper makes. The gap is narrowed
      and visible, not closed.
    - **Gateway to helper:** one JSON object per line, at most 4 KiB. A
      capture has a 128-bit id the gateway makes and never reuses.
      `{"op": "start", "capture": "<id>", "window": {"id": "<iTerm2's>",
      "frame": [x, y, w, h], "title": "<title>"}, "rect": [x, y, w, h],
      "size": [w, h], "fps": 30, "bitrate": 1500000, "paused": false}`,
      the window as the daemon's target line gives it (decision 1), its
      frame iTerm2's, in Cocoa's coordinates (below), the helper matching
      it to a `CGWindowID`, `size` the encode size of
      decision 4, and `paused` true when the last target line said the tab
      is not selected, in which case the helper makes the compression
      session, starts no `SCStream`, and reports `started`;
      `{"op": "target", "capture", "window", "rect", "size"}` when the
      target line or the encode size changes; `{"op": "keyframe",
      "capture"}`, for a regular tick (decision 3), a capture-wide change
      or a phone's request; `{"op": "pause", "capture"}` and `{"op": "resume",
      "capture"}`; `{"op": "stop", "capture"}`. The gateway sends
      `pause` when the target line says the tab is not selected, and
      `resume` when it says selected again; a paused capture's
      `SCStream` is stopped and its compression session kept, so it costs
      no capture, and `resume` starts the stream again with a keyframe, its
      first complete frame, since `pause` drops the kept buffer (decision 2,
      proposed). A
      hidden window is the helper's own report, read from its stream's frame
      status (ruled 2026-12-07): a frame whose `SCStreamFrameInfo` status is
      `suspended` makes it report `shown` false with `hidden`, and the next
      `complete` frame `shown` true, at which the gateway asks for a keyframe
      (section 4). It keeps that stream running so it sees the window return,
      and reports each change of status, so a stream that goes from
      `suspended` to `complete` and back shows the video for those frames
      and hides it again: through Mission Control and a move to another
      Space the owner's Mac gave 11 complete frames between two suspensions
      (section 4; section 6, item 5). A capture started, or resumed after
      `pause`, on a minimised window got one `suspended` frame and then none
      until the window showed (section 6, item 14).
      On the owner's Mac `SCWindow.isOnScreen` read true through Mission
      Control and a move to another Space and back while the stream was
      suspended, and reading `SCShareableContent` once a second for it cost
      the helper 6.6% of a core (section 6, items 4 and 5); the helper makes
      no such read. A display asleep without a lock was not measured. The
      gateway relays no access unit for a video while it is not shown, for any
      cause, so a frame the helper sends between a change and `pause` never
      reaches a phone.
    - **Helper to gateway:** records, each a 4-byte big-endian length, a
      1-byte type and the body. Type 1 is an access unit: the capture id
      (16 bytes), the sequence number (8 bytes), a keyframe flag (1 byte),
      a change mark (1 byte), then the Annex B bytes. The mark is 1,
      `changed`, when the unit's scaled pixels differed from the kept
      buffer, and 0, `settle`, when they did not: an identical frame inside
      the 1 s settle window (decision 2, ruled 2026-12-07). A keyframe of the
      kept buffer carries 0, since its pixels are the kept buffer's
      (proposed), and a capture's first unit and the first after the kept
      buffer is dropped carry 1, since there was nothing to compare them with
      (decision 2, proposed); the gateway's skip reads the marks of the units
      strictly after a keyframe, never the keyframe's own (decision 3). Any
      other value is a fault (below, proposed). The
      gateway passes neither flag to a phone (decision 5). Type 2 is an
      event, one JSON object:
      `{"grant": "granted"}`, `"denied"` or `"not asked"` on connecting
      and at each change; `{"capture", "shown": true}` or `false` with its
      `why`; `{"capture", "size": [w, h]}`; `{"capture", "started":
      true}` once its `SCStream` has started, or once its compression
      session is made for a paused start; `{"capture", "stopped":
      "<cause>"}`. The gateway answers `POST /video` when the helper
      reports `started` for its capture (at once for a capture already
      running), or with 503 and the cause at `stopped` or after 5 s
      without either; while the helper's grant is not `granted`, it
      answers 403 `screen recording not allowed` without starting a
      capture.
    - **Ids that cross.** A record and a `stop` can pass each other in the
      link: the helper writes an access unit for a capture the gateway has
      just stopped, or ends a capture itself (`window not found`) while a
      line for it is on its way. Each side keeps the ids of every capture it
      has ended, for the life of the link, and reads and drops a record or
      a line for one of them. A line over 4 KiB, a line that does not parse,
      an unknown op, or a capture id the helper never saw started makes the
      helper stop every capture, write the fault on stderr and exit; a
      record of an unknown type, a length over 16 MiB, an access unit whose
      change mark is neither 0 nor 1 (proposed), or a capture id the
      gateway never started makes the gateway close the link. Either way
      every video ends with 1011 `capture stopped` (section 4). An access
      unit over 1 MiB is a frame no phone is sent: the gateway reads past
      it, sends `stop` for that capture, and ends that capture's videos
      alone with 1011 `frame too large` (decision 7).
    - **The window check.** On `start` the helper matches the window only
      among the `SCShareableContent` windows whose
      `owningApplication.bundleIdentifier` is `com.googlecode.iterm2`, and
      refuses a rect outside the matched window's bounds with `stopped`
      `rect outside window` (proposed), so a bug in the gateway or the
      daemon cannot point it at another app's window.
      - **By frame first.** The line's frame is iTerm2's, in Cocoa's
        coordinates: points from the bottom left of the main display, y
        rising. `SCWindow.frame` is in global points from the top left of
        the main display, y falling. The helper converts the line's frame
        before it compares (proposed): x, width and height stay, and y
        becomes H - (y + h), H the main display's height in points
        (`CGDisplayBounds(CGMainDisplayID())`), read at each match. On the
        owner's Mac the two frames then matched to the point: iTerm2's y of
        2789 and height of 1410, under a main display 1169 points high, gave
        the `SCWindow`'s y of -3030 (section 6, item 1). The daemon sends the
        frame as iTerm2 gives it, since the helper is the process that holds
        ScreenCaptureKit's windows and the displays they are on. The helper
        keeps the iTerm2 windows whose frame equals the converted one. One
        window: matched. None: `stopped` with `window not found`.
      - **The title breaks a tie, where it can.** The `iterm2` package's
        `Window` has a title setter and no getter (`iterm2` 2.14, read
        2026-12-04), but iTerm2's `window:title` variable gives the title
        ScreenCaptureKit lists: on the owner's Mac, while a loop set a
        new title every 0.2 s, `SCWindow.title` showed iTerm2's title values
        a median of 0.13 to 0.14 s after iTerm2 answered with them and 0.5 s
        at most, and 552 of the 553 window titles iTerm2 answered appeared
        (section 6, item 1), so the line carries it. An
        agent rewrites its session's title while it works, so a title read
        at the line can differ from the one ScreenCaptureKit lists a moment
        later; the frame moves only when the window does. Among windows of
        equal frame the helper keeps those whose title equals the line's. The
        daemon sends at most the title's first 512 bytes of UTF-8, cut
        before a code point that would not fit, and the helper compares that
        prefix the same way, so a title of any length fits the 4 KiB line.
        One left: matched. None, more than one, or no title in the line:
        `stopped` with `window ambiguous`, and nothing picks one of them. Such
        a tie stays refused (ruled 2026-12-07): on the owner's Mac two zoomed
        windows of one profile read the same frame and the same title, and two
        windows in native full screen, each in its own Space, the same frame
        (section 6, item 1). Decision 1 refuses a window in native full
        screen before the helper matches anything (ruled 2026-12-07; how the
        daemon tells one is section 6, item 16), so the zoomed pair is the
        tie that reaches the helper. At a `start` the gateway answers `POST /video`
        with 503 `window ambiguous`; at a later match the video ends with 1011
        `window ambiguous` (section 4). On either the app shows "Two iTerm2
        windows on the Mac look alike. Un-zoom one of them or give one a
        different title, then tap Watch again."
      - **Matched once, again only for another window** (ruled 2026-12-07).
        The helper keeps the matched `CGWindowID` while the line's iTerm2
        window id stays the same, whatever the frame does, so neither a title
        that changes later nor a move of the window matches again. A `target`
        with another window id matches again under the same rules: the session
        moved to another window, even one of the same frame. A matched window
        that is gone (iTerm2 quit, or the window closed) is matched again too,
        and when none matches the capture ends with `window not found`
        (section 4). Each match again drops the kept buffer (decision 2). A
        move needs no match: it reaches the daemon only at the
        2 s poll, and `sourceRect` is in the window's own points (section 6,
        item 1). On the owner's Mac the capture went on through a move by
        script and a drag by hand, its crop following the window (section 6,
        item 13).
        Beat: matching again on a new frame, as the earlier draft did, which
        refuses a window iTerm2's id says is the same one when another
        window ties with it at the new frame and the titles cannot break the
        tie, as when both read alike or an agent has rewritten the title
        since the line (section 6, item 1).
      How often a title changes in the half second before a match, and how
      often windows that tie are open while a phone watches, was not
      measured.
    - **How it ships** (ruled 2026-12-04): signed with a Developer ID and
      notarized, in each release. `release.sh` gains one step, the helper
      app, between the public tree's index and its `write-tree` (a design
      statement; `release.sh` is not changed here): it builds the helper
      with `xcodebuild` in Release, signs it with the Developer ID
      Application identity and the hardened runtime, sends a zip of it to
      `xcrun notarytool submit --wait`, staples the ticket (`xcrun stapler
      staple`), checks it with `codesign --verify --strict` and `spctl
      --assess --type execute`, zips the stapled app again, and adds that
      zip to that index. The signed
      release commit then carries the helper's bytes, and the panel's
      Update, which takes only signed commits, takes them with it. A step
      that fails exits before the commit, and `take_back` undoes the bump
      as for any other failure. `install.sh` unpacks the zip into the
      install. One signing identity keeps the designated requirement the
      grant is attached to from one release to the next (section 6, item
      3). Beat: building it at install with the Xcode command-line tools,
      which every Mac would need and whose ad hoc signature changes with
      each build, so macOS would ask for the grant again; and a download
      from the release page, which the Update does not make and whose
      bytes the signed commit would have to name anyway.
    - **Risk, not accepted.** Whoever holds the Developer ID key can sign a
      helper that meets the designated requirement macOS ties the grant
      to, so macOS takes it for the same app: it inherits the Screen
      Recording grant, and nothing makes it keep this decision's window
      check. The owner decides where the key and the notary credentials
      live, and who holds them, at the helper's build (Open questions, 2).
      Beat: settling custody in this draft, with the key and the notary
      credentials on the Mac that runs `release.sh`, as an earlier round
      proposed.
    Beat: XPC, which needs both ends in Swift or Objective-C; and a pipe to
    a child of the gateway, which proves its peer by construction but makes
    the grant the gateway's runtime's (decision 1).

## 3. The authorization matrix, new rows

For the panel port, beside the phone access spec's matrix:

| Port | Route | Client certificate | Notes |
|---|---|---|---|
| panel | `POST /video` | a live pairing's | `Content-Type: application/json`; the session is a row of the last frame relayed to this phone; `screen` two whole numbers from 320 to 4096; 403 while Video is off or Screen Recording is not granted; 409 while another phone watches another tab of the session's window and that tab is selected; one per pairing; at most four captures on the Mac, each shared by the phones watching its session |
| panel | `WS /video/<id>/ws` | the video's pairing | |

`daemon.sock` gains two routes, each answered only on a gateway lease:
`GET /video-target` (decision 1), a streaming route of `LeaseListener`,
and `POST /video-keys` (decision 8). `/video-target` takes the pairing's
id the gateway names, for the tab check of decision 1, and trusts it as
it trusts the lease. The daemon cannot see a lease's
kind, so the gateway opens `/video-target` only under `LeaseKind.VIDEO`
and sends `/video-keys` only for a video socket's keys (section 9).
Neither is among the routes a phone's request may reach (`ROUTES` in
`phone.py`), no phone port lists them, and the local listener refuses both
to the page.

## 4. Failure modes, written before the code

Where a mode names a decision, the decision says how; capture below means
the one capture a session has, shared by every phone watching it
(decision 6).

- The session's tab is not selected when the phone taps **Watch**: the
  daemon selects it on the Mac as it opens the video's target lease, at the
  tab level only, so the window does not come in front of other apps and
  the tab's active pane does not change (decision 1). `POST /video` answers
  once the helper reports `started`.
- A phone taps **Watch** on a session in one tab of a window while another
  phone watches a session in another tab of that window: selecting the
  tab would push the other phone's picture into the background, so the
  daemon refuses the target lease before it selects anything, `POST
  /video` answers 409 `another phone watches a tab in this window`, and
  the other phone keeps its picture (decision 1). Another phone's paused
  video does not count: a video whose tab the owner has moved away from
  releases the window (decision 1). The same phone's own video never
  blocks it, and two phones on sessions of one tab, or of two windows,
  both watch.
- The owner selects another tab while a phone watches: the daemon's focus
  notification sends `{"changing": true}` at once, then the line that says
  the tab is not selected. The gateway sends `{"shown": false, "why":
  "background"}`, relays no access unit, pauses the capture, and refuses
  keys (`the tab is in the background on the Mac`). The app says so and
  offers **Watch** again, which selects the tab again; the owner selecting
  it again at the Mac resumes the video too, at a keyframe. Nothing selects
  it back by itself, which would fight the owner at the Mac. The paused
  video no longer holds the window (decision 1), so another phone may
  watch another tab of it meanwhile.
- A phone whose video paused comes back to it (it taps **Watch** again, or
  its app returns from the background) while another phone watches another
  tab of that window: its tab is not selected, so the phone keeps showing
  the picture's `background` state with **Watch** again, and a tap on
  **Watch** is answered 409 `another phone watches a tab in this window`
  for as long as the other phone's tab stays selected. Nothing takes the
  window from the phone that holds it.
- The owner splits the pane, closes a neighbour, or opens, closes or moves
  a tab while a phone watches: the daemon's layout notification carries
  the new hierarchy, and the daemon sends `{"changing": true}` on the
  target leases whose watched session's window it changed (decision 1).
  Until the next full target line the gateway treats those videos as not
  shown (`why` `changing`): no access unit, keys refused (`the pane is
  changing on the Mac`). That line, or a `stopped` for a layout decision 1
  refuses (below), always follows, even when the watched pane's rectangle
  did not move; at the line the helper re-crops, and the gateway resumes
  at a keyframe it asks for, which every phone of that capture needs. When
  the line names another window id, rect or size than the last, the helper
  has dropped its kept buffer (decision 2's drops), so that keyframe is
  the first complete frame after the drop and never the old picture; when
  it repeats all three, it is the kept buffer.
  Videos in windows the change did not touch go on, and
  their captures get no keyframe. A change that neither notification
  reports reaches the gateway only at the daemon's next poll (2 s, plus
  the rebuild), and in that gap the capture can show another pane while
  keys are taken. On the owner's Mac moving the window gave no
  notification, and dragging a divider or a tab to another window was not
  tried (section 6, item 1; decision 1).
- The window is minimised, or taken through Mission Control or to another
  Space: the helper reports `hidden` when the window's stream delivers a
  `suspended` frame, and shown again at its next `complete` frame
  (decision 13, ruled 2026-12-07). The gateway relays no access unit and
  refuses keys (`the window is hidden on the Mac`). When the helper reports
  the window shown again, the gateway asks for a keyframe and relays
  nothing before it, so the phone never gets a P-frame whose reference it
  was not sent. On the owner's Mac a minimised window gave one `suspended`
  frame and none until it was restored. Through Mission Control and a move
  to another Space and back, the stream was suspended at 40.6 s, delivered
  11 complete frames, and was suspended again at 43.0 s for 21.7 s
  (section 6, item 5): under the ruling the video shows again for those
  frames, after the keyframe the gateway asks for, and hides at the second
  suspension. Which states of Mission Control and the move suspended the
  stream, and which gave those frames, was not separated, and item 5
  does not record what the frames showed. A display asleep without a lock was not
  measured. A capture started or resumed on a minimised window got one
  `suspended` frame and then none until the window showed; one on a Space
  not shown was not measured (section 6, item 14).
- The watched tab is moved to another window, even one of the same frame: the
  target line carries iTerm2's window id, and a new id makes the helper match
  the window again (decision 13) and drop its kept buffer (decision 2), so
  the capture follows the session and its next keyframe shows the new
  window. A window
  moved on the screen keeps its id and its match (decision 13, ruled
  2026-12-07); on the owner's Mac its capture went on through a move by
  script and a drag by hand, the crop following the window, while a resize
  left the old `sourceRect` on part of the other pane until the new target
  line (section 6, item 13).
- The pane is resized, split or moved, or a phone with another screen size
  starts or stops watching: the size the capture is encoded at can change
  (decision 4). When it does, the gateway sends every watching phone
  `{"size"}`, and the helper makes a new compression session and starts
  with a keyframe whose SPS and PPS describe the new size; the app makes the
  sample buffers from that keyframe on under the new format. Whether the
  display layer takes a new format mid-stream without a flush was measured
  only with the spike's generated stream: on the iPhone it did, in all five
  `layerPaced` runs (section 6, item 7; Open questions, 6); if it does not,
  the app flushes the layer at a `{"size"}` message.
- The pane is more than 4096 pixels on either side: the hardware encoder
  refuses such a session (section 1), so the Mac scales the picture down
  before encoding, to at most 3024 by 1890, or 1890 by 3024 for a tall
  pane, as it scales to the phone's screen (decision 4). No pane is
  refused for its size.
- The pane closes, or the session ends: socket closed with 1000 `exited`.
- iTerm2 quits: two things follow and nothing orders them. The daemon's
  iTerm2 connection ends, and `run_daemon` exits once
  `iterm2.run_forever` returns or raises (that it does so when iTerm2
  quits is inferred, not run), which ends every target lease; and each
  captured window goes, which stops its stream in the helper. The gateway
  ends each video once, with the first cause it sees (`the Mac's panel
  stopped` or `window not found`), and ignores the second.
- The daemon stops while a video plays (a crash, a restart, or an Update
  started from the phone): every target lease ends. The gateway sends the
  helper `stop` for each capture, then closes each video with 1011 `the
  Mac's panel stopped`, so the helper never keeps capturing a rectangle
  nobody keeps current (decision 1). Nothing reopens a video: the phone can
  Watch again once its `/live` is back.
- A `stop` crosses a record in the helper's link: the helper wrote an
  access unit or an event for a capture the gateway has just stopped, or the
  helper ended a capture itself (`window not found`) while a line for it
  was on its way. Each side keeps every capture id it has ended for the
  life of the link, ids are never reused, and a record or line for an ended
  id is read and dropped. Only an id the side never saw started is a bug
  (decision 13).
- The helper reads a line it cannot use (over 4 KiB, not JSON, an unknown
  op, or a capture id it never saw started): it stops every capture and
  exits, and every video ends with 1011 `capture stopped`.
- The gateway reads a record it cannot use (an unknown type, a length over
  16 MiB, an access unit whose change mark is neither 0 nor 1, or a
  capture id it never started): it closes the helper's link,
  and every video ends with 1011 `capture stopped`.
- An access unit over 1 MiB: the gateway reads past it, sends the helper
  `stop` for that capture, and ends that capture's videos alone with 1011
  `frame too large` (decision 7).
- Two iTerm2 windows share the target's frame (two zoomed windows, each
  with its tab bar at the top; two in native full screen never reach the
  helper, since decision 1 refuses their layout first, though how the
  daemon tells native full screen is section 6, item 16): the helper breaks
  the tie by the line's title,
  iTerm2's `window:title` (section 6, item 1); when the titles tie too, or
  the line has none, it picks neither (decision 13). At a `start` the
  gateway answers `POST /video` with 503 `window ambiguous`; at a later
  match (a `target` with another window id, or a matched window gone) the
  video ends with 1011 `window ambiguous`. On either the app shows this
  line (ruled 2026-12-07): "Two iTerm2 windows on the Mac look alike.
  Un-zoom one of them or give one a different title, then tap Watch
  again."
- Screen Recording not granted: the helper says so when it connects, and
  `POST /video` answers 403 `screen recording not allowed` at once.
  Revoked while streaming: the stream stops with an error, every video ends
  with 1011 `screen recording not allowed`, and the row shows the state.
- The grant was never asked for: turning **Video** on starts the helper on
  the Mac, which asks for the permission there (decision 10), so macOS's
  prompt appears to the owner at the Mac and never in answer to a phone.
- macOS asks again, after a period, whether the helper may keep recording
  the screen (reported for macOS 15; unmeasured here, section 6, item 3):
  until the owner answers on the Mac, capture fails as above.
- The helper crashes, or its link to the gateway ends: the gateway ends
  every video with 1011 `capture stopped`, and starts the helper again on
  the next `POST /video`, never in a loop: a helper that ends again before
  it reports `started` answers that `POST` with 503 and the cause.
- Another process of the owner's binds the helper's socket path, or starts
  the helper and drives it: it can have iTerm2's windows recorded, though no
  other app's and not the whole screen. macOS's recording indicator shows
  the capture, and nothing prevents it; this is the risk decision 13
  states.
- The helper is told to capture a window it cannot match among iTerm2's
  windows: it refuses (decision 13) with `window not found`. At a `start`
  the gateway answers `POST /video` with 503 `window not found`, as for a
  tie. At a later match (a `target` with another window id, or a matched
  window gone) one window that fits keeps the capture going, a tie ends
  the video with 1011 `window ambiguous` (above), and only no window that
  fits ends it with 1011 `window not found`.
- The helper is told a rect outside the matched window's bounds, at a
  `start` or in a later `target`: it refuses with `rect outside window`
  (decision 13, proposed), never `window not found`, since the window
  matched. At a `start` the gateway answers `POST /video` with 503 and
  that cause; on a playing video it ends the video with 1011 and that
  cause.
- The watched window's layout is not the one section 6, item 1 measured
  (its tab bar at the bottom or the left, no tab bar, native full screen):
  the daemon sends `{"stopped": "window layout not supported"}` in place
  of the target line and ends the lease (decision 1; the cause proposed). At a
  `POST /video` the gateway answers 503 `window layout not supported`; a
  layout change while the video plays ends it with 1011 and that cause,
  and the gateway sends the helper `stop` when no other lease holds the
  capture. The app shows "This iTerm2 window's layout can't be shown on
  the phone yet. Show its tab bar at the top and take it out of full
  screen, then tap Watch again." (ruled 2026-12-07). A tab bar at the
  bottom of the measured height is not caught until section 6, item 16
  finds a reliable signal for it, which it must before the build ships
  (ruled 2026-12-07).
- Keyframe requests arrive within a second of the last one granted for a
  capture, from one phone or more (a phone that joins, or one that found
  a gap): the gateway marks one keyframe pending and sends the helper
  `keyframe` when that second ends, so a request it takes is never lost;
  further requests while one is pending add nothing. Every phone of the
  capture gets that keyframe, at once from the kept buffer, so these
  requests cost each watcher at most one keyframe a grant, and a grant a
  second, on top of the ticks; a keyframe that waits after one of decision
  2's drops can land less than a second before the next grant's
  (decision 3). A request from a phone the gateway
  has marked catching up is ignored: that phone waits for the next
  keyframe.
- A phone marked catching up sends a `{"screen"}` that changes the
  capture's box, or taps **Watch** again: the new size or the join brings
  a keyframe for every phone of the capture, and so the catching-up phone
  its picture sooner. The app sends neither to catch up, and the gateway
  bounds each, a `{"screen"}` to once a second per phone and a join's
  request to once a second per capture (decisions 3 and 5); ignoring
  `{"keyframe"}` holds only the app's own request back.
- A keyframe is asked for while the pane is still: past the settle window
  every identical frame is dropped before the encoder, so nothing else
  would bring one. The helper encodes the kept buffer, the last scaled
  frame of the crop, as the keyframe when the `keyframe` line arrives,
  inside the settle window or past it (decision 2). Only after one of
  decision 2's drops (another window id, rect or size, a window matched
  again, or `pause`) does the keyframe wait, for the first complete frame
  after the drop.
- Video is turned off on the Mac while videos play: every video socket
  closes with 1008 `video is off on the Mac`, the captures stop within
  1 s, and keys not yet typed are dropped (decision 10).
- The phone's link is slower than the stream: an access unit that has
  waited in the gateway's queue for that phone longer than 500 ms is
  dropped with every unit queued behind it. The gateway tells that phone
  at once with `{"catching_up": <n>}`, and resumes it at the capture's next
  keyframe, the regular one at the latest (decision 3), without asking for
  one and ignoring that phone's own `{"keyframe"}` meanwhile; on a changing
  pane the other phones of the capture pay nothing for its link, and on a
  still one at most a keyframe every 2 s (decision 3). Until that keyframe
  is sent, keys from that phone are refused (`the video is catching up`),
  and the app shows its last picture marked "catching up". A link that
  cannot carry a keyframe within 500 ms, which can happen below about
  1.34 Mbit/s for a phone-sized pane at the 2 s period (decision 7), and
  below about 3.14 and 1.73 Mbit/s at the bounds, 1890 by 3024 and 3024 by
  1890 (section 6, item 10, from the spike's
  `results/encoder-2026-12-06-run2.log`; arithmetic), can show one picture per
  regular keyframe.
- A phone falls behind while the pane is still: no frame changes, so the
  encoder makes no keyframe on its own. At the next regular tick the
  gateway asks the helper for one, since a phone of the capture waits, and
  the helper encodes the kept buffer at once (decisions 2 and 3). A capture
  whose pane has not changed since its last keyframe (no unit strictly
  after it marked `changed`, decision 13), with no phone waiting, skips
  the tick and sends nothing.
- The `{"catching_up"}` message leaves the gateway's queue first, but bytes
  the operating system's send buffer already holds go before it, so on a
  slow link it can reach the phone seconds after the drop (decision 7;
  section 6, item 9). Until then the phone shows its last picture unmarked,
  and keys it sends are refused when they arrive. The keyframe that ends
  the catching up waits behind those bytes too: on a 1 Mbit/s link the
  default 131,072 bytes take 1.05 s, so the keyframe waits on them only
  when the tick comes sooner than that, and the worst wait, a full 2 s to
  the tick, does not grow; a buffer grown to 4,194,304 bytes takes 33.6 s
  whatever the period (decision 3). On the owner's iPhone over a throttled
  link the notice reached the phone up to 3.4 s after the gateway's queue
  took it at 1000 kbit/s and up to 11.6 s at 500, and the worst wait
  reached 6.7 and 16.3 s (section 6, item 9).
- A phone's queue reaches its 2 MiB memory guard before any unit in it is
  500 ms old, which no measured stream does (decision 7): the gateway drops
  the queue as at the age bound.
- A frame is lost before the phone, which only a bug in the gateway or the
  helper can do: the decoders report nothing (section 8), so the app finds
  the gap in the sequence numbers, keeps the last good picture, asks for a
  keyframe and decodes again from it (decision 11).
- Forget, Off, Reset, a suspension or the gateway stopping during a video:
  the socket closes, the capture stops within 1 s of its last video going,
  and keys not yet sent are dropped (decision 9).
- Keys sent while the video is not shown (`background`, `hidden`,
  `changing`) or while the phone is catching up (ruled): the gateway types none
  of them and answers `{"refused"}` with the reason and the numbers of the
  keys messages it refused; the app puts their text back in its composer.
  The app itself sends no keys while its own picture is not current (in the
  background, behind another view, or catching up after a gap), and keeps
  them in the composer (decision 8). Keys a forward has already started to
  type when the state changes are typed.
- Two keys messages close together: from one video, the gateway's wait
  for each forward's lease keeps them in order; from two sources (two
  phones on one session, or a phone and the Mac's panel), without the
  per-session lock of decision 8 the second's keys could land before the
  first's Enter.
- Another phone is forgotten while this phone's keys are being typed: the
  Forget shuts the forward's lease, the daemon stops between two strokes,
  and the rest of that message is dropped, never retried (section 5).
- Keys typed into a remote pane: they are typed as into a local one
  (decision 8, ruled). A line or a control key there can be run by a shell
  on that host or end what runs in it; the phone sees the pane as it types,
  and nothing refuses it.
- A key held down on the phone: its repeats join one waiting batch while a
  forward runs, so the daemon types one batch per 50 ms or so whatever the
  repeat rate (decision 8).
- A phone sends a flood of `{"keys"}` or `{"keyframe"}`: a 17th waiting
  batch closes the socket with 1008 `typing backlog`; keyframe requests
  beyond one a second collapse into the one pending.
- A phone sends something the socket does not take (a binary message, an
  unknown object, keys over 1024 characters): the socket closes with 1008
  `bad message`.
- A phone asks for a session not in its last frame, or a video id of
  another pairing: refused, as for terminals.
- A phone taps **Watch** while it has a video: once the second video's
  target lease has given its first line, the first video's socket closes
  with 1000 `replaced`, and its capture stops if no other phone watches it
  (decision 6). A **Watch** refused (409, 503) leaves the first video
  playing.
- Two phones watch one session: one capture, shared (decision 6). Each
  phone has its own queue, drop and keys; a keyframe asked for one goes to
  both; their keys reach the pane in arrival order through the per-session
  lock (decision 8).
- A **Watch** would start a capture beyond the cap: `POST /video` answers
  503 `too many videos on the Mac` (decision 6).
- The Mac is locked: section 7 measured streaming through a 30 s lock. A
  display that sleeps without a lock is untested; system sleep stops
  everything.
- A screen of new text every frame: the encoder sends several times its
  target, with or without `DataRateLimits` (section 1). A phone on a slow
  link loses frames to the age bound and catches up at the next regular
  keyframe (decision 7); one on a fast link gets the full rate until the
  text stops.
- Capture shows something the owner did not mean to send: only the one
  window is captured and cropped to the pane; another window over it does
  not show (section 7). iTerm2's own overlays inside the pane (a find bar,
  a popup) do show.

## 5. Typing, keys and the remote pane rule

`type_keys` is the only place the daemon types. It refuses typing into a
remote pane whose rule forbids it, and stops between strokes once the asker
no longer admits. The video's keys reach it through `POST /video-keys`
(decision 8), which turns the remote pane rule off for that call alone, as
ruled: every other caller keeps the rule. Strokes to one session take a
per-session lock. They do not go through `prompt_refusal_in`, which guards
Reply's `prompt` verb: video typing is a terminal's raw input, as the
panel's `send` already is, and as the text terminal's is (section 1 of the
phone access spec).

Where typing can be lost, and what the design does about each, read in the
code on 2026-12-04:

- **A refusal for a picture that is not current.** The gateway refuses a
  batch while the video is not shown or the phone is catching up
  (decision 8), and tells the phone which messages with `{"refused"}`; the
  app puts their text back in its composer. Nothing is typed, and nothing is
  lost.
- **The forward limit.** Each keys forward takes one of the phone's 8
  forward places while it runs (decision 8). A video forwards one batch at
  a time, so it never holds more than one; a phone whose 8 are taken has
  its keys wait as batches, at most 16 of them.
- **Another phone's Forget.** A Forget shuts every request lease, of every
  pairing, so a keys forward under way stops between two strokes. The
  strokes not yet typed are dropped and never retried, since a retry would
  type again the strokes that did land; nothing tells the phone, and the
  picture shows what landed.
- **Two sources.** A second phone watching the same session, or the Mac's
  panel, can interleave strokes with this video's until the daemon's
  per-session lock exists (decision 8).

## 6. Measurements before the build

1. Whether the helper can match an iTerm2 window to its `CGWindowID`, and
   the daemon find a session's rectangle in the window's points (decision
   1): the `iterm2` package's `window_id` and `window_number` are not
   `CGWindowID`s, and `Session.frame`'s coordinate space is not
   documented. The design's match: the window's frame from iTerm2's API
   against `SCWindow.frame` among the windows iTerm2 owns, a title only
   breaking a tie (decision 13). To measure: whether the two frames are in
   the same coordinates; how often two iTerm2 windows share a frame
   (maximised windows, windows in one native full-screen Space); whether
   any window variable gives the title `SCWindow.title` lists (the
   package has no title getter), and if one does, while an agent works in
   a session, how often it differs from `SCWindow.title` read 0.1 s, 1 s
   and 2 s later. With it, which changes the daemon hears at once, from
   the layout notification and `FocusMonitor`, and which only at the poll;
   and whether the hierarchy a layout notification carries matches a
   `list_sessions` call made just after it, window by window:
   selecting another tab or pane, a split, closing a pane, maximising a pane,
   dragging a divider, moving or resizing the window, and dragging the tab
   to another window. And whether `sourceRect` applies to a single-window
   filter at all, and in which coordinates: the macOS 27 SDK header says it
   does ("for independent window streams, if not set, then the entire
   window is streamed"), in points "in the display's logical coordinate
   system", which for a window could mean the display's or the window's own
   origin; Apple's documentation page reads otherwise (found in review, not
   read here). If it does not apply, the helper captures the whole window
   and crops each frame itself before the encoder. The prototype did both
   ("by window id", "the pane's frame from iTerm2's API"), and how is lost.

   **Measured on the owner's Mac, 2026-12-07**, in the capture helper's live session (`phone-app/Spikes/CaptureMeasure`, its runbook, on the branch at 7e22e8c; results git-ignored), on scratch
   windows of a scratch profile on a virtual display:
   - Coordinates: `SCWindow.frame` is in global points from the top left of
     the main display, and iTerm2's window frame is Cocoa's, from its bottom
     left. Converted with the main display's height they matched to the
     point (a zoomed window: iTerm2 y 2789, height 1410, main display 1169
     high, gives the `SCWindow`'s y of -3030).
   - Ties: two zoomed windows of one profile read the same `SCWindow.frame`,
     the same title and both on screen and active; in native full screen,
     each in its own Space, both read the display's frame and only the shown
     one read on screen. iTerm2 gives both the same frame, and no window,
     tab or session variable held the `CGWindowID`. Frame and title cannot
     break such a tie. Native full screen also adds untitled iTerm2 windows
     30 or 70 points high across the top of the display, which stay after
     the window leaves full screen.
   - Titles: `SCWindow.title` shows the window's title. With the profile's
     title set to its name alone and applications not allowed to change
     it, it is that name. Once applications may set the title, it is the
     application's title alone, without the profile's name. While a loop
     set a new title every 0.2 s for 120 s, `SCWindow.title` showed each of
     iTerm2's `window:title`, `tab:title` and `session:name` values a
     median of 0.13 to 0.14 s after iTerm2 answered with it, 0.23 s at the
     90th percentile and 0.5 s at most; of 553 window titles iTerm2
     answered, 552 appeared.
   - What the daemon hears: selecting a tab gave `FocusMonitor`'s selected
     tab and active session updates; selecting a pane only the active
     session update; a split, closing a pane, maximising a pane and
     restoring it, resizing the window and closing a window each gave one
     layout notification 0.05 to 0.8 s after the action, and each
     notification's hierarchy matched a `list_sessions` call made just
     after it, window by window. Moving the window gave no notification:
     only the 2 s poll saw the new origin, about 1.1 s later here. These
     actions were made through the iTerm2 API on the scratch windows, the
     maximise with its key; dragging a divider and dragging a tab to
     another window were not tried.
   - `sourceRect` applies to a single-window filter, in the window's
     points from its top left, title bar included: a rect at the pane's
     frame (iTerm2's `Session.frame` within its split, plus the split's
     offset and the window's 38-point title and tab bar, the tab bar at the
     top) captured exactly
     that pane, its own title bar and status bar included, at the
     display's scale (2260 by 1170 pixels for 1130 by 585 points).
2. On the owner's Mac, with Screen Recording granted to a scratch build of
   the helper: how many frames ScreenCaptureKit delivers for an iTerm2
   window that shows a still pane, with the status bar's CPU graph on and
   off; the frames' status and dirty rectangles; and whether a
   `sourceRect` that leaves the status bar out still gets a complete frame
   for each repaint outside it.

   **Measured on the owner's Mac, 2026-12-07** (same session): a still pane
   at a prompt, the cursor not blinking, 30 s each. With the window whole,
   854 complete frames with the profile's status bar on and 878 with it
   off; with a `sourceRect` that leaves the status bar out, 835 with it on
   and 496 (and 12 idle) with it off. Every complete frame counted inside
   those intervals carried one dirty rect, the whole buffer: 4520 by 2420
   pixels for the window, 2260 by 1120 for the crop. Over those intervals
   iTerm2 presented the whole window about 29 times a second while nothing
   in it changed, so the counted frames' dirty rects carried no
   information about what changed. The rects arrive as `CGRect` dictionaries (X, Y,
   Width, Height) in the buffer's pixels, not boxed in `NSValue` as
   `SCStream.h` documents, and with `sourceRect` in the cropped buffer's
   space, not the window's: a filter judging them against the pane's crop
   in window pixels found every frame a miss and encoded none. The status
   bar was switched as a whole, not its CPU graph alone, and the window
   was the key window; whether a window that is not key repaints as often
   was not measured. Each run also delivered one complete frame before
   its counted interval, with a dirty rect of zero size.
3. Which identity macOS lists under Screen Recording for the helper app
   (decision 1), whether a newer notarized release of it keeps the grant
   (one Developer ID keeps the designated requirement, decision 13),
   whether macOS 27 asks again after a period for
   an app that captures without the system picker, whether a running
   helper sees a grant made in System Settings without a relaunch
   (decision 10), and whether `LOCAL_PEERPID` names the helper's bundle as
   decision 13's check needs.

   **Measured on the owner's Mac, 2026-12-07** (same session): the helper
   never asked, so the list lacked it; the owner added it with + in System
   Settings, which raised a sheet asking to quit and reopen it. A helper
   already running, built before the window server fix below, read
   `CGPreflightScreenCaptureAccess` false for more than 100 s after the
   grant, through the sheet's "Quit & Reopen", which did not end it, and
   for about 193 s after a helper launched later read true at once. In this
   run a relaunch was needed; whether every running helper needs one was
   not measured. Two team-signed rebuilds kept the grant: one with no
   change to the code and one after a change to it (the window server fix
   of the capture helper's README). A notarized release and a prompt after
   a period were not measured. `LOCAL_PEERPID` named each end
   over a Unix socket in a 0700 folder: the listener read the helper's pid
   and its executable inside the app bundle, and the helper read the
   listener's.
4. The CPU of the whole capture path (the helper with its scale step,
   `VTEncoderXPCService` and WindowServer) for a pane, still and
   scrolling, at 30 fps, against section 7's 21%; and the cost of reading
   `SCShareableContent` once a second for `isOnScreen`.

   **Measured on the owner's Mac, 2026-12-07** (same session), 60 s
   encodes of a 1130 by 585-point pane to 1180 by 610 at about 30 fps, the
   dirty-rect filter off (item 2): the helper used 4.6 to 4.9% of a core
   with its own scale step and 3.0 to 3.2% with ScreenCaptureKit's, and
   `VTEncoderXPCService` 1.1 to 1.4%, one run each still and scrolling,
   which used about the same (ScreenCaptureKit's scaler: 1,688 frames and
   3.01% still, 1,780 and 3.16% scrolling). WindowServer's median rose from
   32% to 81% of a core across the four encodes, and to 90% in the
   `SCShareableContent` run after them, with nothing the runs explain,
   and over its baseline read +18, +9, +16 and -12 points: its share is not
   attributable at that noise, so the path's total cannot be set against
   section 7's 21%; the helper and encoder alone come to 4.4 to 6%. One
   `SCShareableContent` read a second cost the helper 6.6% of a core, a
   median of 189 ms and at most 257 ms a read, 65 ms of CPU each.
5. A minimised window, a window on another Space, a display asleep without
   a lock.

   **Measured on the owner's Mac, 2026-12-07** (same session, one 150 s
   capture with `isOnScreen` and the frame read each second): minimised,
   the window read off screen and not active, and the stream gave one
   `suspended` frame and then none for the 19 s, resuming within a second
   of the restore. Through Mission Control and a move to another Space and
   back, it read on screen throughout while `SCWindow.frame` followed the
   Mission Control thumbnail (844 by 452 points down to 169 by 91), and the
   stream was suspended twice: at 40.6 s, then 11 complete frames, then
   again at 43.0 s with no frame for 21.7 s. A window in a full-screen
   Space not shown read off screen (item 1). Which state of Mission
   Control and the move kept the window on screen was not separated. A
   display asleep was not measured (the owner's call).
6. Whether any encoder setting holds a flood of new text near its target
   (decision 3): `DataRateLimits` tighter than twice the target, a frame
   rate lowered while frames are large, and what each does to the picture.
   The generator measures it without a capture:
   `FPS=30 RATE_LIMIT_FACTOR=<n>` runs every stream at 30 fps under
   `DataRateLimits` at n times the target and prints what the encoder
   sent.
   **Measured 2026-12-06, generator part**, on the second Mac (Apple M4),
   with the spike's `measure-encoder.sh`, run twice (its
   `results/encoder-2026-12-06.log` and `results/encoder-2026-12-06-run2.log`,
   with each stream's manifest; seed 1, 10 s a stream, every stream 9.9 to
   10.0 s of wall time, one-minute load average 1.9 to 3.4; the second run
   repeated every rate, keyframe and QP of the first to the byte, and added
   the 15 fps run under a limit): none of the
   settings tried holds a flood near its target. At 30 fps with no limit the flood sent 2,287
   kbit/s at 1180 by 738, 3,403 at 1600 by 1000 and 11,271 at 1890 by 3024,
   section 1's figures again. `DataRateLimits` at twice the target cut that
   to 960, 1,617 and 5,360 kbit/s, 2.8, 4.7 and 15.7 times the 342 kbit/s
   target, and at 1.5 and 1.25 times the encoder sent the same: 960 or 958,
   1,617 and 5,360, every second about alike, with no frame dropped in any of
   the nine limited streams. The encoder had no room left: under every limit
   296 or 297 of each stream's 300 slices were at QP 51, the highest H.264
   allows, against QP 48 with no limit (slice QPs read with ffmpeg's
   `trace_headers`, printed by the second run). Below twice the target the
   limit changed little: at 1.5 times every rate, keyframe size and slice QP
   matched twice's, and at 1.25 times only the phone-sized flood moved, its
   keyframes 14,883 and 10,548 bytes against 16,730 and 11,359, its rate 958
   kbit/s against 960 and 297 of its slices at QP 51 against 296
   (`results/encoder-2026-12-06-run2.log`). At 15 fps with no limit the flood sent 1,164, 1,762
   and 5,725 kbit/s, about half its 30 fps rate, still at QP 48; under a limit
   of 1.5 times the target it sent 506, 840 and 2,717, again at QP 51 on 145
   to 147 of 150 slices; the phone-sized 506 is an average under its
   513 kbit/s limit, 1.48 times the target, with its first and sixth seconds
   at 743 and 546 kbit. A lower frame rate cuts the rate in proportion and
   leaves each frame's size alone. Holding 342 kbit/s at 1180 by 738 would
   take about 4.5 fps at QP 48, or about 10 fps under a limit at QP 51
   (extrapolated from the 15 and 30 fps runs, not run). The script saves one decoded frame per setting and
   stream as PNG beside the log, git-ignored, for the owner to judge: the
   last before the halfway keyframe showing the same page of text within one
   frame rate (index 149 at 30 fps, 53 at 15 fps). The 15 fps frames show
   other text of the same kind, since the generator draws a stream's flood
   pages after a third as many lines of text as the stream has frames, so a
   comparison across frame rates is of different text. Open: what each setting does to the picture, judged
   by eye from those frames; and a frame rate lowered only while frames are
   large, which the generator does not model (it lowers the rate for a whole
   stream).
7. On the iPhone, the spike (section 8), with
   `phone-app/Spikes/VideoDecode/run-on-device.sh <device>`; and whether
   the display layer takes a keyframe with new parameter sets mid-stream
   without a flush. The spike has that stream, `pane-switch-stream`
   (section 8), checked from its bytes (the spike's
   `results/device-streams-2026-12-06.log`), and the app records what each
   mode makes of it and states a verdict on it; only `layerPaced` answers
   the layer's half, since `layerLost`'s state after frame 300 is
   confounded by the frame it withholds at 100. **On the iPhone, 2026-12-06**
   (section 8, "Measured on the iPhone, 2026-12-06", from the spike's `results/iphone-2026-12-06-run2.json`), after a
   first run stopped on the spike's marker reader (the spike's
   `results/iphone-2026-12-06.log`), all 455 runs: without a loss
   VideoToolbox decoded all 69,000 frames with no error, dropped frame or
   wrong marker, at a median of 1.28 to 4.48 ms a frame back to back, and
   the display layer never failed or answered not ready. On
   `pane-switch-stream` all 35 runs read `clean`: `layerPaced` took the new
   parameter sets without a flush in all 5 runs, the new size first shown at
   the read after frame 300 or 301, and VideoToolbox made a new session at
   the change in every run, in 1.7 to 2.5 ms. That verdict judged where each
   size first appeared; a third run, of `pane-switch-stream` alone under a
   verdict that pairs each picture's size with its marker (section 8, from
   the spike's `results/iphone-2026-12-06-run3.json`), read `clean` in all
   35 runs: VideoToolbox decoded frame 300 at the new size every time, the
   layer showed the old size after the change only on stale reads of frame
   299 or, in `layerResync`, frame 99, and
   `layerPaced`'s reads recorded at the change (`picturesAtChange`) saw the
   layer's picture of frame 300 itself in 1 of 5 rounds, `layerLost`'s in
   none. Open: whether the app still
   flushes the layer at a `{"size"}` message (Open questions, 6), and a size
   change on a real capture.
8. Text on the phone, judged by eye once: a pane scaled on the Mac to the
   phone's screen, portrait and landscape, at fit-width and zoomed to 1:1,
   at the 2 s period, whose smaller regular keyframes may blur it more
   than a 5 s period's (decision 3).

   **Judged on the owner's iPhone, 2026-12-07** (same session): two 30 s
   encodes of the scratch pane, text scrolling for 15 s and then still,
   portrait into a 1180 by 2556 box (1180 by 610, 307 kbit/s) and landscape
   into 2556 by 1180 (2260 by 1170, the pane's own size, 401 kbit/s), played
   from their `.mp4` in the iPhone's Files app (fit-width and 1:1 not
   recorded apart): the text kinda readable, the quality bad,
   and the still half pulsing every 2 s. The still half carried a keyframe
   each 2 s, since every frame of the still pane counted as a change (item
   2), where decision 3 skips the tick for a still pane; that those
   keyframes are the pulse is inferred, not measured. The landscape stream failed `check_stream.py` on one tick 37 ms
   late against its 20 ms bound; it played.
9. How late the picture is on a slow link (decision 7): over a link
   throttled below the stream's rate, the time from the helper's record to
   the phone's decode, with and without `TCP_NOTSENT_LOWAT` on the video
   socket, and whether macOS then keeps unsent bytes in the gateway's
   queue, where the 500 ms bound sees them; how large the send buffer
   grows on such a link; and, with it, the worst wait of decision 3 for a
   phone that fell behind, against the 3.2 s it works out.

   **Measured on the owner's iPhone, 2026-12-10**, with the link latency
   spike (`phone-app/Spikes/LinkLatency`, its runbook; one 60 s run for each
   link and writer, the spike's `results/2026-12-10-<link>-<writer>.summary.json`).
   A sender on the Mac paced the generator's scrolling phone-sized stream at
   1500 kbit/s (1180 by 738, 30 fps, 10 s of it looped, a keyframe every
   2 s of 59,442 to 90,458 bytes; it sent 1,619 kbit/s) through decision 7's queue (the
   500 ms age drop, one `catching_up` notice at the head, nothing until the
   next keyframe) to the spike's app over plain TCP on the Mac's Wi-Fi, and
   the app decoded each unit with VideoToolbox and echoed when. The iPhone's
   Network Link Conditioner throttled the downlink only: no throttle, then
   1000 and 500 kbit/s, each with 0 and 50 ms of delay. Three writers on
   each link: write then `drain()`, as the gateway's `written()` does, with
   `TCP_NOTSENT_LOWAT` unset (drain-off) and at 16,384 bytes (drain-on), and
   a writer that takes the head unit from the queue only once `select()`
   says the socket is writable, its age still counting, polled every 2 ms,
   with the mark at 16,384 (gated). The mark's value and the poll are the
   spike's choices. The spike mapped the two clocks to within 3 to 35 ms; every
   unit relayed decoded with its own marker, at a median under 2 ms a unit
   on the phone. Of 1,800 units queued in each run (record to decode in ms;
   bytes):

   | Link | Writer | Median | p99 | Max | Worst wait | Relayed | Dropped | Unsent peak | In flight peak |
   | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
   | none | drain-off | 7 | 91 | 95 | - | 1,800 | 0 | 53,201 | 90,474 |
   | none | drain-on | 6 | 90 | 108 | - | 1,800 | 0 | 13,986 | 90,474 |
   | none | gated | 6 | 88 | 96 | - | 1,800 | 0 | 13,262 | 91,081 |
   | 1000, 0 ms | drain-off | 2,206 | 3,639 | 4,323 | 4,513 | 965 | 260 | 234,129 | 281,425 |
   | 1000, 0 ms | drain-on | 1,585 | 3,972 | 4,260 | 5,730 | 948 | 249 | 194,168 | 379,688 |
   | 1000, 0 ms | gated | 1,200 | 3,946 | 4,102 | 3,639 | 807 | 279 | 94,678 | 388,793 |
   | 1000, 50 ms | drain-off | 2,149 | 6,438 | 6,722 | 6,713 | 948 | 251 | 345,602 | 418,488 |
   | 1000, 50 ms | drain-on | 1,674 | 4,530 | 4,784 | 5,454 | 993 | 218 | 269,560 | 423,784 |
   | 1000, 50 ms | gated | 1,303 | 6,113 | 6,364 | 4,543 | 852 | 255 | 106,264 | 515,344 |
   | 500, 0 ms | drain-off | 3,908 | 7,260 | 7,674 | 8,305 | 281 | 446 | 209,816 | 279,280 |
   | 500, 0 ms | drain-on | 4,115 | 13,314 | 14,172 | 16,289 | 314 | 448 | 172,784 | 286,592 |
   | 500, 0 ms | gated | 2,241 | 12,222 | 12,254 | 12,317 | 195 | 473 | 82,853 | 323,712 |
   | 500, 50 ms | drain-off | 5,351 | 8,604 | 9,253 | 10,063 | 358 | 433 | 233,400 | 462,720 |
   | 500, 50 ms | drain-on | 4,460 | 14,211 | 14,359 | 15,364 | 363 | 446 | 207,872 | 382,272 |
   | 500, 50 ms | gated | 3,020 | 13,116 | 13,178 | 14,608 | 266 | 437 | 73,573 | 389,701 |

   The sender skipped the rest of the 1,800 while the phone waited for a
   keyframe. The worst wait is decision 3's, from the first dropped unit's
   queue stamp to the decode of the keyframe that resumed the phone.
   - **The queue's bound held; the picture was late anyway.** On every
     throttled link no unit waited in the queue much past 500 ms (its
     oldest peaked at 489 to 532 ms, holding at most 189,708 bytes), yet the
     median unit decoded 1.2 to 2.2 s after its record at 1000 kbit/s and
     2.2 to 5.4 s at 500, and the p99 3.6 to 6.4 s and 7.3 to 14.2 s. The
     bytes sent and not yet acknowledged peaked at 279,280 to 515,344, which
     at the rate each run relayed (424 to 985 kbit/s) is 2.3 to 7.7 s
     (arithmetic), and the send buffer grew to 361,144 to 634,120 bytes.
     Where those bytes waited, in the Wi-Fi link or the conditioner's queue
     on the phone, was not measured. The unsent figure is the bytes handed
     to the socket less those TCP reports sent, and takes TCP's count to
     include retransmissions from the header's names, not a measurement;
     each throttled run retransmitted 224,428 to 855,923 bytes.
   - **Decision 3's worst wait.** At 1000 kbit/s it reached 3.6 to 6.7 s across
     the writers, against the 3.2 s decision 3 works out at 342 kbit/s and
     3.8 s at 1500 kbit/s (arithmetic, on a 1 Mbit/s link), and 8.3 to
     16.3 s at 500 kbit/s. The stream sent more than either link carries, and
     the phone fell behind between keyframes too, not only at them (Open
     questions, 9): 10 to 18 notices a minute at 1000 kbit/s, 15 to 28 at
     500, with 218 to 279 and 433 to 473 units dropped. Of those drops, 32 of
     87 at 1000 kbit/s and 33 of 127 at 500 began at the unit just after a
     keyframe, and the rest later in the 2 s.
   - **How soon the phone heard.** A `catching_up` reached the phone 176 ms
     to 3.4 s after the queue took it at 1000 kbit/s, and 633 ms to 11.6 s
     at 500: it waits behind every byte the socket already holds
     (decision 7).
   - **The writers.** The gated writer held the fewest unsent bytes on every
     throttled link (73,573 to 106,264, against 172,784 to 345,602 under
     write then drain), had the lowest median (1,200 to 3,020 ms, against
     1,585 to 5,351), and its socket emptied 44 to 925 ms after the last
     unit, against 688 to 2,565 ms. It relayed fewer units on every
     throttled link (807 against 965 and 948 at 1000 kbit/s with no delay;
     195 against 281 and 314 at 500), and its median counts only the units
     relayed. Its bytes in flight were not fewer (323,712 to 515,344, the
     most of the three writers on three of the four links). Its worst wait
     was the lowest at 1000 kbit/s (3.6 and 4.5 s, against 4.5 to 6.7 s) and
     not at 500, where write then drain with the mark unset had the lowest
     (8.3 and 10.1 s), and its p99 was the lowest on no throttled link (at
     500 kbit/s write then drain with the mark unset had 7.3 and 8.6 s). Under write then drain the mark lowered the unsent peak
     on every link (13,986 against 53,201 bytes with no throttle; 194,168
     against 234,129 at 1000 kbit/s), where on loopback the two read alike
     (171,564 bytes, the spike's `results/loopback-2026-12-10-*.summary.json`,
     since macOS's `send()` takes bytes up to the send buffer whatever the
     mark and only `select()` and kqueue honour it); with one run each, this
     section gives no cause for the difference.
   - **How far to trust it.** One run for each link and writer, so the
     figures are those observed, not bounds; at 500 kbit/s each p99 rests on
     195 to 363 units. In two runs the sender fell behind real time, its
     latest unit queued 718 ms late at 500 kbit/s with no delay (drain-off)
     and 412 ms late at 1000 kbit/s with no delay (drain-on); in the others
     at most 182 ms. The spike is not the gateway: plain TCP and not the WebSocket,
     one phone, no keys, no keyframe requests and no 2 MiB guard. A first
     run at 1000 kbit/s with 50 ms ran with the conditioner off and the spike
     keeps it apart in `results/void/`.

   Ruled (2026-12-10): decision 7 takes the gated writer, and a spike
   measures a cap on the bytes in flight before the build (Open questions,
   10).

   The cap, measured on one Mac with no phone (2026-12-10; the spike's
   `shaped-run.sh`, `results/mac-2026-12-10-*`). The spike's sender and
   the app's `Link.swift` with its decode, built for macOS, ran over
   loopback at a 1500-byte MTU on a second Mac (M4, macOS 27.2.1), the
   sender's data shaped by a dummynet pipe, the mechanism Network Link
   Conditioner uses, with the same four throttled profiles and a
   512 KB queue. These figures come from that stand-in, not from the phone.
   Five 60 s runs a profile, all on the gated writer with the 16,384-byte
   mark: the writer alone twice (first and last), a 32 KB `SO_SNDBUF`,
   and the gateway sending only while the bytes of the units not yet echoed
   stay under a budget of 32,768 or of 131,072 bytes (one unit over the
   budget goes out alone when they are under it). Delivered is the bytes
   the phone echoed over the time from the first unit taken to the last
   echo; one run each, the writer's two runs show the spread:

   | Link | Arm | Relayed | Delivered kbit/s | p99 ms | Worst wait ms | Longest gap ms | In flight peak |
   | --- | --- | --- | --- | --- | --- | --- | --- |
   | 1000, 0 ms | gated, twice | 992, 1,021 | 947, 950 | 10,742, 11,532 | 9,597, 8,357 | 4,844, 7,718 | 950,968 |
   | 1000, 0 ms | `SO_SNDBUF` 32 KB | 326 | 586 | 965 | 2,525 | 1,702 | 32,768 |
   | 1000, 0 ms | budget 32 KB | 105 | 380 | 779 | 2,723 | 2,168 | 90,474 |
   | 1000, 0 ms | budget 128 KB | 826 | 864 | 1,802 | 2,724 | 1,532 | 211,792 |
   | 1000, 50 ms | gated, twice | 1,027, 995 | 956, 957 | 8,577, 8,690 | 8,928, 8,940 | 4,358, 4,326 | 950,968 |
   | 1000, 50 ms | `SO_SNDBUF` 32 KB | 329 | 578 | 1,011 | 2,674 | 1,901 | 32,768 |
   | 1000, 50 ms | budget 32 KB | 30 | 317 | 807 | 2,774 | 2,257 | 90,474 |
   | 1000, 50 ms | budget 128 KB | 826 | 864 | 1,852 | 2,776 | 1,532 | 213,250 |
   | 500, 0 ms | gated, twice | 362, 406 | 419, 479 | 23,431, 23,625 | 25,460, 25,321 | 16,616, 8,792 | 991,928, 1,008,312 |
   | 500, 0 ms | `SO_SNDBUF` 32 KB | 112 | 390 | 1,901 | 3,460 | 2,401 | 32,768 |
   | 500, 0 ms | budget 32 KB | 30 | 313 | 1,508 | 3,475 | 2,514 | 90,474 |
   | 500, 0 ms | budget 128 KB | 201 | 479 | 2,810 | 4,223 | 1,534 | 160,344 |
   | 500, 50 ms | gated, twice | 361, 414 | 478, 472 | 21,245, 25,014 | 20,965, 24,933 | 12,949, 16,218 | 983,736, 975,544 |
   | 500, 50 ms | `SO_SNDBUF` 32 KB | 80 | 364 | 1,934 | 3,542 | 2,533 | 32,768 |
   | 500, 50 ms | budget 32 KB | 30 | 313 | 1,555 | 3,522 | 2,514 | 90,474 |
   | 500, 50 ms | budget 128 KB | 198 | 478 | 2,852 | 4,148 | 1,525 | 151,033 |

   - **The stand-in is harsher than the phone for the uncapped writer.**
     Its bytes in flight reached 950,968 to 1,008,312, the send buffer's
     own peak, against 323,712 to 515,344 on the iPhone, and its p99 8.6 to
     25.0 s against 3.9 to 13.1 s (1.8 to 3.1 times the bytes, link by
     link), so a cap set against this table's gated
     runs looks better than it would on the phone. The three caps held their
     bytes in flight under the pipe's queue (the `SO_SNDBUF` and the 128 KB
     budget retransmitted nothing), so the queue's size did not bind them. Against
     the iPhone's own gated runs above, the 128 KB budget's p99 was 1.8 s
     against 3.9 at 1000 kbit/s, 1.9 against 6.1 with 50 ms, 2.8 against
     12.2 at 500 and 2.9 against 13.1 with 50 ms: a different machine and
     link, the same stream and profiles. The stand-in has no Wi-Fi jitter or
     loss, no radio queue, and a faster decode before the echo.
   - **A 32 KB budget relays keyframes alone.** It relayed 30 units on three
     of the four links, one every 2 s: each keyframe (59,442 to 90,458
     bytes) goes out over the budget, and the P-frames behind it age out
     before its echo returns.
   - **A 32 KB `SO_SNDBUF` had the lowest p99 and the lowest rate.** macOS
     kept the size set in every sample. Its p99, 965 to 1,934 ms, was under
     the 128 KB budget's on every link, but it delivered 60 to 62% of the
     gated writer's rate at 1000 kbit/s and relayed 326 and 329 units there
     and 112 and 80 at 500, keyframes making 54% and 80 to 86% of their
     bytes. With the socket full the gate let units into asyncio's
     transport: the sender took 47 to 232 units while earlier ones were
     still there, up to 79,012 bytes (the gated writer alone held up to
     64,748), so the bytes past the queue reached 104,389 to 111,780,
     outside the age bound.
   - **A 128 KB budget kept the rate and the gaps short.** It delivered 90
     to 91% of the gated writer's rate at 1000 kbit/s and the same rate at
     500, and no gap between decodes passed 1,534 ms. It relayed fewer
     units than the gated writer (826 against 992 to 1,027 at 1000 kbit/s;
     198 and 201 against 361 to 414 at 500); keyframes made 34% of its bytes
     at 1000 kbit/s and 64% at 500, against the gated writer's 26 to 27% and
     42 to 43%. The unechoed bytes peaked at 195,259 to 213,250, past the
     budget by up to one keyframe. No `SO_SNDBUF` of its size ran.
   - **The worst waits of the caps sit near a floor.** A drop waits for the
     next keyframe, up to 2 s, and that keyframe's time on the link, 0.72 s
     for 90,458 bytes at 1000 kbit/s and 1.45 s at 500: 2.7 and 3.4 s.
     The caps' worst waits were 2.5 to 2.8 s at 1000 kbit/s and 3.5 to
     4.2 s at 500.
   - **On a link that is not throttled** every arm relayed all 1,800 units
     at 1,620 kbit/s with a p99 of 4 to 5 ms; loopback's round trip is under
     1 ms, so no cap's window bound came into play and the rate a cap leaves
     such a link stays the arithmetic of Open questions, 10.
10. The sizes decision 4's bound allows. On the iPhone, the spike's
    `pane-tall` streams at 1890 by 3024, the builder's bound, which the
    Simulator confirmed by counts only (section 8), with their decode times,
    dropped frames and memory. With the generator, the keyframes at the 2 s
    period at 1890 by 3024 and at 3024 by 1890, at the pane's 342 kbit/s, so far
    measured only as one keyframe forced 5 s into a 10 s stream, the second only
    in a window stream at 826 kbit/s; and the keyframe of a buffer kept on a
    still pane (decision 2). They bound the worst wait and the still pane's tick
    of decision 3.
    **Measured 2026-12-06, generator part**, in both logs of item 6
    (`FPS=30 SECONDS=30 KEYFRAME_PERIOD=2`, seed 1, 342 kbit/s, every stream
    30.0 s of wall time; the two runs gave every figure alike to the byte, the
    second with ten kept-buffer keyframes against three). The regular
    keyframes at 2 s, the first frame's aside: at 1890 by 3024, 114,678 to 178,593
    bytes idle and 115,650 to 196,350 scrolling; at 3024 by 1890, 70,049 to
    105,858 idle and 71,567 to 108,037 scrolling. The phone-sized pane
    repeated section 1's figures to the byte (idle up to 83,941, scrolling
    24,674 to 33,450). At the two bounds the period ran far over the target:
    827 and 736 kbit/s for the tall pane, idle and scrolling, and 559 and 541
    for the wide one. The keyframe of the kept buffer, given every 2 s after
    the last frame, ten times, grew over the first two or three ticks and then
    stayed level, apart from one jump at the tenth tick: for the idle
    phone-sized pane 21,334, 26,189, then 30,496 bytes at every later tick, and
    scrolling 26,140, 27,880, then 27,870 seven times and 30,519 at the tenth,
    a jump the run does not explain; at 1890 by 3024, up to 137,628 idle and
    143,422 scrolling; at 3024 by 1890, up to 82,541 idle and 86,261
    scrolling. These are the largest of ten ticks, not bounds: the series stops
    at the tenth. Each was smaller than the largest regular keyframe of its
    stream, the scrolling phone-sized pane's 30,519 against 33,450 at the
    closest (the first frame's aside). What the kept keyframes look like was
    not measured: the generator keeps them out of the stream, so no frame of
    them was saved and no QP read. With these figures, decision 3's worst
    wait on a 1 Mbit/s link is 0.5 + 2 + 1.57 s, about 4.1 s, at 1890 by 3024, and 0.5 + 2 + 0.86 s,
    about 3.4 s, at 3024 by 1890, against 4.2 and 4.9 s from the keyframes
    forced 5 s into a 10 s stream (arithmetic; the encode adds its median,
    decision 3). **On the iPhone, 2026-12-06**
    (section 8, "Measured on the iPhone, 2026-12-06", from the spike's `results/iphone-2026-12-06-run2.json`), the three
    `pane-tall` streams at 1890 by 3024, 30 fps, decoded every frame with no
    error or dropped frame, and no late frame in `vtPaced`, the one mode
    that counts them, at a median of 4.42 to 4.48 ms back to back and 2.2 to
    2.3% of a core paced; a paced VideoToolbox run grew a median of 24.8 to
    25.2 MB a stream, 24.7 to 25.7 MB across the 15 runs, and a layer run at
    most 0.2 MB. The iPhone's part of this item is
    measured; the kept keyframe's picture stays unmeasured (above).
11. The bitrate (decision 3), settled before the build by an A/B on a real
    pane (ruled 2026-12-07): the same pane at 342, 700 and 1500 kbit/s,
    portrait and landscape, judged by the owner on the iPhone. Item 8's
    landscape stream kept the pane's own 2260 pixels at 401 kbit/s and was
    still judged bad in quality.

    **Measured on the owner's Mac and judged on the owner's iPhone,
    2026-12-07**, with the capture helper (ScreenCaptureKit's scaler, 30 s
    each, a keyframe every 2 s, text scrolling for 15 s and then still; the
    spike's `results/ab-<orientation>-<kbit>.mp4`, git-ignored): against
    targets of 342, 700 and 1500 kbit/s the encoder sent 279, 335 and 349
    kbit/s at 1180 by 610 (portrait) and 349, 612 and 668 at 2260 by 1170
    (landscape), so at the phone's portrait size no target drew more than
    349. The owner picked 1500 kbit/s for both (ruled 2026-12-07).
12. The CPU the frame compare of decision 2 costs the helper, for a pane still
    and scrolling at 30 fps, beside item 4's figures, which encoded every
    frame (ruled 2026-12-07). The compare is part of the helper as built, so
    it is measured at the build's live check, not before the build. Not done.
13. Whether a window capture goes on delivering the pane after the window
    moves on the screen, its match kept (decision 13): the filter names the
    window and `sourceRect` is in the window's own points, so it is
    expected to.

    **Measured on the owner's Mac, 2026-12-10**, in the capture helper's
    second live session (`phone-app/Spikes/CaptureMeasure`, its runbook's
    step 15, at bbddc983; results git-ignored), on the right pane of a split
    scratch window of 2000 by 1000 points on a virtual display, the pane
    repainting changing text, encoded for 20 s or more with
    ScreenCaptureKit's scaler and the dirty-rect filter off:
    - **A move by the script**, 300 points right and 200 down at 7.7 s, the
      size kept: `SCWindow.frame` read the new origin from the next
      once-a-second read; the frames either side were `complete` with the
      same content rect and buffer (1180 by 1134), 350 complete frames came
      after it, and the difference of two stills 6 s apart was dark but for
      the changing text and the status bar's figures. The capture went on
      and its crop followed the window. `check_stream.py` passed: 577
      frames, 178 kbit/s.
    - **A drag by hand**, about 8 s, the window's origin read at nine places
      spread over 371 by 257 points: 27 to 30 complete frames every second through the drag and one
      `idle` frame; `check_stream.py` passed, 766 frames. The gesture also
      widened the window by 200 points (iTerm2's size overlay shows in the
      stream), so its later stills carry the shift below. Two earlier
      attempts moved nothing and are void.
    - **A resize**, 200 points wider at 8 s, the origin kept: the frames went
      on `complete` with the same content rect and buffer, but the split
      moved inside the wider window, so the old `sourceRect` then showed
      about 100 points of the left pane. The crop follows the window, not
      the pane inside it; decision 1 answers a resize with a new target line
      at the layout notification iTerm2 gives for it (section 6, item 1).
      While the window resized, `SCWindow.title` read its title with
      iTerm2's size after it (`<title> — 150✕41`); the helper matches a
      window once (decision 13), so a title read later changes nothing.
14. Whether a capture started, or resumed after `pause`, on a window already
    hidden (minimised, or on a Space not shown) gets a `suspended` frame, from
    which the helper reports `hidden` (decision 13), or no frame at all.

    **Measured on the owner's Mac, 2026-12-10** (same session, the runbook's
    steps 16 and 17), the scratch window minimised and shown again by script:
    - **Started on a minimised window** (30 s, shown about 15 s in): one
      `suspended` frame, before the counted interval (`beforeStart`), then no frame while
      the window stayed minimised, `isOnScreen` false; complete frames from
      the moment it showed, with 14 `idle` frames among those of the first
      5 s or so.
    - **Resumed**: first a control with the window shown throughout, paused
      at 5.05 s, `resume` called at 10.00 s and returned at 10.26 s, and
      complete frames after it, so the same `SCStream` starts again (no
      `resume_failed`). Then paused at 5.16 s, minimised at 10.1 s, `resume`
      called at 20.53 s and returned at 20.62 s, shown at 30.0 s: one
      `suspended` frame at 20.60 s, none while the window stayed minimised,
      and complete frames from 30.18 s. No complete frame came while the
      window was hidden.
    - **On another Space**: not measured. On the virtual display, switching
      Spaces left the scratch window on screen (`isOnScreen` true, frames
      unbroken), and the owner skipped those runs. Open: a capture started or
      resumed on a window on a Space not shown.
15. Keyframes at 1500 kbit/s (decision 3): the keyframe sizes of
    decisions 3 and 7 and Open questions 3 and 4 were measured at the
    earlier targets, 342 kbit/s for a pane and 826 kbit/s for the window
    stream's 303,315 bytes (section 1), and their waits and link speeds are
    arithmetic from those sizes.

    **Measured 2026-12-10, generator part**, on the second Mac (Apple M4), with
    the spike's `measure-keyframes.sh` at 368826b5, whose generator takes
    `BITRATE` in place of each size's own target (the spike's
    `results/keyframes-2026-12-10.log`; seed 1, 30 fps, every stream 30.0 or
    10.0 s of wall time, one-minute load average 1.8 to 2.6). The same script
    with `BITRATE` unset first gave, byte for byte, every keyframe list of
    the earlier runs at the same settings, compared list by list against the
    spike's `results/encode-keyframe-period.log` and
    `results/encoder-2026-12-06-run2.log` (kept-buffer keyframes included),
    and the two forced keyframes section 1 quotes from
    `results/encode-30fps.log` (213,864 and 303,315 bytes). The new input
    changed nothing else and the encoder gave the same bytes four days
    apart. The 1 s period and the forced keyframes of the 3024 by 1890 pane
    had no earlier run to compare. Like item 10's, the figures below are the
    largest keyframes of one seed, not bounds. At 1500 kbit/s, generator
    figures, each with the rate the encoder sent:
    - Phone-sized, 1180 by 738 (the 1600 by 1000 pane scaled to a portrait
      phone's width; this and the landscape reading below are this draft's): the regular keyframes at 2 s, the first frame's aside,
      were 111,229 to 159,194 bytes idle (765 kbit/s sent) and 76,309 to
      87,091 scrolling (1,521 kbit/s), against 83,941 and 33,450 at
      342 kbit/s. The same pane unscaled, 1600 by 1000, which a landscape
      phone's box takes whole: up to 279,878 bytes idle (1,219 kbit/s) and
      216,502 scrolling (1,453).
    - At the bounds: 1890 by 3024, up to 425,506 bytes idle (1,479 kbit/s)
      and 510,548 scrolling (2,110); 3024 by 1890, up to 301,730 idle (1,510)
      and 345,451 scrolling (1,818); against 196,350 and 108,037 at 342.
    - The kept buffer's keyframe, ten ticks 2 s apart: phone-sized up to
      151,316 bytes idle and 89,973 scrolling (30,496 and 30,519 at 342);
      1600 by 1000 up to 256,828 and 241,277; 1890 by 3024 up to 178,605 and
      321,816; 3024 by 1890 up to 224,063 and 336,260. Scrolling, phone-sized
      and at 1600 by 1000, it was larger than every regular keyframe of its
      stream (89,973 bytes against 87,091; 241,277 against 216,502), which at
      342 kbit/s it never was.
    - Other periods, phone-sized: the largest regular keyframe was 159,151
      bytes at 1 s, 159,185 at 5 s and 159,171 at 10 s idle (144,573 and
      144,561 at 5 and 10 s at 342), and 82,035, 88,872 and 88,335
      scrolling. A keyframe every second sent 1,297 kbit/s idle and 1,519
      scrolling, against 765 and 1,521 at 2 s.
    - One keyframe forced 5 s into a 10 s stream: 563,740 bytes for an idle
      1890 by 3024 pane, the largest unit of any run, and 477,762 scrolling;
      352,778 and 336,666 at 3024 by 1890; and the window stream at 3024 by
      1890, 354,404 idle and 338,123 scrolling (303,315 and 224,932 at its
      826 kbit/s).

    From those sizes (arithmetic, printed by the spike's
    `keyframe_arithmetic.py` from that log): a regular keyframe at 2 s needs
    2.55 Mbit/s phone-sized to arrive within the 500 ms age bound (1.34 at
    342 kbit/s), 8.17 Mbit/s at 1890 by 3024 and 5.53 at 3024 by 1890 (3.14
    and 1.73); decision 3's worst wait on a 1 Mbit/s link is 0.5 + 2 + 1.27 s,
    about 3.8 s phone-sized (3.2), 6.6 s at 1890 by 3024 and 5.3 s at 3024 by
    1890 (4.1 and 3.4); a keyframe a second of the largest phone-sized one is
    1.27 Mbit/s (1.16 from the 5 s period's at 342); the kept buffer's tick
    every 2 s costs up to 605 kbit/s phone-sized (122), 714 and 1,287 at 1890
    by 3024 and 896 and 1,345 at 3024 by 1890. At 1600 by 1000, the
    landscape box, the largest regular keyframe at 2 s, 279,878 bytes, needs
    4.48 Mbit/s for the age bound, gives a worst wait of about 4.7 s and a
    keyframe a second of 2.24 Mbit/s, and the kept tick costs up to
    1,027 kbit/s (256,828 bytes). What moves, each left to the owner (Open
    questions, 9): the scrolling phone-sized stream itself sent more than the
    1 Mbit/s link decision 3 works its waits on; idle, the 5 s period's
    keyframes were no larger than the 2 s period's, while scrolling at 1600
    by 1000 they were 39% larger (300,244 bytes against 216,502); and the largest unit,
    563,740 bytes, is 54% of decision 7's 1 MiB ceiling, where 303,315 was
    29%. These are the generator's figures: on a real pane the encoder sent
    far less at the same target, 349 kbit/s at 1180 by 610 and 668 at 2260 by
    1170 against 1500 (item 11), where the generator's scrolling phone-sized
    text sent 1,521, so its drawn text likely costs more than a real pane's
    (inferred). No run measured a keyframe of a real capture at 1500 kbit/s,
    and the A/B's streams were not found under the phone app's spike folders. The flood (item 6) and decision 7's highest
    second were not measured again at 1500 kbit/s.
16. The pane rect in other layouts (decision 1): the daemon builds it only
    for the layout item 1 measured, the tab bar at the top, and refuses the
    others with `window layout not supported` (ruled 2026-12-07). To
    measure: whether the window's height less the tab's content height
    gives the 38 points item 1 found, and the window's width the content's;
    what the hierarchy, or anything else the daemon can read, gives for a
    tab bar at the bottom or the left, no tab bar and native full screen,
    so that the daemon can tell each from the measured layout, a tab bar at
    the bottom above all, which the sizes alone do not; where the pane lies
    in each, so that a layout can be taken once its rect lands on the pane;
    and whether a maximised pane's rect lands on it. It is checked at the
    build's live check, not before the build (proposed), and the build does
    not ship until it finds a signal that reliably tells a tab bar at the
    bottom from one at the top (ruled 2026-12-07). Not done.

## 7. Tests

Each gateway case drives the real panel port over real sockets with real
TLS, as the phone access spec's section 8 does; the capture helper is
replaced by a process of the test's own that connects to the helper's
socket, speaks its link (decision 13) and writes a recorded Annex B
stream, since a test cannot hold the Screen Recording permission. Sizes
below are worked from decision 4's rule by hand.

- **Routes:** `POST /video` answers a live pairing with an id; a session
  not in the phone's last frame, a malformed body, a `screen` that is
  missing or holds 319 or 4097, a video id of another pairing, Video off
  (403), a test helper that reports `{"grant": "denied"}` (403 `screen
  recording not allowed`, and the test helper sees no `start`) and a
  fifth capture (503 `too many videos on the Mac`) are refused; a second
  `POST /video` from one phone closes its first video with 1000
  `replaced`; a phone holding its `/live` and a video still opens a
  connection while another source holds all 16 not-yet-admitted slots,
  since the video takes a slot of its pairing (decision 6); a phone's
  `POST /video-keys` on the panel port gets the answer any unlisted route
  gets. When the daemon refuses a target lease with 409, `POST /video`
  answers 409 `another phone watches a tab in this window`, the other
  phone's units keep arriving (counted at its client), and a phone whose
  second **Watch** is refused keeps its first video playing.
- **One capture, shared:** two phones that watch one session make one
  `start` at the test helper; the second phone's first binary message is
  a keyframe whose number is past 0, and from then on both phones get the
  same numbers; the first phone leaving sends no `stop`, and the second
  leaving sends `stop` within 1 s.
- **The encode size:** a 1600 by 1000 pane watched by a phone with
  `screen` [1000, 2000] starts at size [1000, 624]; a second phone with
  [2000, 1000] joining makes the box [2000, 2000], so the test helper gets
  a `target` with [1600, 1000] and both phones `{"size": [1600, 1000]}`
  before the next keyframe; that phone leaving brings back [1000, 624]. A
  5000 by 1000 pane watched with [4096, 4096] starts at [3024, 604], and a
  1000 by 5000 pane at [604, 3024]; neither is refused. A 3000 by 3000
  pane watched by a phone with [1320, 2868] starts at [1320, 1320]; a
  second phone with [2868, 1320] makes the box [2868, 2868], and the size
  goes to [1890, 1890], the bound's, not the box's [2868, 2868].
- **The switch:** a phone's `/settings` save that names `phone_video`
  gets 403 and changes nothing; turning Video off on the Mac while a video
  plays closes its socket with 1008 `video is off on the Mac` and the test
  helper sees `stop` within 1 s and its link closes; with Video on and no
  phone watching, the link stays open; a settings file that cannot say
  reads as off.
- **The target lease:** `GET /video-target` and `POST /video-keys` are
  answered on `LeaseListener` to a gateway lease and refused to the page on
  the local listener; a resize of the session sends a new line, and the
  phone gets `{"size"}` before the next keyframe. An unselected tab reaches
  the phone as `{"shown": false}` with `background` and the helper sees
  `pause`; selected again, the phone gets `{"shown": true}`, the helper
  `resume`, and the first binary message after it is a keyframe; while the
  last line said not selected, the test helper's access units reach the
  phone not at all (counted at the client), and a socket the phone opens
  for that video then gets `{"shown": false, "why": "background"}` as its
  first message. A `{"changing": true}` line
  reaches the phone as `{"shown": false}` with `changing`, no access
  unit follows until the next full line, and then the gateway sends the
  helper `keyframe` and the phone's next binary message is that keyframe;
  the same holds when that line names the same window, rectangle and size
  as the one before it. With two videos of sessions in two windows, a
  `changing` on one lease leaves the other phone's units arriving through
  it (counted at its client), and its capture gets no `keyframe`.
  A test helper's `{"shown": false, "why": "hidden"}` reaches the phone,
  its access units after it reach the phone not at all, and at its
  `{"shown": true}` the gateway sends `keyframe` and relays nothing
  before the keyframe. Ending the daemon's side of the lease while a video
  plays makes the test helper see `stop` before the phone sees 1011 `the
  Mac's panel stopped`.
- **The socket:** each access unit arrives as one binary message, its
  sequence number and bytes as the helper wrote them; a binary message from
  the phone, an unknown JSON object and `keys` over 1024 characters each
  close the socket with 1008 `bad message`, and a frame over 64 KiB
  closes it as the shared parser does; an unattached video ends at 30 s;
  the session's end closes it with 1000 `exited`, the helper's end with
  1011 and its cause; `{"screen"}` after a rotation changes the encode
  size as above, and three within a second change it twice: at once, and
  to the last of the other two when the second ends.
- **Keyframes:** two `{"keyframe"}` requests within a second reach the
  helper as two `keyframe` commands, the second when the second ends, and
  five within a second, from two phones of one capture, as two. While the
  test helper writes units marked `changed`, the gateway sends it
  `keyframe` every 2 s; while it has written none since its last keyframe,
  or only units marked `settle`, and no phone waits, a tick sends nothing,
  also when that keyframe is itself marked `changed`,
  and one unit marked `changed` after the keyframe brings the next tick. A
  test helper that writes units marked `changed` until 0.5 s before a tick
  and units marked `settle` for 1 s after the last of them gets that tick's
  `keyframe` and none at the tick after it; when a joining client's
  keyframe arrives after the last `changed` unit and before that tick, the
  test helper gets neither. With a client dropped behind
  and the test helper writing nothing, the next tick sends one. A drop adds
  no `keyframe`
  command: the test helper sees only the ticks, and a second client that
  keeps reading gets no keyframe besides theirs; a `{"keyframe"}` the
  dropped client sends before its keyframe adds no `keyframe` command
  either, while a `{"screen"}` it sends that changes the box brings the
  test helper a `target` and both clients the new size's keyframe. A
  capture whose video is `background` gets no tick.
- **Slow phone:** a client that stops reading while the test helper writes
  64 KiB units 30 times a second gets, once it reads again, the units the
  socket already held, then `{"catching_up": <n>}` with n one more than
  the last unit it got, then no unit until the next tick's keyframe, which
  it gets next; the gateway's queue for it never holds more than 2 MiB; a
  `{"keys"}` message it sends before that keyframe gets `{"refused":
  "the video is catching up", "n": [1]}` and nothing reaches the daemon;
  a second client on the same capture that keeps reading gets every unit;
  an access unit over 1 MiB ends that capture's videos with 1011 `frame
  too large` and leaves another capture's video playing.
- **The helper's link:** when a test helper's link ends, every video ends
  with 1011 `capture stopped`; the gateway starts it again only at the
  next `POST /video`, and a helper that ends before it reports `started`
  answers that `POST` with 503 and is started once, never in a loop (the
  test counts the starts). An access unit or an event for a capture the
  gateway has sent `stop` for is dropped and ends nothing, while a record
  for a capture id the gateway never started, of an unknown type, or an
  access unit with a change mark of 2, ends every video with 1011
  `capture stopped`. `POST /video` answers once
  the test helper reports `started` though it sends no frame, and 503 with
  the cause when it reports `stopped` (`window not found`, `window
  ambiguous` and `rect outside window` for a test helper that stops with
  them) or nothing within 5 s,
  and 503 `window layout not supported` when the daemon's first line is
  that `stopped`, with no `start` at the test helper; the same line on a
  playing video ends it with 1011 `window layout not supported` and the
  test helper sees `stop`; a `start` sent while the
  last line said not selected carries `"paused": true`; `stopped` and
  the lease's end arriving together close the video once.
- **Typing:** keys reach the daemon as `POST /video-keys`, one forward at
  a time, each taking one of the phone's 8 forward places; two messages
  sent within 50 ms to one session land in the pane in order, Enter
  included, from one video and, with the daemon's per-session lock, from
  two phones; 30 messages of one arrow key sent in a second reach the
  daemon as far fewer forwards and land as 30 arrows, a message ending with
  Enter closes its batch, and a 17th waiting batch closes the socket with
  1008 `typing backlog`. Keys messages 3 and 4 waiting in one batch when
  the tab goes to the background get `{"refused": "the tab is in the
  background on the Mac", "n": [3, 4]}`, and the same holds for `hidden`
  and `changing` with their reasons. In the daemon's tests, `/video-keys`
  with `ls` and Enter into a remote row types both strokes, while
  `/action` `send` of the same into that row types nothing, as today.
- **The daemon's windows** (its tests, isolated logic, each written before
  its code): given the last hierarchy and a notification's, `changing`
  goes to the leases of sessions whose window changed (a split, a closed
  pane, a tab opened in it, a resize) or which moved to another window,
  and to no lease in a window that did not change; after each `changing`
  a full line follows, the same line when nothing moved, or the `stopped`
  below when the window's layout is now refused. The daemon
  answers 409 `another phone watches a tab in this window`, before it
  selects anything, to a lease for a session in another tab of a window
  where another pairing's lease is open on the selected tab. Given a
  window with its tab bar at the top, 38 points taller than its tab's
  content and as wide, it builds the pane rect as decision 1 gives it;
  given one 38 points taller and wider than its content (a tab bar at
  the left, inferred), or one as wide and taller by other than 38 points
  (no tab bar, inferred), it sends
  `{"stopped": "window layout not supported"}` and ends the lease, and a
  layout notification that brings a watched window to such sizes does the
  same after its `changing`. These cases prove the top bar's rect and the
  two refusals the sizes can make, and no more: a tab bar at the bottom of
  the same height gives the same sizes as one at the top, and native full
  screen was not measured, so no case here covers either; their cases
  come with the signal section 6, item 16 must find before the build
  ships (ruled 2026-12-07). It opens a
  lease where that other lease's tab is no longer selected (a paused
  video), selects its tab, and then answers the paused pairing's next
  lease there with 409. It opens one of the same pairing, one in the same
  tab, and one in another window.
- **The mark:** with a target lease open for a session, the page shows the
  eye and the phone's name in that card's facts line, and with two leases
  from two phones, `2 phones` with both names in the tooltip; once the
  leases end, the card shows neither.
- **Revocation:** Forget closes the video socket within a second while the
  records write is held, the capture ends when no other phone watches it,
  a keys message after Forget never reaches the daemon, and a typing
  forward under way stops between strokes; another phone's Forget during a
  keys forward stops that forward between strokes, leaves this phone's
  video socket open, and the untyped keys are not sent again; Off, Reset, a
  suspension, the gateway's stop and an address that goes each close every
  video on it.
- **The helper itself** (isolated logic, frames fed to its scale and encode
  stages with no capture, each test written before its code): a capture's
  first frame arrives as a keyframe marked `changed`; a keyframe asked
  for 0.2 s into the settle window, with the fed frames stamped with
  presentation times on the host clock, is read back while no frame has
  been fed since the request and before the host clock reaches the
  window's end, as a keyframe of the kept buffer's pixels marked
  `settle`, so a helper that waits for the window's end or for the next
  frame fails it; one asked
  for past the window arrives the same way; and inside the window the
  next frame fed then makes a unit marked `settle` that is not a
  keyframe. After each of three `target`s, one that moves the rect, one
  with another window id whose window has the old one's frame and a rect
  of the same coordinates, and one that changes only the size, a keyframe
  asked for at once makes no unit until the first complete frame after
  the `target` is fed, and that frame's unit is the keyframe, marked
  `changed`, with the pixels and the size that `target` names, so no unit
  after the `target` carries the old crop's pixels or the old size; a
  second request while it waits adds no unit; after `pause` and `resume`
  the keyframe is the first frame fed after them; sequence numbers rise
  by one and are never reused across a size change; a frame is scaled to
  the `size` it was told. After a frame that differs, complete frames of identical
  pixels, each with a whole-buffer dirty rect, fed 1/30 s apart for 3 s
  make that frame's unit marked `changed`, then 30 units marked `settle`,
  those of the next 1 s by their presentation times, and none after; the
  next frame that differs makes a unit marked `changed`. Two captured
  frames that differ but scale to equal buffers (the test checks that the
  two scaled buffers are equal) make the second `settle`, not `changed`.
  Frame statuses `suspended`, `complete` 11 times, `suspended` and
  `complete` make it report `{"shown": false, "why": "hidden"}`,
  `{"shown": true}`, hidden and shown again, each once, and `idle` frames
  report nothing. Its match, run over fed window lists: a line whose frame
  has iTerm2's y of 2789 and height of 1410, under a main display 1169
  points high, matches a window at y -3030 (section 6, item 1); a `target`
  with the same window id and a new frame keeps the matched window, even
  when another iTerm2 window now has the old frame and a third has the new
  frame and the line's title, a tie that matching again would refuse; a
  matched window gone
  from the list is matched again, to a window of the line's frame and
  title, or the capture ends with `stopped` `window not found` when none
  fits; a `start` whose rect lies outside the matched window ends with
  `stopped` `rect outside window`, not `window not found`. A malformed
  line makes it exit with the fault; a line for a capture
  it ended itself is dropped, and one for a capture id it never saw makes
  it exit; it exits when its link ends; `pause` stops the capture and
  `resume` starts it with a keyframe; a `start` with `"paused": true`
  reports `started` and sends no frame. A title of 511 ASCII bytes and then
  a 3-byte character is cut to its first 511 bytes. On the owner's Mac,
  with the permission: a window of another app with the frame the gateway
  names is never matched; two zoomed iTerm2 windows of one frame, their
  tab bars at the top, and no title in the line are refused with `window
  ambiguous`; a `target` naming another iTerm2 window id of the same frame
  matches again; a rect outside the window is refused with `rect outside
  window`; a minimised window reaches the gateway as
  `{"shown": false}` with `hidden`, and its restore as `{"shown": true}`
  and then a keyframe at the gateway's `keyframe`; a window taken through
  Mission Control to another Space and back reaches it as `hidden` at least
  once and as shown after its return; and a pane over 4096
  pixels tall encodes at its scaled size.
- **The daemon, on the owner's Mac:** a **Watch** on a session in a
  background tab selects that tab, leaves the window's order among apps
  and the tab's active pane as they were, and selects nothing again when
  the owner then picks another tab. While the first phone's tab stays
  selected, a second phone's **Watch** on another tab of that window is
  refused and leaves the selected tab as it was; once the owner has picked
  another tab, a second phone's **Watch** on a tab of that window other
  than the first phone's opens and selects that tab.
- **The app** (package tests in `PhonePairing`, isolated logic, each
  written before its code): the Annex B splitter refuses a unit with no
  start code and an empty unit, takes mixed 3- and 4-byte start codes,
  drops trailing zero bytes and keeps emulation-prevention bytes; the
  socket's text messages decode strictly; a gap in the sequence numbers
  stops enqueueing, holds keys, asks one keyframe and resumes at the next
  keyframe; a keyframe after a gap, or as the first message, is taken
  whatever its number; a `{"catching_up"}` shows the mark and holds keys,
  sends no `{"keyframe"}`, and the next keyframe clears both; a
  `{"refused"}` puts its messages' text back in the composer in their
  order; a `{"shown": false}` with `background` shows **Watch** again,
  also as the first message of a socket opened when the app returns, and
  a 409 to that **Watch** leaves it shown with the reason; a 503
  `window ambiguous` to **Watch** and a close with 1011 `window ambiguous`
  each show "Two iTerm2 windows on the Mac look alike. Un-zoom one of them
  or give one a different title, then tap Watch again." A 503 or a 1011 `window layout not supported` shows
  "This iTerm2 window's layout can't be shown on the phone yet. Show its
  tab bar at the top and take it out of full screen, then tap Watch
  again."
- **On the iPhone:** the spike's plan, then the real route end to end:
  watch a pane, type into it, resize it, rotate the phone, lose the link
  and recover, Forget while watching, background and foreground.

## 8. The decoder spike (section 5, item 9 of the phone access spec)

`phone-app/Spikes/VideoDecode/` is its own XcodeGen project, apart from
`AgentsSidebar.xcodeproj`, signed through `phone-app/Local.xcconfig` under
a bundle id of its own. Throwaway: it answers whether the native decoder
keeps up, and is not the app's code. It has answered on the Simulator and
on the iPhone (below, "Measured on the iPhone, 2026-12-06").

- `make-streams.sh` builds `Generator/` and writes nine streams, 10 s at
  60 fps each, into `App/Streams/` (git-ignored): three sizes (`pane`
  1600 by 1000 at 342 kbit/s, `pane-phone` the same pane scaled on the Mac
  to 1180 by 738 at 342 kbit/s, `window` 3024 by 1890 at 826 kbit/s) by
  three workloads (`idle`: the text still and a 32-pixel strip at the top
  changing every frame, standing in for a status bar graph; `stream`: the
  text scrolling 20 lines a second; `flood`: a different screen of text
  every frame). Each stream has one keyframe at the start and one forced at
  frame 300. The strip carries the frame index and a check of it as 36
  black and white blocks: 10 for the index, and 26 for the low bits of a
  SplitMix64 hash of it, of which 6 to 22 (a median of 13) change from one
  frame to the next over frames 0 to 599. The app reads them back from
  every decoded frame. A picture whose blocks mix two frames' markers almost
  never carries a check that matches its index blocks, so it reads as
  corrupt, apart from a late frame, which reads as an earlier index.
  `marker_model.py` counts the exceptions exactly, testing every index a
  mix could spell: of the 17,535 pairs of frames up to 30 apart, 189 admit
  a mix that reads as a valid other index, 258 mixes in all, each one exact
  choice among the blocks that differ; for the withheld frame's case,
  reference 99 against frames 101 to 299, there are 6. A count of
  corrupt pictures can therefore miss one now and then. The marker also
  sees only the 32-pixel strip: a picture whose strip decoded clean and
  whose body
  did not reads as its own index, so for streams whose body changes
  (`stream` and `flood`) the corrupt count is a lower bound on damaged
  pictures. The first measured run below used an earlier marker, the
  index alone in 16 blocks. Parameter sets
  use 4-byte start codes and slices 3-byte ones, so the splitter meets
  both.
- The app runs every stream in seven modes, round after round: `vtPaced`,
  `VTDecompressionSession` at 60 fps with each frame shown on the display
  layer; `vtFast`, the decoder back to back with nothing shown;
  `layerPaced`, the display layer given the compressed frames at 60 fps;
  and four that withhold P-frame 100: `vtLost` and `layerLost` give
  VideoToolbox or the layer every later frame, and `vtResync` and
  `layerResync` give nothing until the next keyframe (the rule of decision
  11). The layer modes wait for `isReadyForMoreMediaData` before each
  frame, and one frame period after each enqueue read the marker of the
  picture the layer shows (`displayedPixelBuffer`, iOS 17.4): the frame
  last given, an earlier one, or none given. Per run it records decode time
  per frame (submit to output, synchronous), decoder errors and frames the
  decoder reports dropped, late frames (ready after the 60 Hz slot after
  their due time), markers that read wrong or not at all, frames skipped
  while waiting for a keyframe, the layer's reads and waits, whether the
  layer ended in its failed state, CPU (the process's user and system time
  over wall time), and the physical footprint at the run's start and its
  largest during the run.
- `run-simulator.sh <simulator udid> [rounds]` and
  `run-on-device.sh <device> [rounds]` build, install, run with
  `-autorun -exit`, and copy `results.json` into `results/`. The app
  keeps the phone's screen on while it runs.
- `SIZES=pane-switch` makes one more stream, `pane-switch-stream`: the
  scrolling 1600 by 1000 pane until frame 300, then the same pane scaled to
  1180 by 738 by a new compression session, whose first frame is a keyframe
  with new SPS and PPS, as a phone's new screen brings (decision 4).
  `check_size_change.py` checks it from its bytes with `ffprobe`: each
  frame's size, keyframes at 0 and 300 only, two different SPS. Each run
  also records the picture sizes it saw and the frame where each first
  appeared, the decode time's 99th percentile, and, on such a stream, the
  corrupt markers from the change on and, in the layer modes, whether a read
  after the change found the renderer failed or asking for a flush
  (`requiresFlushToResumeDecoding`). The layer gets the new format
  description with no flush. VideoToolbox gets it through the app's
  `Decoder`, which asks the session whether it can take the new format
  (`VTDecompressionSessionCanAcceptFormatDescription`) and makes a new
  session only when it cannot; `sessionsMade` records which, and
  `sessionCreateMs` how long each session took to make, kept out of the
  decode times, so the change's cost shows. From the change on each run also
  counts unread markers, wrong markers (`markerWrongFromChange`: in the
  layer modes a read of a frame never given, a stale read not counted),
  errors and, in the layer modes, reads that found no picture shown, and
  states `sizeChangeVerdict`: `clean` only when the last picture size seen
  is the new one from the change's frame on, every size that first appeared
  from the change's frame on is the new one, save one that first appeared on
  a stale read before the new size showed, every picture whose own marker
  names a frame at or after the change is the new size (a stale read of an
  earlier frame may show the old one), and nothing after it read unread,
  corrupt, wrong, missing or failed, so a run whose reads found no picture
  cannot be clean (`check_spike.py` builds the verdict's own code on the
  Mac and checks nineteen cases); each run states those pictures up to the
  first whose marker names a frame at or after the change
  (`picturesAtChange`). Only `layerPaced` answers whether the
  layer takes the change without a flush: `layerLost` withholds frame 100 and
  its renderer's state is first read after frame 300, so a failure there may
  come from the lost reference. A `clean` verdict judges neither how late
  after the change the new size first showed nor a layer that stays on its
  first new-size picture: the reader takes those from `pictureSizes` and from
  `layerPaced`'s stale reads (`markerStale`).

### Measured on the Simulator, 2026-12-04

On an iPhone 16 Simulator (iOS 27.2) on the second Mac (Apple M4, 10
cores), its one-minute load average between 2.4 and 2.9 at the start and
the end, 3 rounds of every stream in every mode, interleaved (189 runs),
from `JOBS=4 run-simulator.sh`, the first of three such runs that day (the
16-block marker; its `results.json` was printed into the job's log, since
the `results/` folder is git-ignored; that log is now the spike's
`results/encode-60fps-simulator-run1.log`). Values are the
median of the 3 runs' medians, with the range across runs; a footprint
growth is a run's largest footprint less its footprint at the start, so
what earlier runs left allocated is not counted.

| Stream | vtFast decode ms | vtPaced decode ms, p95 | vtPaced CPU % | layerPaced CPU % | VideoToolbox footprint growth MB | Layer footprint growth MB, largest |
|---|---|---|---|---|---|---|
| pane-phone idle | 0.77 (0.77 to 1.20) | 3.06, 4.29 | 19.7 | 20.1 | 1.7 (0.2 to 4.9) | 1.8 |
| pane-phone stream | 0.81 (0.80 to 1.03) | 3.18, 5.42 | 21.2 | 18.9 | 3.1 (3.0 to 3.4) | 4.3 |
| pane-phone flood | 1.62 (1.62 to 1.67) | 4.18, 5.40 | 24.9 | 21.4 | 3.1 (3.0 to 6.4) | 0.6 |
| pane idle | 1.05 (1.01 to 3.18) | 3.45, 5.35 | 20.6 | 23.6 | 5.6 (5.2 to 20.8) | 7.3 |
| pane stream | 1.05 (1.04 to 1.77) | 3.96, 5.66 | 25.4 | 24.7 | 5.3 (5.2 to 7.1) | 0.6 |
| pane flood | 2.39 (2.32 to 2.39) | 4.68, 5.56 | 25.9 | 24.7 | 5.2 (5.2 to 6.2) | 1.9 |
| window idle | 2.54 (2.49 to 2.58) | 5.45, 6.89 | 30.1 | 27.8 | 22.3 (20.2 to 23.2) | 18.8 |
| window stream | 2.71 (2.67 to 2.72) | 5.09, 6.99 | 29.1 | 28.9 | 20.3 (20.2 to 21.6) | 0.0 |
| window flood | 5.42 (5.40 to 5.50) | 7.15, 8.12 | 41.8 | 40.4 | 20.3 (20.2 to 20.3) | 0.2 |

- **Every frame decoded, in order, when none was lost.** Across the 54
  `vtPaced` and `vtFast` runs, 32,400 frames: no decode error, no frame
  the decoder reported dropped, and every frame's marker read back as its
  own index. Each stream needed one decompression session, since the forced
  keyframe repeats the same parameter sets. The splitter took the
  generator's mixed start codes.
- **A lost frame is invisible to VideoToolbox.** In all 27 `vtLost` runs
  VideoToolbox reported `noErr` for every frame after the withheld one,
  and 27 of those frames drew the wrong marker in every run (729 in all).
  In all 27 `vtResync` runs, skipping the 199 frames between the withheld
  one and the keyframe at frame 300 left no wrong marker. Hence decision
  11: loss is read from the sequence numbers.
- **The display layer shows the same wrong pictures after a loss.** The
  runs above used a 16-block marker with no check, under which a picture
  decoded against a missing reference can read as an earlier frame's
  index. Two more runs of all 189 on the same Simulator model and host, with
  the checked marker of 36 blocks, settle it (the spike's
  `results/simulator-checked-runs.log`, whose first printed results are
  the first run's, left from before; the second run also recorded each
  layer read that found a frame not given):
  - VideoToolbox without a loss (54 runs in each, 32,400 frames): no
    corrupt marker, so the check raises no false alarm.
  - `vtLost`: 51 to 110 corrupt pictures a run, the same count in every
    round for a stream (51 for a flood, 68 for an idle pane and every
    window stream, 79 for the idle scaled pane, 110 for a scrolling pane),
    2,019 in each of the two runs; no picture read as a valid wrong index.
  - `layerLost`: 2,018 and 2,021 corrupt reads, each run within one of
    `vtLost`'s count for the same stream, and the layer still in no failed
    state. The layer decodes against the missing reference and shows the
    damage for as many frames as VideoToolbox, while reporting nothing.
  - `vtResync` and `layerResync`: no corrupt picture, so the rule of
    decision 11 holds for the layer too.
  - The 16-block marker counted 27 wrong frames a run where this one
    counts 51 to 110: it covered less of the strip and could read damage
    as a valid index, so it undercounted (inferred).
- **What a late read is, and the misreads.** In every layer mode, lossless
  included, 21 to 542 of a run's 600 reads found an earlier frame than the
  last one given, with a valid check: one frame period after an enqueue,
  the layer often still shows an earlier frame. That is lag, not loss. The
  reads that found a frame not given in the run came to 6 and 4 in the two
  checked runs, at most 1 a run, all valid markers. The second run
  recorded each: every one was the first read of a `layerResync` run,
  after the first frame was given, and showed frame 599, the last picture
  of the layer run before it (there a `layerLost` run of the same stream,
  the mode the plan runs just before). The flushes at the end of one run
  and the start of the next do not clear the shown picture before the
  first read, so these misreads are the spike's own, and the 9 of the
  earlier run were likely the same (inferred: that run did not record
  them).
- **The layer kept up.** It answered not ready for more data 20 times in
  the 81 layer runs of each of the first two runs and 19 in the third, 0 or
  1 a run, and never for long enough to stop a run.
- **Decode time is far inside a 60 Hz frame**: a median of 0.8 to 5.4 ms
  a frame back to back, the window the slowest. Across the three runs, paced
  runs had 0 to 12 late frames, except the `pane-idle` `vtPaced` run
  that opens a round: 277 in the first run (round 1), 504 and 359 in the
  first checked run (rounds 1 and 3) and 225 in the second (round 1); and
  one `pane-flood` `vtPaced` run of the second checked run, with 15. The
  slow `pane-idle` runs had 11.8% to 14.5% of a core against 20.6% to
  24.6% in that stream's other rounds, so the app got less of the host then
  (inferred). The slowest single frame took 326, 416.5 and 388.1 ms in the
  three runs. Late frames follow the host rather than the stream, and the
  paced loop's own sleep is part of what can run late.
- **Where the CPU goes.** On the Simulator the decode runs inside the app's
  process (the host's `VTDecoderXPCService` did not grow with the stream,
  sampled with `ps` during one round of an earlier run whose samples were
  not kept).
  The CPU column is the app's process, so it holds the decode, the marker
  read and the display layer's enqueue. The display layer decoding by
  itself (`layerPaced`) cost within about 3 points of the VideoToolbox
  path, more for an idle pane and less for most other streams. Whether the
  Simulator decodes in software is not known; on an iPhone the media
  engine decodes H.264, so the app's share should be lower, which only the
  device run can say.
- **Memory.** A VideoToolbox run's own memory is a median of about 1.7 to
  3.1 MB at 1180 by 738, 5.2 to 5.6 MB at 1600 by 1000 and 20 to 22 MB at
  3024 by 1890, each run's released when its session ends; the window's
  figure is a handful of 420v buffers at 8.6 MB each (inferred). The
  median hides one run: the plan's first, `pane-idle` `vtPaced` in
  round 1, grew 20.8 MB against 5.2 to 5.6 for its other runs, which
  likely holds the app's own first allocations (inferred). The display
  layer allocates its buffers at the first run of a larger size and keeps
  them after a flush: 7.3 MB at the first pane run and 16.6 to 18.8 MB at
  the first window run of each round, and at most 4.3 MB in any other layer
  run. The app holds every stream's bytes, about 35 MB, for the whole run,
  so a run's starting footprint (47 to 91 MB here) is mostly the spike's
  own.
- **Readability**, judged once on a Simulator screenshot: the whole window
  at fit width is unreadable, as section 7 found; a pane is the unit to
  watch. The iPhone itself decides it (section 6, item 8).

Earlier rounds, on the Mac that wrote this draft and on the second Mac
under heavy load, agreed on every count above that they measured; their
results were not kept, so their figures are left out.

Not measured: anything on a real iPhone (no iPhone was connected; see
"Measured on the iPhone, 2026-12-06" below); a real capture; the network.

### The tall bound, on the Simulator, 2026-12-04

Decision 4 allows encode sizes up to 3024 by 1890 for a wide pane and
1890 by 3024 for a tall one. The plan above decoded the first at 60 fps;
the second had one run of its own (the spike's
`results/simulator-pane-tall.log`): the three `pane-tall`
streams (idle, scrolling and flood at 1890 by 3024, 30 fps, level 5.1,
from `FPS=30 SIZES=pane-tall`, seed 1) in all seven modes, 3 rounds, 63
runs, from `JOBS=4 run-simulator.sh` on a new iPhone 16 Simulator (iOS
27.2) on the second Mac, deleted after. Its one-minute load average was
2.9 at the start and 5.2 at the end, but the five-minute average had
reached 36.3 by the end, and another job's Simulator ran beside it
throughout, so this run gives counts and no timings:

- The 18 VideoToolbox runs without a loss decoded all 5,400 frames with no
  error, no frame the decoder reported dropped, and every marker its own
  index.
- `vtLost` showed 49 corrupt pictures in each of its 9 runs, and
  `layerLost` 49 or 50 with the layer never in its failed state; the two
  resync modes showed none.
- The layer's reads found a frame not given twice, each the first read of
  a `layerResync` run, showing frame 299, the last picture of the
  `layerLost` run before it: the spike's own misread, as above.
- The layer answered not ready 5 times in the 27 layer runs, at most once
  a run.
- A VideoToolbox run's own memory grew 20.3 to 26.5 MB, as the window
  stream's did.

The ruled 30 fps halves the frames a second of the 60 fps plan. The
encoder's figures at 30 fps are section 1's.

### Measured on the iPhone, 2026-12-06

The owner approved the run on 2026-12-06. On the owner's iPhone (iOS 27.3,
paired by cable, checked with `devicectl` before each install), the first
run, at 2977a819, stopped at its third run: the display layer's
`displayedPixelBuffer` gave a picture in `'&8v0'`
(`kCVPixelFormatType_Lossless_420YpCbCr8BiPlanarVideoRange`, lossless
compressed, with no plane the reader can address), and the spike's marker
reader stopped on any format but 420v, 420f and BGRA (the spike's
`results/iphone-2026-12-06.log`, with its reading of the crash report).
The reader now copies a picture in any other format into a 420v one with
`VTPixelTransferSession` before reading it, and stops naming the format
when VideoToolbox cannot convert it; on the Mac a `'&8v0'` picture made
with that session reads as its own index (a scratch check, not kept). The
second run, at d496bf09, ran the whole plan: the thirteen streams in all
seven modes, 5 rounds, 455 runs in 50 minutes, the app exiting with 0 (the
spike's `results/iphone-2026-12-06-run2.log`, its console, and
`results/iphone-2026-12-06-run2.json`, the app's results). Its streams came
from `make-device-streams.sh` on the Mac that ran the iPhone (the spike's
`results/iphone-streams-2026-12-06-run2.log`), `pane-switch-stream` passing
`check_size_change.py`. Each stream's sizes and rates matched the first
iPhone run's (`results/iphone-streams-2026-12-06.log`), whatever the
generator's wall time under background priority (10.0 to 53.4 s for a 10 s
stream). Seven of them (`pane-idle`, `pane-stream`, `pane-phone-idle`,
`pane-phone-stream`, the two still and scrolling `pane-tall` streams and
`pane-switch-stream`) differ from the second Mac's streams of the Simulator
runs (`results/device-streams-2026-12-06.log`), `pane-idle` at 10.1 s of
wall time among them, so the difference follows the Mac, not the generator
falling behind real time; frame counts and keyframes match. Values are the
median of the 5 runs' medians, with the range across runs; a footprint
growth is a run's largest footprint less its footprint at the start.

| Stream | vtFast decode ms | vtPaced decode ms, p99 | vtPaced CPU % | vtFast CPU % | layerPaced CPU % | vtPaced footprint growth MB | Layer footprint growth MB, largest |
|---|---|---|---|---|---|---|---|
| pane-phone idle | 1.28 (1.23 to 1.28) | 1.37, 2.37 | 4.1 | 13.3 | 7.4 | 5.4 (5.3 to 6.7) | 0.1 |
| pane-phone stream | 1.28 (1.24 to 1.29) | 1.38, 2.29 | 4.1 | 13.2 | 7.6 | 6.6 (5.3 to 6.6) | 0.1 |
| pane-phone flood | 1.29 (1.29 to 1.31) | 1.38, 2.33 | 4.1 | 13.7 | 7.8 | 6.6 (5.3 to 6.7) | 0.2 |
| pane idle | 1.75 (1.74 to 1.77) | 1.83, 2.93 | 4.1 | 10.4 | 7.6 | 11.6 (9.4 to 12.8) | 0.6 |
| pane stream | 1.75 (1.74 to 1.75) | 1.84, 2.76 | 4.0 | 10.4 | 7.6 | 11.8 (11.7 to 14.0) | 0.1 |
| pane flood | 1.79 (1.60 to 1.80) | 1.90, 2.67 | 4.3 | 10.9 | 7.8 | 11.7 (9.3 to 11.7) | 0.1 |
| window idle | 4.42 (4.41 to 4.45) | 4.44, 5.50 | 4.1 | 4.6 | 8.4 | 42.2 (41.9 to 42.4) | 0.3 |
| window stream | 4.42 (4.36 to 4.42) | 4.54, 5.61 | 4.1 | 4.6 | 8.3 | 42.1 (33.8 to 42.2) | 0.2 |
| window flood | 4.47 (4.46 to 4.49) | 4.57, 5.86 | 4.2 | 5.1 | 8.5 | 41.9 (33.6 to 42.1) | 0.1 |
| pane-tall idle | 4.43 (4.40 to 4.44) | 4.58, 5.68 | 2.2 | 4.7 | 4.5 | 24.8 (24.7 to 24.8) | 0.1 |
| pane-tall stream | 4.42 (4.32 to 4.44) | 4.60, 6.00 | 2.2 | 4.7 | 4.5 | 25.2 (25.1 to 25.2) | 0.2 |
| pane-tall flood | 4.48 (4.47 to 4.50) | 4.65, 6.14 | 2.3 | 5.4 | 4.6 | 25.2 (25.2 to 25.7) | 0.2 |
| pane-switch stream | 1.59 (1.45 to 1.64) | 1.64, 3.11 | 4.1 | 11.6 | 7.6 | 9.4 (9.3 to 11.6) | 1.1 |

- **Every frame decoded, in order, when none was lost.** Across the 130
  `vtPaced` and `vtFast` runs, 69,000 frames: no decode error, no frame
  the decoder reported dropped, and every marker its own index. Each stream
  but `pane-switch-stream` needed one decompression session, made in 1.32 to 6.03
  ms (`sessionCreateMs`).
- **A loss, as on the Simulator.** `vtLost` reported `noErr` for every
  frame and showed 49 to 110 corrupt pictures a run, the same count in every
  round for a stream and the Simulator's count for every stream both ran
  (51 for a flood, 68 for an idle pane and every window stream, 79 for the
  idle phone-sized pane, 110 for a scrolling pane, 49 for each tall stream),
  none read as a valid wrong index. `layerLost` was within one of
  `vtLost`'s count in every run, its layer never in its failed state.
  `vtResync` and `layerResync` showed none.
- **The layer.** In the 195 layer runs every read found a picture (600 a
  run, 300 for the tall pane), none unread, and 0 to 596 of a run's reads
  found an earlier frame than the last given, the lag the Simulator showed
  (21 to 542 there). 34 reads found a frame not given, at most 1 a run, each
  the first read of a layer run and showing the last picture or the one
  before it (599 or 598, 299 for a tall stream) of an earlier run of the
  same stream: the spike's own misread, as on the Simulator. The layer never answered
  not ready, never failed, and no layer run had an error.
- **Decode time**, back to back: a median of 1.28 to 1.29 ms a frame
  phone-sized, 1.75 to 1.79 at 1600 by 1000, and 4.42 to 4.48 at 3024 by
  1890 and at 1890 by 3024, nearly alike for every workload of a size,
  against the Simulator's 0.77 to 1.62, 1.05 to 2.39 and 2.54 to 5.42 (the
  table above, which has the nine 60 fps streams only; the Simulator's tall
  run gave no timings): for those nine, slower for still and scrolling
  text, faster for each flood. The slowest single frame took 22.1 ms
  (`window-stream` `vtPaced`, round 3). `vtPaced` runs, the one mode
  that counts late frames, had none, apart from one in each window stream's
  run, two in one: 16 in 15 runs. The app does not record which frame was late.
- **CPU, the app's own process.** 4.0 to 4.3% of a core paced at 60 fps, 2.2 to
  2.3% at 30 fps for the tall pane, against 19.7 to 41.8% for the
  Simulator's nine 60 fps streams; 7.4 to 8.5% for `layerPaced` at 60 fps
  and 4.5 to 4.6% for the tall pane, against 18.9 to 40.4% for those nine,
  and that includes the reader's copy of each read
  picture to 420v, which the app will not make. Back to back, 4.6 to 13.7%,
  less for the larger pictures that take longer to decode, as a decode
  outside the app's process would give (inferred).
- **Memory.** A `vtFast` run grew 0.0 MB, every one. A `vtPaced` run,
  which also shows each decoded picture on the layer, grew a median of 5.4
  to 6.6 MB phone-sized, 11.6 to 11.8 at 1600 by 1000, 41.9 to 42.2 for the
  window and 24.8 to 25.2 for the tall pane; a `vtLost` run 1.4 to 8.7. A
  layer run grew at most 1.1 MB. The footprint at a run's start was 71.4 to
  135.5 MB.
- **The size change** (section 6, item 7): all 35 runs of
  `pane-switch-stream` read `clean` under that run's verdict, which judged
  where each size first appeared and not the frame each picture showed. Every VideoToolbox run made a second
  session at the change, the first unable to take the new format: 1.7 to
  2.5 ms to make, the first session 2.1 to 4.8 ms (`sessionCreateMs`). The
  layer took the new parameter sets without a flush in all 5 `layerPaced`
  runs: the renderer neither failed nor asked for a flush after the change
  (`layerAfterChange` `rendering`), and no read after it was unread,
  corrupt, wrong (`markerWrongFromChange` 0) or without a picture. Its
  `markerWrong` was 0, 1, 1, 1 and 1, round by round, each the first-read
  misread above (`wrongReads`: frame 1 showing 599, 598, 599 and 599); its
  `pictureSizes` were 1600x1000 from 0 and 1180x738 from 300 in round 1,
  and 1180x738 from 0 (that misread), 1600x1000 from 1 and 1180x738 from
  301 in rounds 2 to 5, so the new size first showed at the read after
  frame 300 or 301 was given; its `markerStale` was 24, 3, 450, 15 and 7.
  `layerLost` and `layerResync` read `clean` in every round too.
- **The size change, run 3, under a verdict that pairs each picture's size
  with its marker.** A frame at or after the change shown at the old size
  with its own marker could read `clean` above; the verdict now judges each
  picture by the frame its marker names, a stale read of an earlier frame
  still allowed, and each run states the pictures from the change on up to
  the first of a frame at or after it (`picturesAtChange`). A third run, of
  `pane-switch-stream` alone (`STREAMS=pane-switch-stream`, at a75a5545,
  the iPhone reached over the local network rather than the cable: 35 runs,
  the 7 modes in 5 rounds, with streams whose logged sizes and
  rates match run 2's; the spike's `results/iphone-2026-12-06-run3.json`,
  `results/iphone-2026-12-06-run3.log` and
  `results/iphone-streams-2026-12-06-run3.log`), read `clean` in all 35.
  Every VideoToolbox run decoded frame 300 at 1180 by 738 with marker 300,
  in a second session made in 1.2 to 4.4 ms. In every `layerPaced` run the
  read after the app gave frame 300 showed frame 299 at 1600 by 1000, a
  stale read, and the read after frame 301 showed frame 301 at 1180 by 738, or
  frame 300 at that size in round 3; the renderer stayed `rendering`, and
  no read after the change was unread, corrupt, wrong or without a picture.
  Of the reads each run records from the change to the first of a frame at
  or after it (`picturesAtChange`), `layerPaced`'s saw the layer's picture
  of frame 300 in 1 of 5 rounds, at the new size; in the other 4 they went
  from 299 to 301, one read a frame period, and whether a later read showed
  frame 300 is not recorded. `layerPaced`'s `markerStale` was 302, 3, 359,
  2 and 3, round by round. `layerLost`'s went from frame 299 at the old size
  to frame 301 at the new in all 5 rounds, so none of its recorded reads
  saw frame 300.
  `layerResync`, which gives nothing from frame 100 to the keyframe at 300,
  showed frame 300 at the new size at the read after frame 300 in round 1,
  and frame 99 at the old size, a stale read, at that read in rounds 2 to 5,
  then frame 300 or 301 at the new size. 9 first reads across the layer
  modes showed frame 599 of the run before, the misread above. The one late
  frame was in round 5's `vtPaced` run. These are 35 runs of one stream,
  so their timings are not set beside the 455-run table.
- **The tall pane** (section 6, item 10): the three `pane-tall` streams at
  1890 by 3024, 30 fps, decoded every frame without error or drop, with no
  late frame in `vtPaced`, at 4.42 to 4.48 ms back to back (p99 5.68 to 6.14 paced).

Not measured on the iPhone: a real capture, the network, the text by eye
(section 6, item 8), and what the layer modes cost without the reader's
copy. The run is `make-device-streams.sh`, with `PYTHON` set, which makes
the thirteen streams (the nine at 60 fps, the three `pane-tall` at 30 fps as
in the tall run above, and `pane-switch-stream`) and checks the last, then
`run-on-device.sh <device>`, which refuses `streams.json` unless it lists
exactly those thirteen and each one's files are there, with the default 5
rounds: 455 runs, 50 minutes on the iPhone. Before these runs the spike had
built for the iPhone unsigned at 5c1acb22 (the spike's
`results/device-compile-2026-12-06.log`). The run needs the owner's iPhone
paired and unlocked, the git-ignored `phone-app/Local.xcconfig` that names
the signing team in the checkout that builds, and the run's console kept,
since the app prints each run's `RUN` line as it ends.

## 9. Built on parts not built

This draft leans on pieces that do not exist on `main` yet, read in the
code on 2026-12-04:

- **The text terminal.** Decision 5 copies the terminal's routes
  (`POST` then `/<kind>/<id>/ws`, the 30 s attach window, a slot of the
  pairing), and decision 6 counts videos beside four terminals. The phone
  access spec designs `/term`, but the gateway on `main` has no `/term`
  route; the `phone/term-mac` branch is building it. Where it lands
  differently, the video routes follow what lands.
- **Streaming routes on `daemon.sock`.** `Sidebar.route` answers one
  `(status, content type, body)` tuple, so `GET /video-target` cannot be
  one of its routes; only `LeaseListener` streams today, for `/live`
  alone. The target lease is a second streaming path there (decision 1).
- **A lease kind for video.** Lease kinds (`LeaseKind.REQUEST`, `LIVE`)
  and their `SHUTS` rules live in the gateway's `phone_pairing.py`; the
  daemon sees a lease, never its kind. `LeaseKind.VIDEO` is the gateway's;
  the daemon answers `/video-target` on any gateway lease, as it answers
  `/live`, and the gateway opens it only for a video.
- **The daemon's changes**: the tab selection when a target lease opens,
  the refusal of a second phone's tab in a watched window, the
  `FocusMonitor`, and the layout subscription that compares windows, with
  their `changing` lines, the pane rect it builds in the window's points
  and the refusal of a layout section 6, item 1 did not measure
  (decision 1),
  `POST /video-keys` with `type_keys` taking the remote pane rule as an
  argument, and the per-session lock (decision 8), and the watched card's
  mark (decision 10).
- **The capture helper app** (decisions 1, 2 and 13), its signing and
  notarizing step in `release.sh` (decision 13), and the **Video** switch
  (decision 10), all new.

## Open questions

1. **A phone's keyframe request beside the regular keyframe** (decision 3). The
   owner ruled the 2 s period, a tick for every capture whose pane changed, the
   skip on a still pane no phone waits for, and that a phone that fell behind
   waits for the next regular keyframe. This draft proposes keeping a phone's
   request for a keyframe when it joins or finds a gap, at most one a second for
   a capture, which a phone that asked every second could turn into a keyframe a
   second for every watcher: 1.16 Mbit/s with the largest phone-sized
   keyframe of the earlier runs at 342 kbit/s, 144,573 bytes. At the ruled
   1500 kbit/s the largest phone-sized keyframe on the generator was 159,194
   bytes, so 1.27 Mbit/s, and 2.24 Mbit/s with the largest 1600 by 1000 one,
   279,878 bytes, the size a landscape phone's box takes whole (arithmetic),
   and a phone-sized stream with a
   keyframe every second sent 1,297 kbit/s idle and 1,519 scrolling,
   against 765 and 1,521 at the 2 s period (section 6, item 15, measured);
   the gateway's 1 MiB ceiling on a unit bounds it at 8.39 Mbit/s at any
   size (decision 3; arithmetic).
2. **Custody of the release's signing** (decision 13), for the owner to
   decide at the helper's build (ruled 2026-12-04). Where the Developer ID
   Application key and the notary credentials (`notarytool`'s stored
   profile) live, and who holds them: whoever holds the key can sign a
   helper that inherits the Screen Recording grant, a risk decision 13
   states and does not accept. And a development checkout carries no
   notarized helper: whether it builds its own, signed with the same
   identity, or installs the last release's.
3. **The still pane's tick at the bounds** (decisions 3 and 4). On the
   generator, the keyframe of the buffer kept on a still pane, the one a phone
   waiting there gets every 2 s, cost up to about 122 kbit/s phone-sized
   (30,519 bytes), about 551 and 574 kbit/s at 1890 by 3024, idle and
   scrolling (137,628 and 143,422 bytes), over the 342 kbit/s target, and
   about 330 and 345 kbit/s at 3024 by 1890 (82,541 and 86,261 bytes), the
   second just over it. These kept-buffer figures are the largest of ten
   ticks with one seed: the second run repeated the first to the byte, which
   shows the encoder is deterministic, not a second sample. The largest
   regular phone-sized keyframe at 2 s, of the fifteen in each 30 s stream,
   was 83,941 bytes, about 336 kbit/s. At the same bounds the 2 s period
   itself averaged 827 and 736 kbit/s over each 30 s stream for the tall
   pane, idle and scrolling, and 559 and 541 for the wide one (section 6,
   item 10, from the spike's `results/encoder-2026-12-06-run2.log`). At 1500 kbit/s (section 6,
   item 15, generator) the kept keyframe reached 151,316 bytes phone-sized
   idle and 89,973 scrolling, about 605 and 360 kbit/s, 178,605 and 321,816
   at 1890 by 3024 (714 and 1,287 kbit/s) and 224,063 and 336,260 at 3024 by
   1890 (896 and 1,345), all under the 1500 kbit/s target, and 256,828 and
   241,277 at 1600 by 1000 (1,027 and 965 kbit/s); scrolling,
   the kept keyframe was larger than every regular one of its stream,
   89,973 bytes against 87,091 phone-sized and 241,277 against 216,502 at
   1600 by 1000. What a kept keyframe's
   picture looks like was not measured: phone-sized it is 30,496 bytes idle at 342 kbit/s,
   where the idle pane's regular keyframes reach 83,941, and a phone waiting
   on a still pane after the settle window gets that picture with nothing
   after it to sharpen it.

4. **The link a keyframe needs at the bounds** (decisions 3, 4 and 7). To
   arrive within the 500 ms age bound, the largest regular keyframe observed
   at 2 s at 342 kbit/s needs about 1.34 Mbit/s phone-sized (83,941 bytes), 3.14 Mbit/s at
   1890 by 3024 (196,350 bytes) and 1.73 Mbit/s at 3024 by 1890 (108,037
   bytes) (section 6, item 10, from the spike's `results/encoder-2026-12-06-run2.log`; arithmetic); a smaller keyframe
   needs less. At 1500 kbit/s, on the generator, it needs about 2.55 Mbit/s
   phone-sized (159,194 bytes), 4.48 Mbit/s at 1600 by 1000 (279,878 bytes),
   8.17 Mbit/s at 1890 by 3024 (510,548 bytes)
   and 5.53 Mbit/s at 3024 by 1890 (345,451 bytes) (section 6, item 15;
   arithmetic). On a slower link a phone can show one picture per regular
   keyframe, when the keyframes are that large (section 4). On a 1 Mbit/s
   link the worst wait of decision 3 for a phone that fell behind, with the
   largest keyframe observed, is about 3.2 s phone-sized, 4.1 s at 1890 by
   3024 and 3.4 s at 3024 by 1890 at 342 kbit/s, and about 3.8, 6.6 and
   5.3 s at 1500 kbit/s (4.7 s at 1600 by 1000), before the encode, whose measured median decision 3
   gives (decision 3; section 6, item 15; arithmetic).

5. **A flood beyond the settings tried** (decision 3; section 6, item 6). On
   the generator at 30 fps, `DataRateLimits` at 2, 1.5 and 1.25 times the
   target sent nearly the same, 960, 960 and 958 kbit/s phone-sized (the
   last with smaller keyframes, 14,883 bytes against 16,730), 1,617 at
   1600 by 1000 and 5,360 for the tall pane under all three, with nearly
   every slice at QP 51 (slice QPs only), and a frame rate lowered for a
   whole stream cut the rate in proportion: at 15 fps under a limit of 1.5
   times the target the phone-sized flood averaged 506 kbit/s over its
   10 s, under its 513 kbit/s limit and 1.48 times the target, though its
   first and sixth seconds carried 743 and 546 kbit; the 1600 by 1000 pane
   averaged 840 and the tall pane 2,717 (section 6, item 6, from the spike's `results/encoder-2026-12-06-run2.log`).
   A frame rate lowered only
   while frames are large, and any other setting, was not tried. What each
   setting does to the picture is for the owner to judge from the decoded
   frames `measure-encoder.sh` saves beside its log (git-ignored).
6. **The flush at a size change** (section 4; section 6, item 7). On the
   owner's iPhone the spike's display layer took `pane-switch-stream`'s new
   SPS and PPS at frame 300 with no flush in all five `layerPaced` runs: the
   renderer neither failed nor asked for a flush, and the new size showed
   from the read after frame 300 or 301 (the spike's `results/iphone-2026-12-06-run2.json`). Section 4 flushes the layer
   at a `{"size"}` message only if the layer does not take the new format.
   A third run, of that stream alone under a verdict that pairs each
   picture's size with the marker read from it, read `clean` in all 35
   runs: no picture of a frame at or after the change showed the old size,
   and in `layerPaced` the old size showed only on a stale read of frame
   299, though its reads recorded at the change (`picturesAtChange`) saw the
   layer's picture of frame 300 itself in 1 of 5 rounds, one read a frame
   period (section 8, from the spike's
   `results/iphone-2026-12-06-run3.json`).
   Whether five runs of one generated stream, a scaled copy of the same pane,
   are enough to leave the flush out, or the app flushes at every size change
   anyway, is for the owner.

7. **What the live session changes** (section 6, items 1, 2, 5 and 8, measured
   2026-12-07). Each point is ruled (2026-12-07): change detection in
   decisions 2 and 3, the window match and the hidden report in decision 13,
   and the bitrate in decision 3, 1500 kbit/s after its A/B (section 6,
   item 11).

8. **How the gateway knows a frame differed** (decisions 2, 3 and 13). Ruled
   (2026-12-07): the helper marks each access unit `changed` or `settle` in
   a byte beside the keyframe flag, and the still pane's skip counts only a
   `changed` unit strictly after the last keyframe, never the keyframe's
   own mark, so with no phone waiting a tick inside the settle window
   brings the still picture's keyframe only when such a unit came, and on
   a pane that stays still the tick after it is skipped.

9. **What 1500 kbit/s moves** (decisions 3, 4 and 7; section 6, item 15).
   On the generator at the ruled 1500 kbit/s, four things the decisions
   lean on read differently, and this draft changes none of them. The
   scrolling phone-sized stream itself sent 1,521 kbit/s, more than the
   1 Mbit/s link decision 3 works its waits on, so on such a link a
   phone falls behind between keyframes too, not only at them. Idle, the
   5 s period's keyframes were no larger than the 2 s period's (159,185
   against 159,194 bytes phone-sized, both needing 2.55 Mbit/s), so there
   decision 3's size reason for 2 s over 5 s falls away and only the shorter
   wait holds (about 3.8 against 6.8 s on a 1 Mbit/s link); scrolling, they
   were 2% larger phone-sized and 39% larger at 1600 by 1000 (300,244
   against 216,502 bytes, 4.80 against 3.46 Mbit/s), so there it still
   holds. The kept buffer's keyframe outgrew every regular one of its
   stream on a scrolling pane (89,973 against 87,091 bytes phone-sized,
   241,277 against 216,502 at 1600 by 1000), and a still pane's tick costs
   up to about 605 kbit/s phone-sized and 1,027 at 1600 by 1000. The largest unit, 563,740 bytes, is 54% of
   decision 7's 1 MiB ceiling. A real pane sent far less at the same target
   (section 6, item 11: 349 kbit/s at 1180 by 610), so each may not hold on
   a real capture; the build's live check can read real keyframe sizes at
   1500 kbit/s from the helper's manifests (proposed). Ruled (2026-12-10):
   decision 3 keeps working its waits on a 1 Mbit/s link, and the period
   stays 2 s on every pane, idle ones included, for its shorter wait; a
   1.5 Mbit/s link and a 5 s period on idle panes were not taken. On the
   owner's iPhone the generator's scrolling phone-sized stream, 10 s of it
   looped, which sent 1,619 kbit/s, put a
   phone behind on a 1000 kbit/s link 10 to 18 times a minute, 55 of 87
   drops beginning between keyframes rather than just after one, with a worst wait of 3.6 to 6.7 s against the 3.8 s worked out
   (section 6, item 9).

10. **A cap on the bytes in flight** (decision 7; section 6, item 9). On the
    owner's iPhone over a throttled link the gated writer kept the unsent
    bytes in the gateway's queue, but the bytes sent and not yet
    acknowledged reached 279,280 to 515,344, 2.3 to 7.7 s of the rate each
    run carried (arithmetic), and its p99 from record to decode was 3.9 to
    6.1 s at 1000 kbit/s and 12.2 to 13.1 s at 500. Ruled (2026-12-10):
    before the build, a spike measures a cap on those bytes, under the same
    conditioner profiles and the same stream. Two ways, both proposed: a
    small `SO_SNDBUF` on the video socket, or the gateway sending only
    while the bytes the phone has not yet acknowledged, in a message of the
    app's own, stay within a budget. To measure for each: the p99 and worst
    wait against the gated writer's, the rate it leaves a link that is not
    throttled, and, for the socket buffer, whether macOS keeps the size
    set. Where the bytes in flight wait was not measured.
    Measured on one Mac standing in for the phone, a dummynet pipe in the
    conditioner's place (section 6, item 9): a 32 KB budget relayed
    keyframes alone. A 32 KB `SO_SNDBUF`, which macOS kept, had the lowest
    p99, 1.0 to 1.9 s, but delivered 60 to 62% of the uncapped rate at
    1000 kbit/s and relayed 40 to 56% of the units the 131,072-byte budget did
    (326 and 329 against 826 at 1000 kbit/s; 112 and 80 against 201 and 198
    at 500). The 131,072-byte budget delivered 90 to 91% of the uncapped
    rate at 1000 kbit/s and the whole rate at 500, with a p99 of 1.8 to
    2.9 s and no gap between decodes over 1,534 ms. This draft proposes
    the budget at 131,072 bytes, for the rate and the units it relays, the
    acknowledgement being a message the app sends for each unit it
    decodes, as the spike's echo. Still open: a `SO_SNDBUF` of the
    budget's size, not run, which would need no message from the app; the
    figures on the phone itself (the stand-in let the uncapped writer hold
    1.8 to 3.1 times the iPhone's bytes in flight, and has no Wi-Fi); the
    rate the budget leaves a link that is not throttled, arithmetic only
    (the budget times 8 over the round trip, phone decode included;
    loopback's round trip under 1 ms bound nothing); and keyframes over the
    budget: the stream's largest was 90,458 bytes, and the generator's
    largest at 1500 kbit/s is 563,740, a keyframe of an idle 1890 by 3024
    pane (section 6, item 15), behind which a 131,072-byte budget would, by
    its rule, hold the P-frames as the 32 KB budget did here.
