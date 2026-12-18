# Video decode spike

Throwaway. It answers section 5, item 9 of
[the phone access design](../../../docs/superpowers/specs/2026-11-05-phone-access-design.md):
does the app's native H.264 decoder keep up with the video section 7 measured.
The design it serves, and its results, are in
[the phone video design](../../../docs/superpowers/specs/2026-12-04-phone-video-design.md),
section 8.

- `make-streams.sh` builds `Generator/`, a Mac command-line tool that draws
  terminal-like text and encodes it with VideoToolbox's hardware H.264
  encoder, and writes nine 10 s streams and their manifests into
  `App/Streams/`. It captures nothing from the screen.
- `run-simulator.sh <simulator udid> [rounds]` builds the app for the
  Simulator, runs every stream in every mode, and copies `results.json` to
  `results/simulator.json`. It makes the streams first when `App/Streams/`
  has none.
- `run-on-device.sh <device name or udid> [rounds]` does the same on an
  iPhone, signed with the team in `phone-app/Local.xcconfig` under the bundle
  id `com.hexul.agents-sidebar.video-decode-spike`, and copies the results to
  `results/device.json`. It needs a device paired with Xcode, and XcodeGen or a
  `VideoDecode.xcodeproj` generated on another Mac and copied in. It refuses
  to run unless `App/Streams/streams.json`, read with `jq` as the app
  reads it, is one JSON array of exactly the thirteen names of the streams
  `make-device-streams.sh` makes and each one's `.h264` and `.json` are
  there. `STREAMS=<name>,<name>` runs only those of the thirteen, each in
  every mode and round, and passes them to the app as `-streams`; it
  refuses anything but names of lowercase letters, digits and dashes joined
  by single commas, so it and the app read the same list, and a name not
  among the thirteen, and the app one `streams.json` does not list.
  `make-device-streams.sh` first makes the thirteen streams the iPhone run
  of the phone video design's section 6, items 7 and 10, plays: the nine at
  60 fps, the three `pane-tall` at 30 fps, and `pane-switch-stream`, which it
  checks with `check_size_change.py` (it needs `PYTHON` set to the
  interpreter and names no default). Each line it prints should show about 10 s of wall
  time, or the generator fell behind real time.
  The app keeps the phone's screen on while the plan runs, since a phone
  that locks itself suspends the app. Without arguments to the app
  (launched by hand), **Run** starts the plan and the screen lists each
  stream's medians.

The modes: `vtPaced` (VideoToolbox at 60 fps, each frame shown),
`vtFast` (VideoToolbox back to back), `layerPaced` (the display layer
decoding at 60 fps), and four that withhold P-frame 100: `vtLost` and
`layerLost` give every later frame to VideoToolbox or the layer, and
`vtResync` and `layerResync` give nothing until the next keyframe. The
layer modes wait for `isReadyForMoreMediaData` before each frame and read
the marker of the picture the layer shows (`displayedPixelBuffer`, iOS
17.4) one frame period after each enqueue. A frame's marker is its index and a
26-bit check of it as 36 blocks, so a picture that mixes two frames' blocks
reads as corrupt rather than as an earlier frame. Each run records the footprint
at its start and its largest, so a run's own memory is the difference.

`DERIVED_DATA` and `GENERATOR_BUILD` move the build folders out of the
defaults (`$TMPDIR/video-decode-spike-dd` and `Generator/.build`), and
`JOBS` limits xcodebuild's parallel jobs. The generator (`swift run` or
its built binary, with an output folder) first prints whether the hardware
encoder takes each of a few sizes, up to 5120 pixels wide and 4098 tall. `SEED=<n>`
picks its text (1 by default), so a second run draws the same frames, or
others under another seed. `FPS=<n>` sets the frame rate (60 by default),
and `SECONDS=<n>` each stream's length (10 by default), as long as every
frame's index fits the marker's 10 bits. The generator forces one keyframe
halfway; `KEYFRAME_PERIOD=<n>` forces one every n seconds instead. `SIZES` names
the sizes to make, comma-separated (`pane,pane-phone,window` by default,
the streams the app plays); it makes `pane-tall`, a tall pane at 1890 by
3024, the design's largest portrait encode size, only when `SIZES` names it.
It makes `pane-wide`, a wide pane at 3024 by 1890 at the pane's bitrate, and
`pane-switch` (below) only when named too. `WORKLOADS` names the workloads to make (`idle,stream,flood` by
default); a stream's text depends only on its size and workload, whatever
else a run makes. Each run adds its streams to the folder's `streams.json`, so runs
at different settings can fill one folder (`make-streams.sh` empties it
first). `STILL_KEYFRAMES=<n>` lets the pane go still after the last frame and
then, every 2 s, n times, gives the encoder the last frame's buffer again
with `ForceKeyFrame`, as the helper encodes the buffer it kept for a phone
waiting on a still pane; the generator prints their sizes and keeps them out of the stream.
`BITRATE=<bits/s>` sets every stream's `AverageBitRate` target in place of
its size's own (342,000 for a pane, 826,000 for the window); without it
each size keeps its own, as every run before it did.
`RATE_LIMIT_FACTOR=<n>` sets `DataRateLimits` at n
times each stream's target; the generator writes the streams as usual, and
the frame indices in each manifest show any frame the encoder dropped.

`measure-encoder.sh <name>` measures the encoder for the phone video
design's section 6, items 6 and 10: the flood at 30 fps with no limit and
under `DataRateLimits` at 2, 1.5 and 1.25 times the target, and at 15 fps
with no limit and at 1.5 times, each stream's slice QPs and one decoded
frame per stream and setting as PNG (it needs `ffmpeg` and `jq`); then the
keyframes at the 2 s period at 1180 by 738 and both bounds, idle and
scrolling, each followed by ten keyframes of the kept buffer. It writes
everything into `results/<name>`, which it makes new and deletes nothing:
it refuses a name already in `results/`, and any name but one of letters,
digits, dots, dashes and underscores other than `.` and `..`, so a name
can neither leave `results/` nor hand `ffmpeg` a `%` pattern.

`measure-keyframes.sh <name>` measures the keyframes of the phone video
design's section 6, item 15, at the target `BITRATE` names (each size's own
when unset): at 30 fps over 30 s, the regular keyframes at the 2 s period at
1180 by 738, 1600 by 1000 and both bounds, idle and scrolling, each followed
by ten keyframes of the kept buffer; the same two phone-sized panes at periods
of 1, 5 and 10 s; and one keyframe forced halfway into a 10 s stream at both
bounds and for the window. It needs neither `ffmpeg` nor `jq`, and makes
and refuses its folder in `results/` as `measure-encoder.sh` does.
`keyframe_arithmetic.py <log>` (any Python 3) reads such a log and prints, for
each stream, the largest keyframe and the arithmetic the design gives from it:
the link it needs to arrive within the gateway's 500 ms age bound, decision 3's
worst wait on a 1 Mbit/s link, a keyframe a second, and what a kept-buffer
keyframe every 2 s costs.

`check_spike.py` (`python -m pytest -p no:cacheprovider check_spike.py`)
checks that the run scripts refuse what would spoil the iPhone run, each
script run as a copy beside stub tools, and builds `VerdictCheck/` with
`swiftc` against the app's own `App/SizeChangeVerdict.swift` to check the
size-change verdict below.

`marker_model.py` (run it with any Python 3) counts, exactly, the pictures
that mix two frames' markers and still read as a valid index, and how many
check blocks change from one frame to the next; section 8 quotes it.

Ways the Annex B splitter (`App/StreamFile.swift`) can fail, written before
it: a unit with no start code at its head; an empty unit between two start
codes; 3- and 4-byte start codes mixed in one access unit; trailing zero
bytes before a start code taken into the unit before it; emulation-prevention
bytes (`00 00 03`) stripped, which VideoToolbox needs kept; a manifest
offset or length past the stream's end. The first two and the last throw;
the generator writes mixed start codes, and every run checks each decoded
frame's marker against its index, so a unit split wrong shows as a decode
error or a wrong marker.

`SIZES=pane-switch` makes one stream whose size changes mid-stream, as a
phone's new screen would bring (decision 4 of the phone video design): the
1600 by 1000 pane until frame 300, then the same pane scaled to 1180 by 738
by a new compression session, whose first frame is a keyframe with new
parameter sets. `check_size_change.py <stream.h264>` checks such a stream
from its bytes alone, with `ffprobe`: the size of every frame before and
after the change, keyframes at 0 and 300 only, and two different SPS.
Ways the change can fail, written before the stream:

- The generator: the second session's first frame is not a keyframe, or
  carries no SPS and PPS; the generator appends its bytes at the wrong offsets; the
  marker no longer fits the narrower picture. The check script, the
  generator's own keyframe precondition, the splitter and the marker check
  catch these.
- The display layer, given the new format description with no flush: it
  enters its failed state; it asks for a flush
  (`requiresFlushToResumeDecoding`) without failing; it keeps showing the
  old size, scaled or cropped; it shows pictures that mix the two formats;
  it stops taking frames for a while (not ready) or keeps showing the last
  1600 by 1000 picture for many frames after the change.
- VideoToolbox: the session says it can take the new format
  (`VTDecompressionSessionCanAcceptFormatDescription`) and then decodes the
  new frames with errors, at the old size, or with damage; or the app makes
  a new session and the first frame after the change fails.

Each run records the picture sizes it saw and where each first appeared
(`pictureSizes`: a decoded image's in the VideoToolbox modes, the layer's
shown picture in the layer modes, named by the last frame given), and, for
a stream whose manifest names a size change, the corrupt markers read from
the change on (`markerCorruptFromChange`) and, in the layer modes, the
renderer's state over the reads after it (`layerAfterChange`: `rendering`,
or the frame after which it first read failed or asked for a flush). From the
change on it also counts unread markers (`markerUnreadFromChange`), wrong
markers (`markerWrongFromChange`: in the layer modes a read of a frame
never given, a stale read not counted), errors (`errorsFromChange`) and,
in the layer modes, reads that found no picture shown
(`picturesMissingFromChange`), and states `sizeChangeVerdict`: `clean`
only when the last picture size seen is the new one, from the change's frame
on, every size that first appeared from the change's frame on is the new
one, save one that first appeared on a stale read of an earlier frame before
the new size showed (a layer mode names a size by the frame last given, not
the frame shown), every picture whose own marker names a frame at or
after the change is the new size (a stale read of an earlier frame may show the old one), and
every one of those counts, the corrupt markers and the renderer's state are
clean; otherwise `not clean: ` and each reason. It also states those
pictures, each as the frame given, the frame its marker names and its size,
up to the first whose marker names a frame at or after the change
(`picturesAtChange`). A run
whose reads found no picture after the change never saw the new size, so it
cannot be clean. `sessionsMade` says whether VideoToolbox needed a second
session, and `sessionCreateMs` how long each session took to make, kept out
of the decode times. Only `layerPaced` answers whether the layer takes the
change without a flush: `layerLost` withholds frame 100 and its renderer's
state is first read after frame 300, so a failure there may come from the
lost reference. A `clean` verdict judges neither how late after the change
the new size first showed nor a layer that stays on its first new-size
picture: read those from `pictureSizes` and from `layerPaced`'s
`markerStale`.
