# Phone photo: a picture from the phone, typed into a session as its path

Drafted 2026-12-09. The owner ruled the feature's shape on 2026-12-09 (the
four decisions under "Ruled before the draft"), and then the draft's five open
questions (under "Ruled on the open questions"). Everything else here is this
draft's proposal. It works inside the phone access design
(`2026-11-05-phone-access-design.md`, "the phone access spec" below): the
same panel port, the same pinned certificates, the same leases on
`daemon.sock`. Video (`2026-12-04-phone-video-design.md`) comes after this
and is not designed here.

## Ruled before the draft (2026-12-09)

1. A photo can be sent to any agent card, from the card's tray and from the
   terminal view's composer. The Mac types `@<path>` into that session's
   prompt, the way the phone's answers are typed today.
2. The Mac keeps received photos in
   `~/Library/Application Support/agents-sidebar/phone-photos`, folder 0700,
   files 0600, names made by the Mac alone, deleted after 7 days.
3. The phone re-encodes the photo as JPEG and strips location and other
   metadata before it sends it.
4. Photo is built before release 2026.12.1. Video comes later.

This ruling replaces one of 2026-11-08, which had the Mac delete a photo once
it was delivered.

## Ruled on the open questions (2026-12-09)

1. **Targets** (question 2). Claude Code sessions only. A Codex or omp card
   refuses a photo with a reason until what `@<path>` does there is measured.
2. **Folder** (question 1). Check 1 decides. If `@<path>` with the space in
   `Application Support` attaches, the ruled folder stays. If no form
   attaches, photos go to `~/.local/share/agents-sidebar/phone-photos`, with
   the same 0700 folder, 0600 files and 7 days.
3. **A dialog that opens late** (question 3). Right before the stroke, the
   daemon reads the session's state from iTerm2 again, and refuses when a
   dialog or a question is up.
4. **A decode on the Mac** (question 4). None, as recommended.
5. **Vim NORMAL mode** (question 5). Check 4 measures it, and the build takes
   the recommendation that fits the result.

Two decisions below narrow a ruling or ask the owner to look at one again,
and each is under Open questions too. A photo reaches Claude Code sessions
only for now (decision 7, question 2). The folder's path holds a space that
`@` may not take (decision 4, question 1).

## Measured before the build (2026-12-09)

Checks 1 to 4 of section 6, on Claude Code 2.1.340 with its experimental Code
Mode on (the owner's setup), model Haiku 5.5, in a scratch iTerm2 window on
the Harness screen, typed through iTerm2's `async_send_text`. Each photo was
a 256 px solid-colour JPEG of a colour drawn per run, under a Mac-style name,
and each prompt asked for the colour with no tools. A photo "attached" when the
transcript gained an attachment entry of type `file` with image content. The
driver is `.cs/local/phone-photo-checks/drive_photo_checks.py`, beside
`check_photo_live.py`; checks 1 to 3 ran twice (once by hand, once through
the driver) with the same results, check 4 once through the driver.

1. **Check 1.** In the ruled folder, `@<path> ` with the bare space did not
   attach: the transcript had no `file` entry and the model answered NONE.
   `@<path> ` with a backslash before the space did not attach either.
   `@"<path>" `, the path in double quotes, attached, and the model named
   the colour. A bare path with no space, in
   `~/.local/share/agents-sidebar/phone-photos`, attached too. No
   suggestion menu showed after the trailing space in any form. So a form
   attaches with the space, the ruled folder stays, and the Mac types the
   quoted form (decision 2).
2. **Check 2.** Fails. A prompt submitted while the session works reaches
   Claude Code as a `queued_command` attachment, and the `@` mention in it
   is not expanded: no `file` entry, and the model answered NONE. This held
   for the quoted form in the ruled folder and for the bare form in
   `~/.local/share`, so it is how queued prompts behave, not the quotes or
   the folder. Typing the photo mid-turn is harmless; submitting it mid-turn
   loses the image (decision 7).
3. **Check 3.** With the file deleted before Enter, the prompt was sent as
   typed, with the path as plain text, no `file` entry and nothing on the
   screen about the missing file. The model answered NONE.
4. **Check 4.** In vim mode's INSERT mode, the quoted form attached. In
   NORMAL mode, the stroke's first characters ran as vim commands: the prompt
   held `ers/<account>/…/<name>.jpg"`, its head eaten, and the mode had become
   INSERT. A reply of `hello there` typed in NORMAL mode left `there` on a
   new line. Claude Code hands the mode to the statusline command on stdin
   (`"vim": {"mode": "NORMAL"}`) and runs the statusline again within the
   second of each switch (Escape and `i` each measured), and the panel's
   statusline bridge already files that payload whole per claude pid. So the
   recommendation's first branch holds: the daemon refuses a photo and a reply
   while that session's last payload reads NORMAL (decision 7).

## Measured and ruled after the build (2026-12-10)

**Claude Code attaches an `@` mention's file only up to 256 KiB.** Measured
on Claude Code 2.1.340 and 2.1.341 in scratch sessions, with REPL mode on and
off, in the default permission mode and in bypassPermissions, typed through
iTerm2's `async_send_text` into the ruled folder. `@"<path>"` attached a
padded JPEG of 262,143 bytes, a noise JPEG of 253,531 bytes and an 80 KB
solid JPEG of 1932 by 2576 px. It did not attach JPEGs of 262,145, 300,000,
400,000, 508,357, 795,992 and 3,353,314 bytes, nor a real iPhone photo of
1,090,410 bytes (1932 by 2576 px), in a fresh session too. Those went in as
plain text: the transcript had no `file` entry, and the model saw no image.
The cutoff is on bytes, not pixels; nobody tried 262,144 bytes itself.
The checks of section 6 used 256 px solid JPEGs of a few KB, so they never
met it.

**A bracketed paste of the path alone embeds the photo the mention lost.**
`ESC [ 200 ~`, the photo's path with its bare space, `ESC [ 201 ~`, sent
with `async_send_text`, turned the same 1,090,410-byte photo into
`[Image #1]` in the prompt as it arrived, and the user entry gained an
`image` content block. On Claude Code 2.1.319 (2026-11-08) a paste holding
words and the path together was not converted.

The owner ruled, on 2026-12-10:

1. **Default send.** The phone encodes at JPEG quality 0.5 ("25 is way too
   low, keep 50") and never lower. It starts the long edge at 2,576 px and
   steps it down until the filtered JPEG is at most 262,144 bytes. The
   owner's 1932 by 2576 screen photo fits at about 1,568 to 1,800 px at 0.5
   (`sips`: 1,568 px at 50 is 214,054 bytes, 1,800 px at 45 is 241,121
   bytes, 2,048 px at 50 is 338,885 bytes).
2. **Full size.** A switch in the photo menu, off by default and never kept:
   it turns off each time the menu opens. With it on, the photo goes out as
   decision 6 had it: 2,576 px, quality 0.8 down to 0.5, at most 3 MiB.
3. **Full-size delivery.** The Mac pastes the path alone, as one bracketed
   paste. The owner rejected typing the path for the agent to Read.

The build:

- **The Mac picks the route from the bytes it holds** (decision 2). At most
  262,144 bytes, it types `@"<path>" `; over that, the paste. The phone
  sends no new field, so an app built before this takes the route its photo's
  size gives.
- **The floor edge is 1,024 px** (decision 6). The default tries 2,576,
  2,304, 2,048, 1,800, 1,568, 1,400, 1,280, 1,152 and 1,024 px at quality
  0.5. Random noise, the content JPEG compresses worst, fits at 1,024 px when
  the photo is 4:3: from a 4000 by 3000 noise image, ImageIO on a Mac wrote
  174,661 bytes at 1,024 px and 244,581 at 1,152 px. A square of noise does
  not (335,471 bytes at 1,024 by 1,024). A real photo compresses far better
  than noise, so one that is still over 256 KiB at 1,024 px is dense with fine
  detail, which a shorter edge would lose; the phone refuses it with "the
  photo is over 256 KiB even at 1024 px; turn on Full size".
- **The paste goes through `type_keys`**, as one stroke, so every refusal
  of decision 7 and tmux's `synchronize-panes` refusal apply to it as they
  do to the mention.
- **Vim `NORMAL` mode.** The daemon refuses the paste there as it refuses the
  mention, by the same statusline reading (refusal 6). This build did not
  measure what Claude Code does with a bracketed paste in `NORMAL` mode,
  whether it inserts it or runs it as commands: driving a live session was
  outside it. Known limit 3 applies to the paste unchanged.
- **tmux.** A session in an ordinary iTerm2 window running a tmux client has
  the client's terminal as its `tty`, and Claude Code runs on the pane's
  terminal, so `stroke_refusal` refuses a photo there ("the agent is not on
  its terminal"), mention or paste, as it did before; read from the code, not
  run. A pane of iTerm2's tmux integration (`-CC`) carries the pane's own
  terminal and takes a photo. iTerm2's `TmuxGateway.m` (read 2026-12-10)
  sends text there as `send-keys` commands: ESC with `send -H`, letters,
  digits and `+/):,_` with `send -l`, and every other byte, `[`, `~`,
  the space, `.` and `-` included, as a `0xNN` key. For the paste of a
  photo path that is 17 commands in one list. Replayed on tmux 3.8 through a
  control-mode client into a pane that printed each read in hex, the pane read
  the paste's exact bytes in one read, with its bracketed paste mode on and
  off alike. No run measured whether Claude Code joins a paste that arrives
  in more than one read.
- **Codex and omp** stay refused (decision 7): `photo_refusal_in` answers
  "a photo reaches only a Claude Code session" before the daemon picks a
  route.

## 1. Known before the design

Read in the code on 2026-12-09, on `main` at `be5bf4a3`.

- **Typing.** `type_keys` (`sidebar.py:5807-5825`) is the one place the daemon
  types. It asks `typing_refusal` against the last frame, then sends each
  stroke with `session.async_send_text` (`sidebar.py:5820`), checking
  `asker.admits()` before each one, and returns how many landed. A phone's
  Reply goes to `/action` with the verb `prompt` (`sidebar.py:4047-4068`), and
  `act` types it through `keystrokes` (`sidebar.py:745-755`, `5867-5868`),
  which splits a trailing newline off as its own Enter stroke.
- **`/action` answers before it types.** `_action` hands the effect to
  `action_fn` and answers 200 at once (`sidebar.py:4067-4068`), and
  `action_fn` starts `act` as a task (`sidebar.py:6810-6811`). A session that
  went between the answer and the typing is only printed to the Script
  Console (`sidebar.py:5838-5844`). A photo needs the typing's outcome, so it
  cannot ride `/action`.
- **What refuses a prompt.** `prompt_refusal_in` (`sidebar.py:706-717`)
  refuses a row outside AGENTS ("no agent runs there"). Then `prompt_refusal`
  (`sidebar_rules.py:10-31`) refuses a row that has gone, a remote row
  (`REMOTE_NO_REPLY`, "replies do not reach a remote session yet"), a waiting
  one ("it is waiting on you"), an exited one, and one with a program in
  front. A session mid-turn is not refused, since the agent queues what is
  typed. `typing_refusal` (`sidebar_rules.py:65-80`) lets a remote pane take
  one answer key alone (`ANSWER_KEYS`, the digits, `y` and Escape,
  `sidebar_rules.py:7`).
- **Providers.** A pane row's `provider` is `claude`, `openai` for Codex, or
  `omp` (`sidebar.py:5434-5479`, written at `5560`). The app reads a missing
  one as `claude` (`phone-app/App/PanelTray.swift:336`). Keys are measured on
  Claude Code alone (`sidebar.py:691-693`). `codex.py` and `omp.py` only read
  those agents' logs, and neither types anything.
- **Session ids.** A pane row's `session_id` is iTerm2's own
  (`sidebar.py:5547`), shaped like `w0t0p0:<uuid>` in
  `tests/test_phone_panel_requests.py`. This design never parses one. It
  matches one against a frame.
- **Request caps.** `http_wire.parse_request` refuses a declared body over
  `REQUEST_BODY_LIMIT`, 64 KiB, while it reads the head (`http_wire.py:12-14`,
  `76-80`), and `read_body` gives a body 10 s (`http_wire.py:99-104`). The
  phone port refuses the first with 413 `body too large` before it knows the
  route (`phone_ports.py:517-522`), and `daemon.sock` reads each lease's
  request with the same caps (`sidebar.py:4907`). A photo fits neither.
- **What the gateway keeps per phone.** The last snapshot relayed to each
  phone (`phone_ports.py:714-722`), which `POST /term` checks a pane against
  (`phone_ports.py:732-781`). At most 8 forwards in flight per phone
  (`PHONE_FORWARD_LIMIT`, `phone_ports.py:46`, `573-577`).
- **Forget and Off cut a request differently.** A Forget cancels the tasks
  held under that pairing, its forwards among them, and shuts its leases
  (`phone_pairing.py:501-520`). A body read it cuts answers 503 `phone access
  changed` (`phone_ports.py:528-535`). Off tears the ports down
  (`phone_runtime.py:399-409`, `753-767`): the suspension cancels every held
  task (`phone_pairing.py:443-451`), and `PhonePorts.stop` sets `_stopping`
  in the same pass (`phone_ports.py:1016-1017`), so a body read that Off cuts
  ends with no answer (`phone_ports.py:531-532`).
- **A refused request's body is read first.** `_refuse` reads a declared body
  before it answers (`phone_ports.py:1008-1014`), for peers refused before
  admission too (`phone_ports.py:506-516`).
- **An unknown route on the daemon answers the page.** `Sidebar.route` falls
  through to the page's HTML with 200 (`sidebar.py:3990-3991`), so a daemon
  without a photo route would answer one with 200. Presence refuses every
  lease while the two ends' `PROTOCOL` differ (`phone_link.py:21`,
  `sidebar.py:4917-4923`).
- **A folder of the user's alone.** `phone_link.checked_link_dir`
  (`phone_link.py:35-54`) makes its folder 0700 and refuses one that is a
  link, another user's, or of another mode. Tests point every such folder at
  their own (`tests/conftest.py:127-144`).

Claude Code, documented and measured:

- **Documented** (`code.claude.com/docs/en/common-workflows`, "Reference files
  and directories", read 2026-12-09). `@` includes a file "without waiting for
  Claude to read" it, file paths "can be relative or absolute", typing `@`
  opens a suggestion menu, and two mentions in one message are written
  "@file1.js and @file2.js". "Work with images" lists an image path among the
  ways to add an image. The page does not say how to write a path with a
  space.
- **Measured 2026-11-08 on Claude Code 2.1.319**, with random solid-colour
  JPEG and PNG files under neutral names, transcripts checked. `@<path>` then
  Enter reads the file at submit, about 20 ms after Enter, and the transcript
  gains an attachment entry (`"type": "file"` with image content). Those
  files were a few KB; on 2026-12-10 a file over 256 KiB was not attached at
  all ("Measured and ruled after the build"). A file
  deleted right after Enter is lost with no message. Once an image is in the
  transcript, resuming needs no file. A path typed without `@` is stored as
  text and read only if the model calls Read on it.
- **Unmeasured** when drafted, and measured since (above, "Measured before
  the build"): `@` with a path that holds a space, `@` typed through
  iTerm2's `async_send_text`, and a file missing at submit.

The Claude API (`platform.claude.com/docs/en/build-with-claude/vision`, read
2026-12-09) downscales an image whose long edge passes 2,576 px on Claude 4.7
and later, and 1,568 px on other models. Its Request limits section gives one
image at most 10 MB of base64 on the Claude API and on Claude Models on
Google Cloud (Google managed), and 5 MB on Amazon Bedrock. Its platform notes
give the Google-managed platform 5 MB too. Codex
(`learn.chatgpt.com/docs/codex/cli`, read 2026-12-09) documents an image only
as `--image` at launch or a paste into its composer.

macOS's ImageIO, measured 2026-12-09 on macOS 27.2.1 with `sips-316`, on a
1024 by 1024 JPEG that `sips -s format jpeg` made from a PNG:

| Input | `sips -g pixelWidth -g pixelHeight -g format` | `sips -s format png --out <file>` |
|---|---|---|
| the whole JPEG, 77,005 bytes | exit 0, 1024 by 1024, `jpeg` | exit 0 |
| its first half | exit 0, 1024 by 1024, `jpeg` | exit 0 |
| eight `FF` bytes written at three quarters | exit 0, 1024 by 1024, `jpeg` | exit 0 |
| a PNG named `.jpg` | exit 0, `png` | not run |
| 4,096 random bytes named `.jpg` | exit 0, `jpg`, width `<nil>` | exit 13 |

ImageIO decodes a cut or damaged JPEG without complaint, `-g` exits 0 on
noise, and `--out /dev/null` fails with exit 13, since `sips` renames a
temporary file onto its output. The same conversion wrote an APP1 `Exif` and
an APP13 `Photoshop 3.0` segment into a JPEG made from a PNG that carried
neither, so ImageIO's JPEG writer adds metadata of its own.

## 2. Decisions

### 1. One route, from both places

`POST /photo` on the panel port serves the card's tray and the terminal
view's composer alike. Both name the card's session, and the Mac types
through `type_keys` into that iTerm2 session, as ruled. The composer does not
type the path through its own terminal socket, because the phone would then
build the typed text, and the path is the Mac's (decision 4). The terminal
view shows the typed path anyway, since it shows the same pane.

### 2. What is typed: `@"<path>"` and one space, or a paste of the path, never Enter

Changed for **Send photo** on 2026-12-20 by [the photo send design](2026-12-20-phone-photo-sends-design.md):
it now submits after the photo. The camera's **Put in prompt** still never presses Enter.

For a photo of at most 262,144 bytes, the Mac types `@`, the photo's
absolute path in double quotes and one space, as one stroke
(one `async_send_text`). For a larger photo, which Claude Code would not
attach from a mention ("Measured and ruled after the build"), the stroke is
the path alone inside one bracketed paste: `ESC [ 200 ~`, the path, `ESC [
201 ~`, with no quotes and no space after it. The daemon reads the photo's
size with `os.stat(..., follow_symlinks=False)` through the held folder. It never goes through
`keystrokes`, and it never types Enter.

- **The space.** Claude Code's documentation separates two mentions with a
  space ("@file1.js and @file2.js"), and typing `@` opens its suggestion
  menu. Without the space, the owner's first word would run on into the path
  and name another file. The space ends the mention. Whether it also closes
  the menu, so that the owner's Enter submits rather than picks a suggestion,
  is check 1 (section 6). Measured: no menu showed after it.
- **The quotes.** The ruled folder's path holds a space. Check 1 found that
  `@` stops at a bare space or a backslashed one and takes the whole path
  only in double quotes.
- **No Enter.** The owner adds words and submits. Enter also confirms a
  dialog, and a photo must never confirm one.
- **One stroke.** A single write keeps two photos to one session from
  interleaving, since each lands whole.

The text is built only from the Mac's folder and the Mac's name. The home
folder's path comes from the account, not from the phone, so the daemon
checks it too: before it types, it refuses a path that holds a byte under
0x20, 0x7F or a double quote, which would end the quoted mention, with 500 `the photo folder's path cannot be typed`, and logs the
offending byte's position. The gateway relays that and deletes the file. The
paste takes the same check: an ESC in the path would end the paste early.

### 3. The gateway holds the bytes, and the daemon gets a name

The phone gateway reads the photo, checks it and writes it, then asks the
daemon on a lease to type it, sending only the session and the Mac-made name.
The daemon never reads photo bytes.

- The gateway is already the process that faces the phone, with the TLS, the
  admission and the per-phone caps.
- `daemon.sock` keeps its 64 KiB cap and its 10 s body read.
- The daemon runs inside iTerm2's Python runtime and draws the panel. A
  check of a 3 MiB body there would hold its loop.

The alternative it beat: forwarding the body to the daemon over the lease,
which would raise `daemon.sock`'s cap for every request.

For one upload, the gateway goes through these steps in order, and the first
refusal ends it:

1. **Head.** The head is read with the photo's ceiling only when its request
   line is `POST /photo` on the panel port (decision 9). The peer is admitted
   as today. `phone.admit_request` gains a `PHOTO` route kind whose content
   type must be `image/jpeg` exactly once (415). Phone access must be active
   (503 `phone access is suspended`), and the length must parse (400), be at
   least 1 (400 `no photo`) and stay under the ceiling (413).
2. **Place.** The phone's one photo place is taken (409).
3. **Body.** The body is read within 60 s. A cut body gets no answer; a
   Forget answers 503 and Off answers nothing (section 1).
4. **Asker.** `FromPhone` must still admit (503).
5. **Session.** The query is parsed (400 `malformed session`), and the
   session must be an AGENTS row of the last snapshot relayed to this phone
   (404 `no such session`).
6. **Bytes.** `check_jpeg` walks the body (422, decision 5).
7. **Forward place.** The phone's forwards must be under 8 (503 `too many
   requests from this phone`). One is counted from here to the daemon's
   answer.
8. **Folder.** The folder is opened and checked (500), swept, and summed
   (507 `the Mac's photo folder is full`).
9. **Write.** `asker.admits()` is read right before the write (503), then
   the file is written (507 `the Mac's disk is full`, or 500).
10. **Type.** The gateway sends `/type-photo` on a lease and relays the
    answer (decision 8).

### 4. The folder and the names

The folder is the ruled one,
`~/Library/Application Support/agents-sidebar/phone-photos`
(`phone_photo.PHOTO_FOLDER`, built from `Path.home()`). Its path holds a
space, which `@` takes only inside double quotes (check 1), so the ruled
folder stays and decision 2 types the quoted form.

- **Open.** At each use the gateway opens the home folder, then each of
  `Library`, `Application Support`, `agents-sidebar` and `phone-photos` in
  turn through the one before it (`dir_fd`), each with `O_RDONLY |
  O_DIRECTORY | O_NOFOLLOW`, so a link at any of the four refuses the open.
  `agents-sidebar` and `phone-photos` are made when absent, 0700 and then
  `fchmod`, since `mkdir` passes through the umask, as `checked_link_dir`
  does. Both must then pass `fstat` as directories of this user with mode
  exactly 0700. Every file operation after that goes through the folder's
  descriptor, so the folder cannot be swapped between the check and the
  write.
- **Names.** 20 letters from `a` to `z`, drawn with `secrets.choice`, then
  `.jpg`: 94 bits, with no digit, so the name holds no key that picks an
  option in a dialog (decision 7, question 3). The time a photo came is the
  file's mtime, not part of its name.
- **Write.** `os.open(name, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0o600,
  dir_fd=folder)`, `fchmod` 0600, the whole body, then close. A name that
  exists already fails the upload with 500. Nothing is overwritten, and no
  second name is tried.

### 5. What the Mac checks on arrival

The Mac trusts neither the phone's stripping nor its content type. The
gateway walks the JPEG's structure in pure Python, in
`phone_photo.check_jpeg(body)`, a function of the bytes alone, and refuses
anything outside one shape, the shape the app sends (decision 6). It never
repairs a photo.

1. The body starts with SOI (`FF D8`).
2. Segments follow, each `FF` and a marker, with a length that fits in the
   body. Only these may come before the scan: APP0 whose data starts
   `JFIF\0`, at most one; APP2 whose data starts `ICC_PROFILE\0`, at most
   64 KiB of them in all; DQT, DHT and DRI; and exactly one SOF0, 8-bit, with
   1 or 3 components and a width and height from 1 to 2,576 px.
3. One SOS comes after the SOF0, a DQT and a DHT, and names every component.
4. Past the scan's header, every `FF` is followed by `00` or a restart marker
   (`D0` to `D7`), until `FF D9`, which are the body's last two bytes.

Anything else is refused with 422 and the words in the matrix. APP1 (Exif,
XMP), APP13 (IPTC), COM and every other APPn count as metadata. A
progressive or other SOF is not baseline. A second scan, a missing end and
bytes after the end each have their own words. The walk makes no picture and
runs no decoder.

No decoder runs on the Mac at upload, `sips` included. In the measurements
above, ImageIO took a cut JPEG and one with damaged scan data without
complaint, so a decode would catch only what the walk already refuses. It
would also run Apple's native image decoder over bytes from the network, at a
moment when nothing else on the Mac does. Claude Code reads the file when the
owner submits, and whether it decodes the file to resize it is unmeasured.
Question 4 asks the owner to confirm.

### 6. The phone's re-encode

- **Picker.** A menu with a **Full size** switch, off each time the menu
  opens, then **Take Photo** (`UIImagePickerController` on the
  camera, offered only when `isSourceTypeAvailable(.camera)`) and **Choose
  Photo** (`PhotosPicker`, images only, one at a time). PhotosPicker runs
  outside the app's process and needs no photo library permission. The camera
  already has `NSCameraUsageDescription` for the QR scan
  (`phone-app/Info.plist:25-26`), and its text gains the photos.
- **Encode.** `CGImageSourceCreateThumbnailAtIndex` with
  `kCGImageSourceThumbnailMaxPixelSize` 2,576,
  `kCGImageSourceCreateThumbnailWithTransform` and
  `kCGImageSourceCreateThumbnailFromImageAlways`, then `CGImageDestination`
  JPEG with no properties: at full size at quality 0.8, by default at 0.5
  with the long edge stepped down (Size). The transform puts the orientation
  into the pixels, since no Exif carries it. 2,576 px is the long edge
  that Claude 4.7 and later keep, and the API downscales anything longer.
- **Strip.** ImageIO's writer adds segments of its own (section 1), so the app
  then filters the bytes with the same allow-list the Mac checks, in Swift
  (`PhotoSegments` in `phone-app/Sources/PhonePairing/`), and sends only a
  result that passes. The Mac's check and the app's filter read the same
  fixture files (section 7).
- **Size.** By default, at most 262,144 bytes, the most Claude Code attaches
  from a mention: at quality 0.5 the app tries a long edge of 2,576, 2,304,
  2,048, 1,800, 1,568, 1,400, 1,280, 1,152 and 1,024 px in turn, and past
  1,024 px it says "the photo is over 256 KiB even at 1024 px; turn on Full
  size". At full size, at most 3 MiB (3,145,728 bytes). Its base64, 4,194,304
  bytes, is under 5 MB, the smallest limit for one image that the vision page
  gives (section 1). Over that, the app encodes again at 0.7, 0.6 and 0.5,
  and past 0.5 it says "the photo is too large to send". The sizes a camera
  photo reaches are check 5.
- **Memory only.** The app writes no copy to disk. It keeps the encoded bytes
  while the toast stands, for the Retry that toasts offer only to a request
  that never reached the Mac (`PanelActions.resends`,
  `phone-app/App/PanelActions.swift:122-123`).

### 7. Which sessions take a photo

The daemon types a photo only into a Claude Code session on this Mac that
would take a prompt now. In this order, it refuses:

1. a row the daemon no longer lists, or whose iTerm2 session has gone: 404
   `the session has gone`;
2. a row outside AGENTS: 409 `no agent runs there`;
3. a remote row (`host` set): 409 `the photo stays on this Mac; <host> cannot
   read it`;
4. a `provider` other than `claude` or none: 409 `a photo reaches only a
   Claude Code session`;
5. what `prompt_refusal` refuses, in its own words: waiting on you, exited,
   or a program in front;
6. a session whose last statusline payload reads vim NORMAL mode: 409
   `its prompt is in vim NORMAL mode; press i there first` (check 4). The
   same refusal joins `prompt_refusal`, so a reply typed from the phone gets
   it too. With no payload that names the mode, a photo gets 409 `vim mode is
   on and its prompt's mode is unknown` while Claude Code's settings turn vim
   mode on, and 409 `Claude Code's settings could not be read` when the daemon
   cannot read them;
7. right before the stroke, the session's `user.claudeState` read from
   iTerm2 again: 409 `it is waiting on you` when it reads waiting, a dialog
   or a question that opened since the last rebuild (question 3's ruling).

A session mid-turn takes the photo, and the text waits in Claude Code's
prompt as anything typed there does. Check 2 found that a prompt the owner
submits during the turn reaches Claude Code as a queued command whose `@` is
not expanded, so the image is lost. The build keeps the typing open mid-turn,
since the owner may submit after the turn ends, and the toast and the docs say
to send once the turn has ended. Whether to refuse a photo mid-turn instead is
the owner's call; no ruling covers it yet.

- **Remote panes.** Refused. The path names a file on this Mac, so the agent
  on the other machine would get a path to nothing there. Copying the photo
  over would need a destination and a login on that machine, which the panel
  does not hold, and `typing_refusal` already refuses text into a remote pane.
- **Codex and omp.** Refused for now, which narrows the ruling's "any agent
  card". Codex documents an image only as `--image` or a paste (section 1),
  and nothing records what `@` or a typed path does in Codex or omp. There,
  `@<path>` would leave a path the agent may read as text or not at all.
  Question 2.
- **A dialog that opens late.** The checks read `self.latest`, the last
  rebuild. A question or a permission prompt that opened since then would
  take the typed characters as keys, and a digit picks an option there. The
  Mac-made name has no digit, but the home folder's name may. As ruled on
  question 3, the daemon reads `user.claudeState` again right before the
  stroke (refusal 7).

### 8. The daemon's step: `POST /type-photo` on a lease, answered once typed

After the gateway has written the file, it sends `POST /type-photo` on a
lease of its own. The lease is held under the phone's pairing as every
forward is (`phone_ports.py:578-582`) and counts among the phone's 8
forwards. The body is `{"session_id": "<the session>", "photo": "<the
name>"}`, `application/json`, with those two keys and no other.

- The daemon answers it only for a `FromGateway` asker
  (`sidebar.py:4676-4700`). The page's loopback port refuses it with 404
  `not found`, and no phone port lists it (`phone.ROUTES`,
  `phone.py:126-136`).
- `Server.answer` (`sidebar.py:4419-4446`) runs each route to a tuple, on the
  loop or a thread. This route awaits `type_keys` instead, on the loop, under
  the lease's held tasks, so the lease's end cancels it.
- The name must match `[a-z]{20}\.jpg`, and `lstat` through the folder's
  descriptor must find a regular file of this user with mode 0600. Otherwise
  the answer is 409 `no such photo`.
- Then come decision 7's refusals, then one stroke. When `type_keys` returns
  1, the answer is 200 `{"typed": true}`. When it returns 0, the answer is
  503 `phone access changed` if the asker no longer admits, and otherwise 409
  with `typing_refusal`'s words.
- The stroke goes through `iterm2.rpc`, which returns iTerm2's reply to the
  write, as an answer's keys do. A reply of `SESSION_NOT_FOUND` (a pane that
  closed after the daemon read its state) is 404 `the session has gone`; any other status,
  or an error reply, is 409 `iTerm2 refused the stroke: <status>`. Either way
  the pane holds no path. A stroke with no reply within `ANSWER_KEY_SECONDS`
  (10 s) may be in the prompt, so its answer is 504 `iTerm2 did not answer
  the stroke within 10 s; look at the pane`, a status no refusal uses.
- `phone_link.PROTOCOL` goes from 1 to 2. A daemon without this route answers
  it with the page and 200 (section 1), so a gateway of this design must never
  meet one, and presence refuses leases while the numbers differ. The gateway
  also counts a reply as typed only when it is exactly 200,
  `application/json` and `{"typed": true}`.

The file's fate follows one rule. Until the gateway has sent `/type-photo`,
any failure, a cancellation included, deletes the file. Once it has sent it,
only a refusal the daemon answered deletes the file, since the daemon refuses
only when the pane holds no path: before it types, or when iTerm2 answered
that it did not type the stroke. Anything else after the send keeps the file
for the sweep, since the stroke may have landed: a lease that ended, no reply
within 30 s, the daemon's 504 for a stroke iTerm2 did not answer, or a Forget
or Off that cancelled the forward. The gateway never sends
`/type-photo` twice for one upload, so a lost answer never types twice.

The phone hears 200 `{"ok": true}` on `{"typed": true}`, the daemon's status
and words on a refusal, and 503 `the panel stopped answering` or 504 `the
panel did not answer` on a lost answer, as a forward does
(`phone_ports.py:604-652`). The daemon's 504 reaches the phone as that same
504 `the panel did not answer`, and the gateway's log keeps the daemon's
words.

### 9. Limits

- **Size.** The body is 1 to 3,145,728 bytes. `http_wire.parse_request` and
  `read_head` take the ceiling as a function of the request line. The panel
  port gives `POST /photo` the photo's ceiling, and every other route, the
  pairing port's included, keeps `REQUEST_BODY_LIMIT` and its 413 `body too
  large`. `_refuse` reads a declared body only up to `REQUEST_BODY_LIMIT`.
  Above that it answers with `Connection: close` and reads nothing, so a peer
  refused before admission never makes the gateway read 3 MiB. `read_body`
  takes its deadline as an argument: 60 s for a photo, which is 3 MiB at
  0.42 Mbit/s, and 10 s for the rest, as now.
- **One per phone.** A phone sends one photo at a time. The gateway takes the
  place before it reads the body, with no await between the check and the
  take, and frees it when the upload's answer is written. A second upload gets
  409. Memory per upload is its body, so at most 3 MiB per paired phone.
- **The folder.** At most 1 GiB and 2,000 photos, counted at each upload
  from the sweep's own scan, in the same job as the write. Past either, the
  answer is 507 `the Mac's photo folder is full`.
- **The rest.** The 8 forwards and the caps on connections not yet admitted
  (16 per address, 4 per source) bound a paired phone as before.

### 10. The sweep

The gateway deletes photos older than 7 days (604,800 s by mtime) at its
start, every hour while it runs, and at the start of each upload. It sweeps
whatever the phone access setting says, since launchd keeps the gateway
running. It lists the folder through its descriptor, runs `lstat` on each
entry, and deletes only regular files whose name matches the Mac's pattern.
Any other entry, a link included, stays, and the gateway logs it once per run.
A file with a future mtime stays until 7 days after that mtime.

The 7 days cover the folder alone. An image the owner submitted is in Claude
Code's transcript, which keeps it after the file goes (measured 2026-11-08).
`uninstall.sh` removes the folder.

### 11. The app

- **Tray.** A **Send photo** tile, with the `camera` symbol and the hint "put
  a photo into its prompt; you add the words and send". It opens a
  half-height sheet with the **Full size** switch, tinted the panel's orange,
  and **Take Photo** and **Choose Photo** rows of 44 pt. The tray offers it
  where the Mac would type: `provider` `claude` or none, no `host`, not
  waiting, not exited, nothing in front. `PanelTileAction.offered`
  (`phone-app/App/PanelTray.swift:308-360`) places it after Context. The Mac's
  refusal stays the authority.
- **Composer.** A camera button left of the field in `TerminalScreen`, with the
  same menu, naming the card's session. `PanelTray` passes `row.sessionID` to
  the terminal it opens. The terminal is a full-screen cover
  (`PanelTray.swift:136`) and the toasts are drawn on the panel beneath it
  (`PanelScreen.swift:90`, `146`, `171`), so the composer shows the photo's
  state itself, in a line above its controls, with the toast's words: the
  percentage while sending, the typed line on 200, the Mac's words on a
  refusal. The terminal closes when the app leaves the foreground
  (`TerminalScreen.swift:33-35`). The Simulator test checks that choosing a
  photo does not close it.
- **Toast.** The subject is the card's label and the action is `Photo`. While
  the photo is out, the toast reads `sending photo 40%`, from the bytes the app
  has written. On 200 it reads `photo typed; add your words and send`. On a
  refusal it shows the Mac's words, as every toast does. Retry appears only
  where toasts already offer it.
- **Then.** From the tray, the Reply field sends the owner's words and Enter
  (`PanelTray.swift:541-546`). In the terminal, the composer does
  (`TerminalComposer.swift:16-24`). Either one submits the prompt with the
  photo.

## 3. The authorization matrix, new rows

For the panel port, beside the phone access spec's matrix:

| Port | Route | Client certificate | Notes |
|---|---|---|---|
| panel | `POST /photo?session=<id>` | a live pairing's | `Content-Type: image/jpeg`, exactly one. The body is the JPEG, 1 to 3,145,728 bytes, read within 60 s. The query is exactly one `session`, percent-decoded, 1 to 256 printable ASCII characters, naming a row of the AGENTS group in the last snapshot relayed to this phone. Phone access must be active and the pairing live, read right before the file's write, as `/term`'s input is, and again by the daemon before its stroke. One photo per phone at a time. Refused: 415 `expected image/jpeg`; 413 `body too large`; 400 `no photo` for an empty body; 400 `malformed session`; 404 `no such session`; 409 `this phone is already sending a photo`; 422 `not a JPEG`, `the photo carries metadata (<marker>)`, `the photo is not a baseline JPEG`, `the photo is larger than 2576 pixels`, `the photo is cut short`, `the photo has bytes after its end`, `the photo has more than one scan`, `the photo's structure is broken at byte <n>`; 503 `phone access changed`; 503 `too many requests from this phone`; 507 `the Mac's photo folder is full` and `the Mac's disk is full`; 500 `the Mac's photo folder is not safe to write` (the gateway's log says why) and `the photo could not be written`; the daemon's refusals of decisions 2, 7 and 8, relayed; 503 `the panel is not running` or `the panel stopped answering`; 504 `the panel did not answer`. A body cut short gets no answer, as on every route |
| panel | `POST /type-photo` | | Not found. The gateway's own request on a lease, never a phone's |

`daemon.sock` gains `POST /type-photo`, answered only on a gateway lease
(decision 8). The local listener refuses it to the page.

## 4. Failure modes, written before the code

Where a mode names a decision, the decision says how.

- **Disk full.** The write raises `ENOSPC`. The gateway removes what it wrote,
  answers 507 `the Mac's disk is full`, and logs the OS's words.
- **Folder missing.** The gateway makes it at the upload, with its parent,
  0700.
- **Folder of the wrong mode or owner.** Refused with 500 `the Mac's photo
  folder is not safe to write`, with the mode or owner in the log. The Mac
  does not change a folder it did not just make.
- **A link planted at the folder or a parent.** The walk from the home
  folder opens each part with `O_NOFOLLOW` (decision 4), so the open fails
  (`ELOOP` or `ENOTDIR`), refused as above.
- **A name collision.** `O_EXCL` fails, the answer is 500, and nothing is
  overwritten. At 94 bits, only a planted file makes one.
- **An upload cut mid-body.** No answer, nothing written, and the phone's
  photo place is freed. The app reads a dropped connection as a failed send.
- **A second upload while one is typing.** From the same phone, 409. From
  another phone, or a Reply to the same session, each lands as one whole
  stroke in arrival order.
- **Phone access turned off mid-upload.** During the body read, the
  connection ends with no answer and nothing is written (section 1). Before
  the send, the write's cancellation deletes the file. After the send, Off
  shuts the lease, the daemon's asker stops admitting before the stroke, and
  the gateway keeps the file for the sweep (decision 8).
- **The pairing forgotten mid-upload.** During the body read, 503 `phone
  access changed` and nothing written. After that, as Off: the forward is
  cancelled with its lease, and the file follows decision 8's rule.
- **The session gone between upload and typing.** 404 `the session has
  gone`, and the gateway deletes the file.
- **The session waiting, exited, remote or not Claude Code by the time of
  typing.** 409 in decision 7's words, and the file is deleted.
- **A dialog opened since the last rebuild.** Decision 7's refusal 7 reads
  the state again right before the stroke; one API round trip stays open.
- **The daemon's answer lost.** The file stays, nothing is sent again, and the
  phone gets 503 or 504 and does not retry on its own.
- **iTerm2 refuses or does not answer the stroke.** A pane that closed after
  the daemon read its state answers the write `SESSION_NOT_FOUND`: 404 `the
  session has gone`, and the gateway deletes the file. Any other refusal is
  409 `iTerm2 refused the stroke: <status>`, and the gateway deletes the file. No reply within 10 s is the
  daemon's 504: the path may be in the prompt, so the file stays for the sweep
  and the phone gets 504 `the panel did not answer` (decision 8).
- **A daemon from before this design.** Presence refuses every lease while
  `PROTOCOL` differs, so phone access waits for the update. A reply that is
  not exactly `{"typed": true}` never counts as typed.
- **The sweep deletes a file a prompt still names.** A prompt left unsent for
  7 days names a file that is gone. What Claude Code then shows is check 3.
  The expected result, unmeasured: no image, and the path as plain text.
- **A file deleted right after Enter.** Lost with no message (measured
  2026-11-08). The 7 days keep the Mac from doing this.
- **The gateway dies between the write and the stroke.** The file stays until
  the sweep, and the phone's connection drops.
- **Claude Code's vim mode, in NORMAL mode.** The typed characters run as
  vim commands (check 4), for a reply as for a photo. Refused while the
  session's last statusline payload reads NORMAL (decision 7). With no payload
  of the agent's own process (no statusline bridge, or no render since the
  agent started), the panel reads no mode. A photo is then refused while
  `editorMode` in Claude Code's user settings (`~/.claude/settings.json`) is
  `vim`, and while the daemon cannot read those settings; nothing refuses a
  reply on it, and the docs say a reply needs INSERT mode there. The daemon
  does not read an editor mode that a project's own settings set.
- **A prompt submitted mid-turn.** Its image is lost and the path goes as
  text (check 2). The toast and the docs say to send once the turn ends.

## 5. Security review

- **Injection into the typed text.** The text is `@"`, `PHOTO_FOLDER`, `/`,
  the Mac-made name, `"` and a space. The phone supplies no byte of it. The session id
  the phone sends picks the pane. The gateway checks it against the phone's
  last frame and the daemon against its own rows, and it is never typed. The
  daemon refuses a folder path with a control character or a double quote.
- **Path traversal.** The phone never names a file. The gateway reaches the
  folder by a walk that follows no link (decision 4). The daemon takes only a
  name of `[a-z]{20}\.jpg` and reads it through the folder's descriptor with
  `lstat`, so a link there is never followed. The sweep never follows a link
  either.
- **Resource exhaustion.** 3 MiB per body, 60 s per body, one upload per
  phone, 1 GiB in the folder, 7 days on disk, and the existing caps on
  forwards and connections. The walk is linear in the body and allocates
  nothing per byte.
- **Metadata leaks.** The app strips, and the Mac refuses any photo with a
  segment outside its allow-list rather than trusting the app. ICC profiles
  stay, since they describe colour. The gateway logs the name, the size and
  the session id's first 8 characters, never the bytes. What leaves the Mac is
  what Claude Code sends when the owner submits.
- **Parsers.** No image decoder runs on the Mac at upload (decision 5). The
  walk is pure Python over a bounded buffer.
- **What a malicious paired phone can do with this route.** A paired phone
  can already type any text and Enter into a Claude Code session through
  `/action` (`phone.py:131-135`), which is more than this route gives. Beyond
  that, it can keep up to 1 GiB of JPEG-shaped bytes on the Mac for 7 days.
  It can also put a picture of its choosing in front of the model once the
  owner submits a prompt that holds the path, for example a picture of written
  instructions. It cannot choose the file's name or folder, write outside the
  folder, type a control character or Enter through this route, reach a
  remote pane or a Codex or omp session through it, or read a photo back,
  since no route returns one.

## 6. Checks before and during the build

Each result goes into this spec, with its date, before the code that depends
on it.

Checks 1 to 4 run before any code, on the owner's Mac, with iTerm2 and
a real Claude Code session whose version is recorded. They need no server and
no network: the script talks to iTerm2 through its Python API, as the daemon
does.

1. **`@` through iTerm2, in the ruled folder.** From an iTerm2 Python script,
   send `@<a JPEG in the folder> ` with `async_send_text` into an idle
   session, then words and Enter. It passes when the transcript holds the
   image attachment entry and the screen showed no suggestion menu after the
   space. If the space in `Application Support` breaks the mention, try
   `@"<path>"` and a backslash before the space, and stop for question 1 if
   neither attaches.
2. **During a turn.** As 1, typed while the session works and submitted while
   it still works. It passes when the queued prompt's turn holds the
   attachment.
3. **A missing file.** As 1, with the file deleted before Enter. Record the
   prompt, the screen and the transcript.
4. **Vim mode.** As 1, in a session with Claude Code's vim mode on, once in
   INSERT mode and once in NORMAL mode. Record what the prompt holds after
   the stroke. A reply typed from the phone is checked the same way, since it
   meets the same mode.

Check 5 runs on the owner's iPhone once the app's encode path is written and
before the upload is. Check 6 runs once the route is built, before the
release.

5. **The iPhone's encoder.** Run the app's encode path over 20 camera photos
   and 5 screenshots, a HEIC with GPS among them, and record each output's
   size and markers. It passes when every output passes `check_jpeg` after the
   app's filter, none passes 3 MiB, and no APP1 remains.
6. **The upload's time.** Send one 3 MiB photo over the tailnet on cellular,
   to confirm that 60 s holds with room.

Checks 1 to 4 used JPEGs of a few KB, under the 256 KiB an `@` mention
attaches. The size checks of 2026-12-10, the mention cap and the paste, are
in "Measured and ruled after the build". Check 5 now passes when a default
send is at most 262,144 bytes and a full-size one at most 3 MiB.

## 7. Tests

Gateway tests open local sockets, so they run on a workhorse through `wh`,
never on the owner's Mac. Each gateway case drives the real panel port over
real sockets with real TLS, as `tests/test_phone_terminal_socket.py` does,
with the real gateway and daemon link. The daemon side is built as
`panel_actions_e2e.py` builds it (`phone-app/UITests/panel_actions_e2e.py:513-532`):
the real `Sidebar`, `Server`, `LeaseListener` and `Bridge`, so `/type-photo`
runs the real refusals and the real `type_keys`. iTerm2 is the stand-in
`Panes`, which record each write, the stroke's through `iterm2.rpc` (`panel_actions_e2e.py:101-125`).
The page's other route functions, which a photo never reaches, stay the
stand-ins those tests pass. The folder is the test's own through
`tests/conftest.py`, as every daemon folder is.

- **The route, end to end** (`tests/test_phone_photo.py`). A fixture photo
  sent by a paired phone lands once in the folder, byte for byte, with mode
  0600 in a folder of 0700. The stand-in pane receives exactly
  `@"<folder>/<name>" ` in one write and nothing else, and the answer is 200
  `{"ok": true}`. A photo of 262,144 bytes gets that stroke, and one of
  262,145 bytes gets `ESC [ 200 ~<folder>/<name>ESC [ 201 ~` instead.
  Each refusal of the matrix row gets its status and words,
  and leaves no file. Forget and Off while the body is half sent answer 503
  `phone access changed` and leave no file. A Codex row, a remote row and a
  waiting row get decision 7's words, and their file is deleted. A session
  closed between the write and the stroke gets 404, and so does a stroke iTerm2
  answers `SESSION_NOT_FOUND`; a stroke iTerm2 turns away gets 409; both
  delete the file. A stroke iTerm2 does not answer keeps the file, and the
  phone gets 504 `the panel did not answer`. A second photo from the
  same phone while the first one's body is held back gets 409.
- **The folder.** A folder of mode 0755 and a link in its place each refuse
  with 500 and write nothing. A full volume, a 2 MiB disk image that the test
  attaches and detaches on the workhorse, answers 507 and leaves no partial
  file.
- **The sweep.** Of two files with mtimes of 8 and 6 days, the first goes and
  the second stays. A file of another name and a link stay, logged once.
- **The walk** (`phone_photo.check_jpeg`, pure logic). One fixture per rule
  of decision 5, each with its exact refusal: an Exif APP1, an APP13, a COM, a
  progressive JPEG, a 2,577 px edge, a cut body, a byte after EOI, a PNG
  under `image/jpeg`, and a second scan. The fixtures live in
  `phone-app/Tests/Fixtures/photos/`. `swift test` runs the app's
  `PhotoSegments` filter over the same files, and a photo the filter passes
  must pass `check_jpeg`.
- **The encoder** (`PhotoEncodingTests`, `swift test`). By default, a
  4000 by 3000 noise photo goes out at most 262,144 bytes, at the quality the
  encoder reports as 0.5 or above, with a long edge under 2,576 px; the
  encoder refuses a 2576 by 2576 noise photo with the words to turn on Full
  size. At full size, the 4000 by 3000 noise photo keeps 2576 by 1932 px.
- **The Simulator, end to end.** `PanelActionUITests` gains a photo. Its driver
  (`panel_actions_e2e.py`) adds a JPEG with GPS Exif to the Simulator's
  library with `simctl addmedia`, the test chooses it from the tray, and the
  driver checks that the stand-in pane got one `@"<path>" ` stroke and that the
  file holds no APP1. The test checks the toast's words. `TerminalUITests`
  sends one from the composer the same way.

Checks 1 to 4 of section 6 are the proof on a live Claude Code. The tests
above prove the Mac's side without one.

## 8. Docs

- `README.md`: "Using it" gains sending a photo from the phone. "What it
  reads, and where it goes" gains the photo folder, the 7 days, that the Mac
  types the path and the owner sends it, and that a sent image stays in
  Claude Code's transcript.
- `docs/usage.md`: "Mobile access" gains "Sending a photo": where, which
  sessions, the refusals, the trailing space and no Enter. "Uninstalling"
  names the folder.
- `docs/development.md`: "Phone access wiring" gains the route and the lease
  route, "The files" gains `phone_photo.py`, which both processes import, so
  it joins `install.sh`'s `gateway_files` (`install.sh:76-78`) and the
  gateway's module list in `tests/test_gateway_imports.py:42-43`, and stays
  out of `GATEWAY_ONLY`; "What the panel keeps on disk"
  gains the folder, "Tests" gains the new tests and the Simulator step, and
  "Design records" gains this spec.

## 9. Known limits

Rulings on 2026-12-09 made these limits of this design, not defects to fix.

1. **The foreground can change between the last check and the stroke.** The
   daemon reads the terminal's processes and then the session's state, and
   types right after. An agent suspended while the daemon reads its state, or a shell
   that takes the terminal in that gap, gets the path. No check closes a
   check-then-type race while the path goes through the terminal.
2. **A child in the agent's own process group passes every check.** A
   program the agent starts in its own group that reads the terminal sits in
   the terminal's foreground group with the agent's pid on that terminal, so
   the pid, terminal and foreground-group checks all pass and the path goes
   to that program. The prompt guard has the same limit.
3. **A switch to `NORMAL` mode in the last second reads as `INSERT`.** Claude
   Code runs the statusline again within the second after Escape (check 4),
   so a stroke in that second reads the earlier `INSERT` payload and its
   first characters run as vim commands. Waiting and reading again does not
   narrow it: the window is always the second before the stroke. The cost is
   a mangled prompt draft.
4. **Without a payload, the editor mode comes from `~/.claude/settings.json`.**
   An agent started with `CLAUDE_CONFIG_DIR` reads its user settings from
   that directory instead, so vim mode set there alone goes unseen and the
   path is typed. Reading the variable means reading the agent's whole
   environment, secrets included.
5. **A photo over 256 KiB rests on undocumented behaviour.** Claude Code
   turns a bracketed paste of an image path into an image, measured on
   2.1.341; its docs do not describe it. A version that stops would leave the
   path in the prompt as text, and a version that raises the mention cap
   would still get the paste.

## Open questions

Each was ruled on 2026-12-09, under "Ruled on the open questions". They stay
here as they were asked.

1. **The space in the folder's path** (decision 4). `@` with a space is
   unmeasured, and the documentation does not say how to write one. If check 1
   finds no form that attaches, the recommendation is to keep photos in
   `~/.local/share/agents-sidebar/phone-photos`, beside the gateway's own
   folders, with the same modes and the same 7 days.
2. **Codex and omp** (decision 7). The recommendation is to refuse them in
   this build, and to measure what `@<path> ` and a bracketed paste of the path
   do in each before offering photos there. The paste route of 2026-12-10
   leaves them refused.
3. **A dialog that opens after the last rebuild** (decision 7). The
   recommendation is to read the session's own state variable from iTerm2
   (the `user.claudeState` the rebuild reads) right before the stroke, and to
   refuse if it says waiting. That narrows the window to one API round trip.
   Replies typed today have the same window and could take the same read.
4. **A decode on the Mac** (decision 5). The recommendation is none. `sips`
   passed a cut JPEG and a damaged one, and a decode adds a native decoder
   over bytes from the network.
5. **Vim mode in NORMAL mode** (section 4). If check 4 finds that NORMAL mode
   runs the typed characters as commands, the recommendation is to refuse
   the photo, and replies too, while the session's vim mode reads NORMAL, if
   Claude Code exposes that state to a hook or a file; failing that, to say
   in the docs that a photo and a reply need INSERT mode. If check 4 finds
   the text lands in both modes, this question closes.
