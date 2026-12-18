# Phone camera loop: a live camera that puts shots into a session and shows the answer

Drafted 2026-12-10. The owner ruled the feature's shape on 2026-12-10 (the
first eight decisions under "Ruled before the draft"), approved a six-frame
mock of the flow, and on 2026-12-11 ruled eight more on the draft at
`b3000f51` (rulings 9 to 16), six more on the draft at `dfc5d6bb`
(rulings 17 to 22) and two more on the draft at `9fbf2b4c` (rulings 23 and
24), revising ruling 18 the same day. Everything else here is this draft's
proposal. Section 1
ends with three fixes to code on `main` that the build needs first. This
build makes marks the only answer on the photo; the image fallback of
decision 9 is designed here and built later, if checks 2 and 4 call for it
(ruling 19).
It builds on the phone photo design (`2026-12-09-phone-photo-design.md`, "the photo spec"
below): the same `POST /photo` route, the same checks on the Mac and the same
typed stroke, with a camera shot kept in a folder beside the photo folder
(decision 3). It works inside the phone access design
(`2026-11-05-phone-access-design.md`): the same panel port, the same pinned
certificates and the same leases on `daemon.sock`. The build followed this
design, and section 6 records each check's result.

## Ruled before the draft

On 2026-12-10:

1. **The camera stays on.** After a send, the screen returns to the live
   view. The next shot can be taken while Claude works.
2. **Annotation is drawing and text.** Freehand strokes and text placed on the
   image are burned into the JPEG before it leaves the phone. The camera has no
   question field.
3. **The target is the Claude Code card the owner picked**, as for Send photo
   today. Claude Code cards only. Codex cards keep Send photo alone.
4. **Type only.** The Mac types the image into the prompt and never presses
   Enter. The owner submits at the Mac or from the phone's terminal. The
   mock's frame 3 has a **Terminal** button that opens that session's
   terminal on the phone.
5. **Image alone.** Nothing else is typed with the image. No instruction line.
6. **Claude answers on the camera screen**, in text (frames 4 and 5), and can
   also answer on the photo. Both forms are wanted. The default is marks as
   data (boxes, arrows, circles and labels at coordinates from 0 to 1) that
   the phone draws. The fallback is an image file Claude writes, which the Mac
   relays to the phone.
7. **The look follows phone design G**: the panel's one orange `#ff9500`,
   44 pt touch rows, and the dark camera screen of the mock.
8. **The mock is approved.** Its six frames are the flow this spec describes.
   Where the code forces a difference, the decision says so.

On 2026-12-11, on the draft at `b3000f51`:

9. **A Send key on the strip.** Beside **Terminal**, the strip gets a **Send**
   key that presses Enter in that session from the phone, dimmed while Claude
   works. This amends ruling 4 for the Send key alone: the Mac still never
   presses Enter on its own, only on the owner's tap (decision 6).
10. **The image fallback is JPEG only**, through `check_jpeg`. No PNG
    (decision 9).
11. **A row shows only the shots typed into it.** The daemon records each shot
    name it types into each pane at `/type-photo`, and a row shows a shot only
    if the daemon typed that name into that row (decision 5).
12. **`GET /shot-image` is bound to session and shot**:
    `GET /shot-image?session=<id>&photo=<name>`. The gateway checks the session
    against the phone's snapshot and asks the daemon, on a lease, which answer
    image belongs to that row's shot before it reads any file (decision 9).
13. **A context line only if check 2 misses its bar.** The mod adds no
    instruction to a shot's turn unless check 2's call rate falls under its
    bar (decision 8). This crosses ruling 5 for that case alone: no one types
    the line and the owner never sees it, but it is an instruction ruling 5
    did not foresee, which the draft named when it asked.
14. **The Full size pill stays.** If check 1 finds that a pasted image carries
    no file name, a Full size shot's strip says its answer shows only in the
    terminal (decision 4).
15. **Both tools are always listed and kept in front**, and check 5's token
    costs are read before the build (decision 8).
16. **Camera shots get a folder of their own**, `phone-shots`, beside
    `phone-photos` (decision 3).

On 2026-12-11, on the draft at `dfc5d6bb`, ruling each of its six open
questions:

17. **The record of typed names lives in the daemon's memory**, as designed
    (decision 5).
18. **The daemon reads the pane before the Send key's Enter.** Revised on
    2026-12-11, on the draft at `9fbf2b4c`; it first covered every phone
    `prompt` to a Claude Code row. Right before it types a phone's `/action`
    `prompt` that is Enter alone to a Claude Code row, the request the Send
    key sends, the daemon reads the pane through `stroke_refusal`, as
    `type_photo` does. Reply and the command tiles keep today's
    `prompt_refusal` check against the last rebuild. A refusal reaches only
    the log, since the route has answered 200 by then (decision 6).
19. **Marks first; the image fallback later, if measured.** This build has
    marks alone. Decision 9 (`answer_image`, `GET /shot-image`, the image
    part of `POST /shot-reply`'s answer and the answer folder) is built only
    if check 2 finds that marks fall short and check 4 finds that the JPEG can
    be written. This departs from ruling 6 in time, and changes ruling 15 for
    this build: only `mark_photo` is registered. Rulings 10 and 12 govern the
    later part.
20. **The text and marks are relayed as designed**, and README's "What it
    reads, and where it goes" says that any session on the Mac can change what
    a card's camera answer shows. The gap stays open in this build (section
    5).
21. **The daemon admits a lease only from the gateway's process.** It compares the
    peer's pid, read with `LOCAL_PEERPID`, with the pid launchd reports for the
    gateway's job, which it reads again when the gateway's presence reconnects. It lands
    in the phone access code on `main` before the camera's record, as the
    build's third prerequisite (section 1).
22. **A shot's answer goes to the phone that sent it.** The gateway keeps in
    memory, for each shot name it answered, the pairing that uploaded it, and
    answers `GET /shot` (and, in the later part, `GET /shot-image`) for that
    name to that pairing alone, 404 `no such shot` to any other. A gateway
    restart forgets the map, and the sender's strip reads the 404 with
    **Retry** (decision 7).

On 2026-12-11, on the draft at `9fbf2b4c`, ruling its two open questions:

23. **`mark_photo` stays listed in every session.** If check 5 reads its cost
    too high, it goes behind ToolSearch, and the mod adds a context line naming
    it on each turn that carries a shot (decision 8).
24. **The tie admits the kind an Enter typed through iTerm2 arrives as.** If
    check 1 finds that such an Enter arrives as an origin kind other than
    `composer`, the tie admits that one kind too, and keeps refusing
    prompts from plugins, peers and scheduled prompts. If that kind is
    `unclassified`, check 1 also records whether a same-user socket prompt or
    an unstamped idle notice reaches the mod during its runs (decision 4).

On 2026-12-11, on the draft at `e77e61cd`, ruling its one open question:

25. **If check 2 finds that marks miss its accuracy bar, the build registers
    no tool.** The answer is text, and the image fallback follows if check 4
    passes (ruling 19). The mod still stamps `shot-tools.json`, with an empty
    list, and `shot_replies` asks for a marker that names every shot tool the
    build registers with no refusal, so Camera stays. Frame 6, **Open photo**,
    `ShotMarks` and the context line go (decisions 5, 6 and 8).
26. **The context line goes on every shot's turn, with a sentence on
    fractions** (the owner's ruling of 2026-12-17, after check 2). Under the
    owner's settings Code Mode hides `mark_photo` until the model searches for
    it, so the mod adds decision 8's line whatever check 2's call rate, which
    replaces ruling 13's condition. The line's last sentence says positions
    are fractions, so the photo's pixel size is never needed; check 2 found it
    does not stop Opus from reading that size first (section 9).
27. **A shot submitted while Claude works waits; it is not lost** (the
    owner's ruling of 2026-12-17, after check 1). Check 1 found that Claude
    Code starts a turn with a queued prompt's text once the running turn
    ends, and that turn holds the image. The submit files the shot `queued`,
    the strip says it waits for Claude's turn to end, and the turn that starts
    with its text ties it (decision 4). The mod files no shot `lost`.
28. **A failed write of a shot's files says so** (the owner's ruling of
    2026-12-17). A write of `shots.json`, a shot's answer file or
    `shot-tools.json` that fails reports the file and the error it got, and
    the prompt still goes through.
29. **A queued shot handed to the running turn stops** (the owner's ruling
    of 2026-12-17, after check 1's rerun). Over a turn that calls tools,
    Claude Code hands a queued prompt to that turn at its next tool call, as
    a `queued_command` attachment with no image, and no turn of its own
    starts. When the main loop's `session.append` carries that row and its
    text holds a `queued` name, the mod files the name `stopped` with "Claude
    took it mid-turn without the photo; look at the terminal". Ruling 27
    still holds over a turn that calls no tool.
30. **A failing marker write reports once** (the owner's ruling of
    2026-12-17). `shot-tools.json` is written on every tick, so its write
    reports a failure once, when writes start failing, and again only after
    a write has succeeded.

Ruling 3 meets the code in one place. Codex cards have no Send photo today:
the app offers it only where `provider` is `claude` or absent
(`PanelEvent.swift:323-325`), and the daemon refuses a photo for any other
provider (`sidebar.py:770-786`). This design changes nothing for Codex cards,
which get no Camera either.

The mock's frames:

1. Camera on: the target card's name with a switcher, a close button, the
   live view, a **Full size** pill, the last shot's thumbnail, the shutter.
2. Annotate the shot: **Draw**, **Text** and **Undo**, then **Retake** and
   **Put in prompt**.
3. In the prompt: the live view again, with a strip "In the prompt, Press
   Enter to send it", a **Send** key and a **Terminal** button. Under ruling 9
   and decision 6, **Send** shows on every row the camera offers and
   **Terminal** only on a tmux pane.
4. Claude is working: the strip reads "Claude is looking, Sent 4 s ago".
5. The answer over the live view: the card's name and age, the text, a
   thumbnail of the marked photo, **Open photo**. A swipe down dismisses it.
6. The answer on the photo: the owner's marks in orange, Claude's in white
   dashed boxes, arrows and labels, a legend, **Back to camera** and **Save**.

## 1. Known before the design

Read in the code on 2026-12-10, on `main` at `3f387068`. The mod engine's
types are read from `mods/types/claude-code.d.ts` of the installed
claude-code-plugins marketplace at its commit `c726d7b` (2026-12-10), cited as
`d.ts`.

**The photo route the camera reuses.**

- `POST /photo` keeps a checked JPEG in the Mac's folder under a Mac-made name
  and has the daemon type it (photo spec, decisions 3 to 8). The folder is
  `Library/Application Support/agents-sidebar/phone-photos` under the home
  folder (`phone_photo.py:26`), and a name is 20 letters and `.jpg`
  (`phone_photo.py:30`). The typed stroke is `@"<path>" ` for a photo of at
  most 256 KiB (`phone_photo.py:169-172`) and a bracketed paste of the path
  for a larger one (`phone_photo.py:175-178`).
- The route's query is exactly one `session` field (`photo_session`,
  `phone_ports.py:1271-1283`). The gateway serves the route itself, matched
  apart from `phone.ROUTES` (`phone.py:165-168`). It refuses a session that
  the last snapshot relayed to that phone does not list among its AGENTS rows
  (`_agent_sessions_shown`, `phone_ports.py:655-670`, `680-681`), takes one
  upload per phone at a time (409, `phone_ports.py:614-617`), counts the
  upload among the phone's forwards (`phone_ports.py:685-694`) and asks the
  daemon on a lease with `POST /type-photo` and `{"session_id", "photo"}`
  (`phone_ports.py:729-737`). The daemon takes exactly those two keys
  (`sidebar.py:4421-4431`), answers `/type-photo` only on a gateway lease, and
  answers the page's port 404 (`sidebar.py:4228-4230`, `4873-4875`).
- The phone never learns the name. The gateway answers a typed photo with
  `{"ok":true}` and nothing else (`phone_ports.py:800-801`). The app reads
  that answer as `PanelDone`, which checks `ok` and takes "whatever keys the
  Mac adds" (`phone-app/Sources/PhonePairing/PanelRequest.swift:84-88`,
  `259-262`, `430-433`).
- Send photo reaches the route from two places, the tray and the terminal
  screen (`phone-app/App/PanelTray.swift:138-140`,
  `phone-app/App/TerminalScreen.swift:45-47`). Both land in the one folder with
  the same typed stroke.
- `check_jpeg` admits one shape: a baseline JPEG (`SOF0`, 8-bit, 1 or 3
  components) with at most one JFIF `APP0` and ICC profile chunks up to
  64 KiB, no other `APP` segment or comment, at most 2,576 px on each edge,
  one scan and no bytes after its end (`phone_photo.py:192-207`, `219-266`,
  `288-300`, `319-333`).
- `phone_photo.open_folder` walks `FOLDER_PARTS` alone, the last two parts
  made by the Mac (`phone_photo.py:26-28`, `74-104`). A second folder needs
  the parts as a parameter.
- `uninstall.sh` removes the whole
  `Library/Application Support/agents-sidebar` folder, only along real
  folders of this user (`uninstall.sh:55-70`), so a sibling of
  `phone-photos` goes with it.
- The daemon refuses a photo for a row outside AGENTS, a remote row, a
  provider other than Claude Code, and what `prompt_refusal` refuses
  (`sidebar.py:770-786`). The app offers Send photo on the same rows
  (`PanelRow.takesPhoto`, `phone-app/Sources/PhonePairing/PanelEvent.swift:323-325`;
  the tile at `phone-app/App/PanelTray.swift:356-359`).
- The photo spec's check 2 found that a prompt submitted while the session
  works reaches Claude Code as a `queued_command` attachment whose `@` is not
  expanded, so the image is lost. Typing the stroke mid-turn is harmless.
  Check 1 found, on Claude Code 2.1.350, that Claude Code then starts a turn
  of its own with the queued text once the running turn ends, and that turn
  holds the image, when the running turn calls no more tools. A turn that
  calls a tool takes the queued text itself, with no image (check 1's rerun,
  decision 4, rulings 27 and 29).

**What the phone hears from the Mac.**

- `/live` is a WebSocket that carries events in server-sent-event form. The
  app reads `heartbeat`, `addresses` and `message` (a snapshot frame), and
  reads any other event name as `.ignored`
  (`PanelEvent.swift:396-408`). An event the app does not know is harmless to
  an older app.
- A frame lists groups of rows. A row carries `state` (`working`, `blocked`,
  `idle`, `unknown` or `exited`, `PanelEvent.swift:226-228`),
  `workingSince`, `question`, `task`, `provider`, `host`, `inFront` and
  `tmuxPane` among others (`PanelEvent.swift:266-292`). A frame carries no
  reply text from any session.
- The gateway keeps the last snapshot relayed to each phone
  (`phone_ports.py:227-229`). The daemon polls every 2 s (`POLL_SECONDS`,
  `sidebar.py:4642`). How soon a frame follows a changed file on disk is not
  measured.
- The panel routes the gateway forwards are listed in `phone.ROUTES`
  (`phone.py:127-138`). `GET /settings`, `/past` and `/activity` are data
  routes. A test holds `phone.ROUTES`, less `/live`, equal to the routes the
  page sends (`tests/test_phone_panel_requests.py:312-314`, the page's list
  at `98-136`), so a route the page never sends cannot join `ROUTES`.
  `phone_link.PROTOCOL` is 2 (`phone_link.py:21`).
- At most 8 forwards per phone are in flight (`PHONE_FORWARD_LIMIT`,
  `phone_ports.py:51`, checked at `595-599`).

**Where a session's reply can come from.**

- The plugin's mod already files a reply for every session it runs in, not
  only a partner's. A prompt submitted from the composer or the bridge sets
  `yoursNext` (`plugin/hooks/link.tsx:734`), the next turn becomes `yourTurn`
  (`link.tsx:489-493`), and its first Stop's text, or else the turn's answer,
  goes into `reply.json` in the session's own folder (`partnerStop` and
  `partnerTurnComplete`, `link.tsx:528-536`, `546-551`). The test "the first
  Stop of a turn you started is filed as your last reply" pins it with no
  partner set (`plugin/hooks/partner.test.tsx:285-296`). Only the partner code
  reads the file (`partners.py:522-525`). It names no shot, each turn
  overwrites it, and nothing relays it to the phone.
- The mod's folder is `~/.claude/agents-sidebar-links/<session id>`
  (`link.tsx:73-83`). The id changes on `/clear` and on a resume
  (`link.tsx:72`). Files go in whole: a dot-file, `chmod 600`, then a rename
  (`writeWhole` and `replaceFile`, `link.tsx:85-107`). `writeWhole` drops a
  failed write's error, and `replaceFile` returns it (`link.tsx:91-92`).
- The mod writes files through `$.fs.write` and `$.process.run` alone
  (`link.tsx:97`, `103`). `$.fs.write` with `{ ifVersion: 0 }` writes only
  while the name is absent, and follows no link at the path
  (`d.ts:4697-4729`). It creates the file "and its directories as needed"
  (`d.ts:4697`), says nothing of links in the folders above the name, and takes
  no file mode. `$.fs.stat` answers what a path leads to (`kind` `file`,
  `dir` or `other`) and whether it is itself a link (`isLink`), and rejects
  with `ENOENT` for a missing path (`d.ts:4790-4803`, `7746-7764`).
- The daemon reads a file of that folder with `links.read_json`: opened with
  `O_NOFOLLOW | O_NONBLOCK`, so no link is followed and no pipe is waited on, a
  plain file only, at most `MARKER_MAX` bytes, by `fstat` before the read
  (`links.py:146-157`). Its docstring promises a JSON object or None, and it
  returns None for a file absent, not whole, not a plain file or over the cap.
  But it catches only `ValueError` and `UnicodeDecodeError` from the parse
  (`links.py:158-162`), so a file nested deeper than the parser's recursion
  limit raises `RecursionError` out of it. `json.loads("[" * 68000)`, 68,000
  bytes and under the cap, raises it (run on 2026-12-11 with Python 3.11.14 and
  3.14.0). The gateway's `_typed_answer` already catches it
  (`phone_ports.py:798`). Its fix is a prerequisite of this build (below).
  `MARKER_MAX` is 68,096 bytes and `RESULT_MAX` 16,000 characters
  (`links.py:17`, `22`). `links.oversized` tells a file too big to read from an
  absent one (`links.py:171-177`). A row's folder key is its `conversation`,
  the hook's own session id (`sidebar.py:6088-6091`, `7233`).
- The mod rewrites `ready` each second while it runs, with a plain `$.fs.write`
  (`link.tsx:128`), and older Claude Code never writes it (`links.is_ready`, 60
  s fresh by `READY_SECONDS`, `links.py:16`, `180-188`). The engine says a
  reader can find a file so written empty or part written (`d.ts:4714-4716`).
  The daemon reads `ready` inside `step_links` (`sidebar.py:7320`, `7331`),
  only for an AGENTS row with a link end while Link cards are on
  (`sidebar.py:7325`, `6218`), and inside `link` (`sidebar.py:7245`), which
  refuses first while Link cards are off (`sidebar.py:7241-7242`). Link cards
  are off by default (`sidebar.py:250`), so on a default install no per-row
  read of `ready` runs today. `is_ready` takes the file's `lstat`, then reads
  it with `read_text`, which follows a link and, on a named pipe, waits for a
  writer, and checks for a plain file only after (`links.py:182-188`).
  `step_links` runs on the daemon's loop inside `rebuild` (`sidebar.py:6158`,
  `6218`), so a pipe at `ready` would hold the loop. Read from the code, not
  run. Its fix is the second prerequisite (below). A mod from before a feature
  writes `ready` too. The task tools say which mod runs with a marker of their
  own, `task-tools.json`, which names the registered tools by their full names
  or the engine's refusal, stamped each tick and at each turn's start
  (`link.tsx:128-129`, `662-663`, `230-237`), with a plain `$.fs.write`
  (`link.tsx:236`).
- The mod has one hook per event: `session.start`, `tool.call`,
  `tool.check`, `turn.start`, `turn.complete`, two `session.append` doors,
  `prompt.submit` and `ui.render` (`link.tsx:613-747`). New work joins those
  hooks. `prompt.mention` has no hook yet.
- The partner code already ties a turn to what started it by a token in the
  prompt's text: `turn.start`'s `e.text` is searched for `(link <nonce>)`
  (`link.tsx:495`, `502`, `664-666`).

**What the mod engine offers** (from `d.ts`, read, not run).

- `turn.start` carries the prompt's text and a fresh `turnId`, and an
  `agentId` for a subagent's run (`d.ts:21973-21997`). Every hook hears a
  subagent's turn start (`d.ts:21992-21995`). `turn.complete` carries
  `reason`, one of `answer`, `aborted`, `refusal` or `error`
  (`d.ts:21916-21922`), and the answer the mod already reads
  (`link.tsx:687`).
- `prompt.submit` carries the prompt's text "as typed, pastes already
  expanded" and, for a prompt typed over a running turn or delivered into it,
  that turn's `turnId`; it is absent for a prompt that starts its own turn
  from an idle session (`d.ts:14240-14291`). It lists pasted images as
  attachments, each with a `filename` "when it had one"
  (`d.ts:14193-14213`).
- `prompt.mention` gives each `@` mention's absolute path as resolved
  (`d.ts:13842-13870`).
- The mod's `prompt.submit` hook puts some prompts back in the box instead of
  letting them in: one typed during a partner's task, and one typed during a
  hand-off (`link.tsx:584-592`, `738-743`). A prompt is in only once `next(e)`
  returns with no `drop` (`link.tsx:731-732`).
- `$.tool.register` declares a tool from the next prompt on, and its
  `dispose()` takes it off again (`d.ts:4344-4381`). The model reads a
  description's first 4,096 characters (`d.ts:4359-4362`). A registered tool
  whose spec says `isDeferred: false` stays in the prompt's tool list; left
  out, it goes behind ToolSearch (`d.ts:21184-21191`, `21699-21706`).
- A change of the offered tools reaches the model at its next request only
  with `tool.offer`'s `breakPromptCache`, which rewrites the whole prompt
  cache and drops the model's earlier thinking. Without it, the change waits
  for a new thread or a compaction (`d.ts:21588-21600`). The engine builds the
  tool list before a thread's first request and again when the loaded
  plugins, the tools' names or a setting change, never per turn
  (`d.ts:21300-21304`).
- The task tools are registered at `session.start` with no `isDeferred`
  (`link.tsx:207-215`, `plugin/hooks/task-line.ts:66-83`), so they sit behind
  ToolSearch. The model learns of them from a context block that
  `emit-state.py` adds at every `UserPromptSubmit`
  (`plugin/hooks-handlers/emit-state.py:927-934`).
- A tool the mod serves at `tool.call` answers ahead of the permission check
  (`d.ts:4348-4350`; `link.tsx:625-629`), and the task tools refuse a call
  from a subagent (`link.tsx:198`, `247`). `tool.call`'s input is the tool,
  the call's id and arguments, `agentId` in a subagent and `requestMeta`. It
  carries no turn id (`d.ts:20793-20804`, `391-401`, `21605-21620`).

**Known in the code, outside this design.** The mod's `turn.start` hook sets
`running` on every turn start, and its comment says a subagent's run raises
none (`link.tsx:658-660`). `d.ts:21992-21995` says every hook hears a
subagent's turn start, and the mod's `turn.complete` returns early for a
subagent (`link.tsx:681`). So once a subagent starts, `running` holds its
turn id until the next main turn starts. The partner review lock reads
`running` (`reviewAsker`, `link.tsx:516-519`, and the delegate guard,
`link.tsx:642`). `tool.check` denies the Agent tool during a review
(`link.tsx:652`), so the path is a subagent already running, or woken, that
starts a run during the review turn: the lock then opens for the rest of that
turn. Read from the code, not run. It is tracked apart from this
spec, and the shot code below never reads `running`.

**Pressing Enter from the phone.**

- The phone's terminal exists only for a session in a tmux pane of this Mac.
  The tray offers **Open terminal** only when `row.tmuxPane` is set and says
  "No terminal" otherwise (`PanelTray.swift:211-214`, `326-329`).
- A Reply sends `/action` with the verb `prompt`
  (`phone-app/Sources/PhonePairing/PanelRequest.swift:186-188`), its text
  and a newline (`PanelTray.swift:560-562`); a tray command tile sends its
  command and a newline the same way (`PanelTray.swift:250-252`).
  `PanelPrompt` takes any non-empty text
  (`phone-app/Sources/PhonePairing/PanelRequestParts.swift:19-22`), so a
  newline alone is a prompt the app can send. `keystrokes` splits a trailing
  newline into its own Enter stroke and types nothing before it when the text
  is the newline alone (`sidebar.py:814-824`); the test
  `test_a_trailing_newline_is_typed_as_its_own_enter` pins
  `keystrokes("\n") == ["\r"]` (`tests/test_notify.py:298-305`).
- The route refuses before it dispatches, and the phone hears these: 400
  `unknown verb` or `malformed body` (`sidebar.py:4436-4443`), 400 `a
  prompt needs its text` for an empty text (`sidebar.py:4445-4446`), and 409
  with `prompt_refusal_in`'s words against the last rebuild
  (`sidebar.py:4449-4451`): "no agent runs there" for a row outside AGENTS
  (`sidebar.py:756-767`), then "the session has gone", the remote words,
  "it is waiting on you" for a blocked row, "the agent has exited", "<program>
  is in front" and the vim NORMAL words (`prompt_refusal`,
  `sidebar_rules.py:12-35`). `prompt_refusal` lets a working row through:
  "Mid-turn the agent queues it" (`sidebar_rules.py:17`).
- Past those, the route answers 200 `{"ok":true}` once the act is dispatched,
  before anything is typed (`sidebar.py:4456-4457`). The phone does not hear
  what `act` refuses after that, which it logs: lost admission
  (`sidebar.py:6434-6436`), `prompt_refusal_in` again against the latest
  rebuild (`sidebar.py:6439-6443`), a session iTerm2 no longer has
  (`sidebar.py:6444-6450`), and tmux's synchronize-panes, which `type_keys`
  refuses (`sidebar.py:6270-6289`, `6323-6327`). `typing_refusal` judges
  only a remote row (`sidebar_rules.py:69-84`).
- The prompt path judges by the last rebuild. `type_photo` instead reads the
  agent's state, its terminal and its vim mode right before its stroke,
  "since a dialog, an exit, another program or NORMAL mode may have come
  since the last rebuild" (`stroke_refusal`, `sidebar.py:6365-6368`,
  `6388-6409`, `3662-3705`). The prompt verb does no such read.

**The phone's camera code.**

- Send photo takes a picture through `UIImagePickerController` with the
  camera source (`phone-app/App/PhotoPicking.swift:99`, `120-130`), which
  closes after each shot.
- The QR scan runs its own `AVCaptureSession` with a preview layer
  (`phone-app/App/QRScanner.swift:29-32`), asks for camera access on its own
  queue (`QRScanner.swift:49-71`) and adds a metadata output
  (`QRScanner.swift:95-107`). Its words are "A camera is unavailable.",
  "Camera access was denied." and, for access turned off, "Allow camera access
  in Settings to scan the QR code." (`QRScanner.swift:52`, `62`, `66`).
- `PhotoEncoding.encode` takes the picked photo as `Data`
  (`phone-app/Sources/PhonePairing/PhotoEncoding.swift:78-80`). It draws the
  image at each long edge through ImageIO's thumbnail, encodes it, filters it
  through `PhotoSegments` and keeps the first result under the size's limit
  (`PhotoEncoding.swift:83-107`, `110-130`).
- `Info.plist` has `NSCameraUsageDescription` for the scan and for photos
  (`phone-app/Info.plist:25-26`) and no `NSPhotoLibraryAddUsageDescription`.
- The terminal view leaves when the app goes to the background
  (`phone-app/App/TerminalScreen.swift:50-52`).

**Prerequisites of the build.** Three fixes to code on `main` land before
the camera's code, each tracked apart from this spec. The first two land
before `step_shots` (decision 5) reads anything, since it brings both readers
into every rebuild of a default install. The first one's failure was run: the
parse above raises on Python 3.11.14 and 3.14.0, and the review of
2026-12-11 also ran it on 3.10, the line the daemon runs on (`install.sh:211-230`).
The second was read from the code, not run. The third lands before the
daemon's record of typed names (ruling 21):

1. `links.read_json` catches `RecursionError` with the parse errors it already
   catches, as `_typed_answer` does (`phone_ports.py:798`), and so keeps the
   contract its docstring states: a JSON object or None. Without it, one
   session's `shots.json` of nested brackets makes every rebuild raise;
   `rebuild_or_report` prints the error and returns (`sidebar.py:7624-7631`),
   so no frame reaches the panel or a phone while the file stays. `POST
   /shot-reply`'s read of a shot's file (decision 7) would raise the same way.
2. `links.is_ready` opens `ready` as `read_json` opens a file, with `O_NOFOLLOW` and
   `O_NONBLOCK`, refuses by `fstat` anything but a plain file of at most 256
   bytes before it reads, and reads at most that.
3. `LeaseListener` admits a connection on `daemon.sock` only from the
   gateway's own process. It checks the peer's user id today
   (`sidebar.py:5334-5339`). It also reads the peer's pid with
   `LOCAL_PEERPID` and compares it with the pid launchd reports for the
   gateway's job, as `install.sh:557` reads it, read again each time the
   gateway's presence reconnects. A peer with another pid gets no lease. The
   gateway's pid reaches `LeaseListener` as a parameter, as the user id does
   today (`uid`, `sidebar.py:5274`), which the tests set
   (`tests/gateway_peer.py:64`, `tests/test_lease_listener.py:30`), so a test
   admits its own stand-in gateway by passing that process's pid; the
   installed gateway's pid is launchd's, since its plist runs `python3.12`
   itself (`tests/test_install_gateway.py:74`), and that process opens
   `daemon.sock`. Its tests land with it on `main`.

`step_shots` adds no catch of its own: the two readers keep their contracts,
and a reader that breaks one is a bug to fix there.

**Build order.** The three prerequisites land on `main` first. Then checks 1
to 5 run (section 6), each result written into this spec. Then the marks build
of decisions 1 to 8 and 10. Decision 9 comes last, and only if check 2 finds
that marks fall short and check 4 finds that the JPEG can be written (ruling
19).

## 2. Decisions

### 1. The camera screen

A **Camera** tile joins the tray of a card that takes a photo
(`takesPhoto`) and whose mod is ready (decision 5's `shot_replies`). It opens
a full-screen cover over the tray, as the terminal does
(`PanelTray.swift:142`). The screen follows the mock:

- **Top.** The target card's colour square and name, and a chevron that lists
  the other cards offering Camera, each row 44 pt. A shot goes to the card
  named when **Put in prompt** is tapped. The close button ends the camera.
- **Live view.** A new `CameraCapture` holds an `AVCaptureSession` with an
  `AVCapturePhotoOutput` and a preview layer, in the shape of
  `QRScanner.Capture`: its own queue, the same authorization steps
  (`QRScanner.swift:49-71`), and a `Preview` view whose layer is an
  `AVCaptureVideoPreviewLayer`. It keeps the scanner's words "A camera is
  unavailable." and "Camera access was denied.", and says "Allow camera access
  in Settings to take photos for a session" where the scanner names the QR
  code (`QRScanner.swift:66`). The scanner keeps its own copy of the steps.
  Two users are not yet a reason to share them.
- **Bottom.** The **Full size** pill (decision 3), the last shot's thumbnail,
  the shutter and the camera flip.
- **The shutter** freezes the shot: `capturePhoto`, then the frozen image
  fills the view with the annotation tools (decision 2). **Retake** drops it
  and returns to the live view.
- **Put in prompt** encodes the annotated shot and sends it through
  `POST /photo` (decision 3). The live view comes back at once, and the strip
  above the controls follows the shot (decision 6).
- **The target while the camera is open.** The camera keeps its target while
  the row is in the frame. While the row does not offer Camera
  (`offersCamera` false, decision 10), **Put in prompt** is dimmed and says
  why. For `takesPhoto` false (it waits on the owner, it exited, or a program
  is in front, `PanelEvent.swift:323-325`) the words are "Claude is waiting
  on you", "The session ended" or "A program is in front". For
  `shot_replies` false they are "The session is not reporting to the camera",
  since no answer to the shot could reach the phone. The switcher lists the
  target and the other cards offering Camera, so a target that stops offering
  it stays named until the owner picks another. The strip goes on following
  the shots already sent. The Mac checks the row again before it types
  (`PanelEvent.swift:320-322`), so a frame that lags costs a refusal, not a
  stroke in the wrong place.
- **One upload at a time.** While the camera's `POST /photo` is in flight,
  **Put in prompt** is dimmed and the strip says "Sending": the gateway takes
  one upload per phone and answers a second 409 `this phone is already
  sending a photo` (`phone_ports.py:614-617`).

The camera session runs while the screen shows, stops while the terminal
covers it or the app is in the background, and starts again when the screen
shows. iOS interrupts a capture session in the background anyway.

### 2. Drawing and text, burned in

The frozen shot is drawn upright at the capture's full size. Strokes and text
are kept as vector data in the image's own pixel space, so zooming the view
never changes what is burned. **Undo** removes the last stroke or text.

- **Draw.** A finger draws a freehand path in the panel's orange
  `#ff9500`, with round caps and joins. Its width is 0.8% of the image's long
  edge. The mock draws 10 units on a 1,200-unit frame, which is 0.83%.
- **Text.** **Aa Text** places a field where the owner taps, and a drag moves
  it. The text is the system font, bold, at 5% of the long edge (the mock's 62
  units on 1,200 is 5.2%), white with a black outline of 0.8% of the long
  edge drawn under the fill. A line wraps at 60% of the image's width.
- **Caps.** A shot takes at most 200 strokes and 12 text items; past either,
  that tool is dimmed. A stroke keeps at most 2,000 points, thinned evenly
  past that. A text item takes at most 80 characters and wraps to at most 3
  lines. The caps bound the phone's memory and the burn's time. Nothing of
  them leaves the phone but pixels.
- **Burn.** **Put in prompt** draws the shot and every stroke and text into one
  `CGImage` at the capture's size. `PhotoEncoding` gains an entry that takes
  a `CGImage` and shares `encoded`'s loop of attempts, scaling the image with
  a `CGContext` where the `Data` entry uses ImageIO's thumbnail. The default
  fitted send steps the long edge down from 2,576 px to 1,024 px at quality
  0.5, as Send photo does (photo spec, "Measured and ruled after the build").

At the floor of 1,024 px, a stroke is about 8 px wide and the text's font is
about 51 px. Check 3 measures whether the model and the owner read both after
the encode, before these numbers are taken.

### 3. The shot leaves as a photo does, into a folder of its own

The camera sends its shot through `POST /photo` with every check, limit,
refusal and route of the photo spec. **Full size** is the photo menu's switch:
off when the camera opens, and off again after each send. Three things
change.

- **The query names a shot.** The camera sends
  `POST /photo?session=<id>&kind=shot`. `photo_session` takes that second
  field: exactly `kind=shot`, in either order with `session`, or no second
  field (400 `malformed session` otherwise). The gateway keeps a shot in `phone-shots`, beside
  `phone-photos`, made and walked as that folder is, through
  `phone_photo.open_folder` with the folder's parts as a parameter. The name,
  the JPEG checks, the typed stroke, the 7-day sweep and its limits are the
  photo folder's, counted apart, on the photo folder's worker (decision 10
  names the functions that change). Send photo, from the tray and from the
  terminal screen, keeps `phone-photos` and its one-field query. This is where
  the design leaves the photo spec's one folder. The mod sees only the typed
  text (decision 4), and the folder in the path is what tells a camera shot
  from a Send photo there (ruling 16). Check 1 confirms that a mention in the
  new folder attaches, since the photo spec measured only the ruled folder.
- **The daemon types the shot's path.** `/type-photo`'s body gains
  `"kind": "shot"` for a shot, and the daemon types the `phone-shots` path
  for it. It refuses any other value with 400 `malformed body`, and a body
  with no `kind` types the photo folder's path as today.
- **The 200 names the shot.** For `kind=shot` the gateway's 200 body becomes
  `{"ok":true,"photo":"<name>"}`, the Mac-made name of the file it typed. The
  phone needs it to follow the shot (decision 6). Send photo's 200 stays
  `{"ok":true}`, and an installed app reads either with `done`, which checks
  `ok` alone (`PanelRequest.swift:430-433`).
- **An answer that keeps the file names the shot too.** The gateway keeps the
  file, since the path may be in the prompt, when the daemon gives no answer
  within `PHOTO_TYPE_SECONDS` (504, `phone_ports.py:738-741`), when the lease
  ends first (503 by `_unanswered`, `phone_ports.py:742-745`), when the
  daemon answers 504 for a stroke iTerm2 did not answer (`phone_ports.py:804-806`),
  and when the daemon's answer is not one `/type-photo` gives (503,
  `phone_ports.py:810-812`). For `kind=shot`, each of those bodies carries
  `"photo": "<name>"` beside `"error"`. The app's `read` takes a refusal's
  words from `error` and leaves any other key (`PanelRequest.swift:49-56`),
  so the camera's request reads `photo` from the body itself. A refusal that
  deletes the file names nothing. Every answer that names a shot records its
  pairing (decision 7). The phone then follows the shot from the next frame
  that names it, which needs the daemon's record of the name: the daemon
  records a stroke that landed, one iTerm2 did not answer, and one whose
  typing the lease's end cancelled after the stroke began (decision 5). A 504
  or 503 whose typing was cancelled before the stroke began, as during the
  read of the pane before it, leaves nothing in the pane and nothing recorded;
  no frame names that shot, and its strip keeps "It may be in the prompt; look
  at the terminal" until the camera closes (decision 6).

The camera keeps the encoded bytes of each shot in memory while the screen is
open, at most 8 shots. They are what the phone draws Claude's marks on. No
route returns a photo to the phone, so a shot dropped from memory is gone
from the phone.

### 4. Which turn carries a shot: the mod reads the prompt

The Mac-made name is the only identity a shot has, and it is in the prompt's
text. The mod ties a turn to its shots the way the partner code ties a turn to
its task, by searching the turn's text (`link.tsx:664-666`). It never reads a
screen or a pane.

- **The pattern.** The mod builds the typed form from `HOME` and the shot
  folder's four parts:
  `@"<HOME>/Library/Application Support/agents-sidebar/phone-shots/<20 letters>.jpg"`.
  `phone_photo` builds its paths from `Path.home()` (`phone_photo.py:24`,
  `52-53`), so the two agree while `HOME` is the account's home. A Send photo's
  path, in `phone-photos`, never matches.
- **The main loop's turn, kept apart.** The shot code keeps its own record of
  the main loop's turn: set at a `turn.start` with no `agentId`, cleared at a
  `turn.complete` with no `agentId` and that `turnId`. It never reads the
  mod's `running`, which a subagent's start overwrites (section 1). A
  subagent's `turn.start` ties nothing, even when its text holds a name. The
  record goes into `$.store` as `working` does (`link.tsx:431-435`), so a
  reload mid-turn still files the answer.
- **The first Stop.** The shot code takes the turn's first Stop text by the
  rule the asked turn uses: the first Stop's reply when a Stop hook sent the
  turn on, else the answer (`link.tsx:686-688`). It catches that reply in the
  two `session.append` doors, beside the partner code (`link.tsx:708-723`),
  with state of its own: the last main-loop response text while its record of
  the main turn is set, and the reply the first Stop hook's note froze. Both
  clear only at a main-loop `turn.start`. Both go into `$.store` with the
  record of the main turn, as the partner code keeps its first Stop's reply in
  `working.stopped` (`link.tsx:421`, `431-435`), so a reload between the
  Stop hook's note and `turn.complete` still files the first Stop's text. The partner code's catch is gated on
  `running`, and its `lastReply` is cleared at every `turn.start`, a subagent's
  included (`link.tsx:660-661`, `709`, `716-718`), so a subagent that starts
  between the reply and the Stop hook's note would erase the reply there.
- **At most 8 per turn.** A turn ties the last 8 names its text holds. The
  phone keeps its last 8 shots (decision 3), so an earlier one is already gone
  from the phone.

A name's state moves by these events alone. The submit and `turn.start`
rows apply whatever state the name held before, but for a name `working`
in the very turn a submit was typed over. The `turn.complete` rows apply
only to a name `working` in the turn that completes: a `queued` name whose
`turn` is that turn's id stays `queued` at its end, since its image reaches
the model only in the turn that starts with its text, and the reply of the
turn under it is not its answer.

The owner's submits are those whose `e.origin.kind` is `composer` or
`bridge`, the test the partner code uses (`link.tsx:727`). A prompt from a
plugin, a peer session, a scheduled prompt or a background task's notification
(`PromptOrigin`, `d.ts:13925-14040`) that quotes a shot's path ties
nothing. The mod keeps, for each name, a note of the latest submit whose text
holds it: whether it came from the owner and whether it carried a `turnId`.
A submit whose text holds no shot's name notes nothing, so a peer's message or
a task's notification submitted between the owner's submit and its
`turn.start` leaves the owner's note alone. The notes go into `$.store`
with the record of the main turn, for at most the 16 latest names. An Enter
typed through iTerm2's API, the Send key's and the photo checks' alike, is
expected to arrive as `composer`; the engine stamps a channel it cannot
attest as `unclassified` (`d.ts:13930-13932`), so this is unverified, and
check 1 records it. If it arrives as another kind, the tie admits that one
kind too, and still refuses prompts from plugins, peers, scheduled prompts and
background tasks' notifications (ruling 24). If that kind is `unclassified`,
which the engine also stamps on a same-user socket and on an idle notice or a
delivery receipt queued with no stamp (`d.ts:13930-13932`, `14007-14014`),
check 1 also records whether such a prompt reaches the mod during its runs
(section 6).

| Event | The name becomes |
|---|---|
| `prompt.submit` from the owner, with no `turnId`, whose text holds the name, let in (`next(e)` returned with no `drop`) | noted, for that name, as submitted idle from the owner; its state does not move |
| `prompt.submit` from the owner, with a `turnId`, whose text holds the name, let in, for a name not `working` in that turn | `queued`, its `turn` that `turnId` |
| `prompt.submit` from the owner, with a `turnId`, whose text holds a name already `working` in that turn | noted; its state does not move: the image already reached the model in that turn. The turn that later starts with the queued copy ties it again, as a resubmit does |
| `prompt.submit` of any other origin, whose text holds the name | noted, for that name, as submitted from elsewhere; its state does not move |
| a prompt the hook puts back in the box (`link.tsx:584-592`, `738-743`) | nothing: it is still in the prompt |
| a main-loop `turn.start` whose text holds the name, its note saying submitted from the owner, idle or over another turn | `working`, with this turn's id; an earlier answer's text and marks are cleared (and its image, in the later part of decision 9) |
| a main-loop `turn.start` whose text holds the name, its note saying from elsewhere, or absent | nothing: the turn ties nothing, and a `queued` name stays `queued` |
| a main-loop `turn.start`, for a name still `working` in another turn | `stopped`, "the turn's end was not heard", its `turn` kept |
| the main-loop `turn.complete` of the turn a `working` name is tied to, `answer`, with a first Stop's text or an answer that is not empty after trimming, or with marks | `answered`, with the first Stop's text or the answer |
| the main-loop `turn.complete` of the turn a `working` name is tied to, `answer`, with an empty text and no marks | `stopped`, "the turn ended without an answer", as the partner code rules (`link.tsx:688`) |
| the main-loop `turn.complete` of the turn a `working` name is tied to, `aborted`, `refusal` or `error` | `stopped`, with `FAILED`'s words (`link.tsx:62-66`) |
| the main-loop `turn.complete` of a turn a `queued` name was typed over | nothing: it stays `queued` until the turn that starts with its text |
| a main-loop `session.append` row of type `attachment` named `queued_command` whose text holds a `queued` name, the sign that Claude Code handed the queued prompt to the running turn with no image | `stopped`, "Claude took it mid-turn without the photo; look at the terminal" (ruling 29) |

So a shot recalled and submitted again from an idle prompt goes back to
`working`, and its strip back to "Claude is looking". A prompt typed over a
running turn carries that turn's `turnId` (`d.ts:14284-14286`), and the
engine queues every prompt typed mid-turn (`d.ts:14296-14298`). The photo
spec's check 2 found that such a prompt reaches the model as a
`queued_command` attachment with its image lost (section 1). Check 1 found
that Claude Code also starts a turn of its own with that text once the
running turn ends, and that this turn holds the image (Claude Code
2.1.350), when the running turn calls no more tools. A running turn that
calls a tool after the submit takes the text itself at that call, as a
`queued_command` attachment with no image, and no turn of its own starts
(check 1's rerun); the mod then files the name `stopped` (ruling 29). The submit files the name `queued` under the turn the
owner typed it over, and the turn that starts with its text ties it
(ruling 27).

- **The paste route.** A Full size shot over 256 KiB is pasted, and the prompt
  holds an image, not the path (photo spec, decision 2). The mod ties it only
  if `prompt.submit`'s attachment carries the photo's name as its
  `filename`. Check 1 finds out. If it does not, the pill stays (ruling 14),
  and the strip of a Full size shot over 256 KiB reads "In the prompt. Its
  answer shows only in the terminal" from the send on, since no turn can be
  tied to it. The phone knows both facts from its own encode.

### 5. The shot's state on the Mac

The mod files two kinds of file in its folder, each whole through
`replaceFile`, whose result it reads (`link.tsx:93-107`):

- `shots.json`: `{"shots": [{"photo", "state", "turn", "at", "reason"}]}`,
  newest first. `state` is `working`, `answered`, `stopped` or `queued`.
  `turn` is always a turn id, a string: for `working`, `answered` and
  `stopped` the turn the name was tied to (for "the turn's end was not
  heard", the turn that was not heard to end), and for `queued` the `turnId`
  that its queued `prompt.submit` carried, the turn it was typed over
  (`d.ts:14284-14286`); no event of that turn moves it (decision 4). `at`
  is the epoch seconds of the latest change. `reason` is null but for a
  `stopped` shot, whose words it holds, at most 120 characters, so the strip
  never needs a fetch to say why. The list holds every `working` entry and the
  8 latest of the others, so at most 16. Every `working` name belongs to the
  current main turn, which ties at most 8, and the table above stops any left
  from an unheard end. A new entry that is not `working` evicts the oldest
  other one past 8; a `working` entry is never evicted.
- `shot-<stem>.json`, one per shot that has an answer or marks:
  `{"photo", "turn", "text", "cut", "marks"}`. `turn` is the id of the turn
  that wrote it, `marks` decision 8's list. The later part of decision 9 adds
  `image`, its file name or null. The mod deletes the file of a
  shot that leaves `shots.json`, with `$.fs.remove` (`d.ts:4731-4750`).

**Write order.** At `turn.complete` the shot code writes each answered shot's
file first and `shots.json` after. A shot whose file did not write goes into
`shots.json` as `stopped` with "the answer could not be filed on the Mac". So
a `shots.json` that reads `answered` always follows its file. Every other
change writes `shots.json` alone: `queued` at a submit, `stopped` at
`turn.complete` or at a `turn.start` that finds an unheard end, each with its
words in `reason`. A shot moved back to `working` by a resubmit is written to
`shots.json` first and its old file deleted after, so the phone, which fetches
only on `answered`, never fetches the old answer for the new turn; a delete
that fails is overwritten by the next write of that file. `mark_photo` writes
the shot's file mid-turn with its marks and no text, while `shots.json` still
says `working`.

**A file belongs to one turn.** Every read-then-write of a shot's file treats a
file whose `turn` is not the shot's current turn in `shots.json` as absent,
so an old answer's file that a failed delete left behind is overwritten whole,
never merged into the new turn's marks or text. The daemon checks the same
match before it answers (decision 7).

**One writer at a time.** Every read-then-write of `shots.json` and of a shot's
file, from the hooks and from the tool (both tools, in the later part of
decision 9), runs on one promise chain of the
shot code's own, as the task tools' writes run on `noteChain`
(`link.tsx:201-203`, `239-243`): tool calls of one message run concurrently,
and two writes of one shot's file would lose one: two `mark_photo` calls'
marks, or, in the later part of decision 9, a `mark_photo` call's marks and
an `answer_image` call's name. There, `answer_image` reads the shot's file on
that chain before it makes a name, so a second call, concurrent or not, gets
the first one's path.

**Size.** The file fits `MARKER_MAX`, 68,096 bytes of UTF-8 (`links.py:22`),
or the daemon reads nothing. The shot code removes control characters other
than newline and tab, and lone surrogates, which `JSON.stringify` writes as 6
bytes each. It cuts the text to 16,000 code points, as `clean` cuts
(`task-line.ts:21-24`). It then counts the serialized file's UTF-8 bytes from
its code points and, while over, cuts the text by a further 1,000 code points
and sets `cut` to true. Marks hold at most 16 labels of 40 characters, a few
kilobytes, so the text always keeps room.

The daemon reads the shots in a step of its own, `step_shots`, at each
rebuild and whatever the Link cards setting, for each AGENTS row whose
provider is Claude Code and that has a conversation. It reads `shots.json`
with `links.read_json` and keeps only entries whose `photo` matches
`[a-z]{20}\.jpg` and is among the names the daemon typed into this row
(below), whose `state` is one of the four, whose `turn` is a string, whose
`at` is an `int` or a `float`, not a `bool`, and from 0 to
4,102,444,800, the range of the app's `time()` (`PanelEvent.swift:662-665`),
and whose `reason` is null or a string, which it cuts to 120 characters with
control characters and lone surrogates removed; at most 16. `turn` stays on
the Mac: the frame does not carry it.

The checks on `at` and `reason` keep one session's file from stopping every
frame. `read_json` parses with Python's `json.loads`, which takes `NaN`,
`Infinity`, `1e400` (read as infinity), `true` where a number belongs (a
`bool` is an `int`), an integer of any length, and a lone surrogate such as
`"\ud800"`. The range is checked by comparison alone, right after the type,
with no `math.isfinite`: Python compares an `int` of any size with a number
exactly, and every comparison with `NaN` is false, so the range refuses
`NaN`, both infinities and an integer of 401 digits, while
`math.isfinite` raises `OverflowError` on that integer (run on 2026-12-11
with Python 3.14.0). `sse_frame`
writes a frame with a plain `json.dumps` (`http_wire.py:134-141`), so those
go out as `NaN`, `Infinity` or an escaped lone surrogate. The app
parses each frame with `JSONSerialization` (`PanelEvent.swift:417-424`) and
refuses the whole frame when the parse fails
(`phone-app/App/PanelSession.swift:213-215`), so every phone would lose every
frame while the file stays. The page's `JSON.parse` refuses `NaN` and
`Infinity` and takes a lone surrogate (`page.html:10733`; read, not
run). An `at` of `true`, or out of range, would only set the row aside
(`PanelEvent.swift:428-436`), losing Camera and its strip. The `turn` check
keeps every state: each entry holds a turn id, `queued` ones included
(above). The review of
2026-12-11 ran the Python parses and the `JSONSerialization` refusals of
`NaN` and `"\ud800"`; this draft did not run them again. The daemon already
guards lone surrogates elsewhere (`_encodable`, `sidebar.py:4517-4524`). It reads `ready` with `links.is_ready`
there too, once its prerequisite fix is in (section 1), since `step_links`
reads it only with Link cards on. The frame's row
gains two fields:

- `shots`: `[{"photo", "state", "at", "reason"}]`, the checked entries.
  Absent when there are none.
- `shot_replies`: true while `ready` is fresh and the mod's `shot-tools.json`
  names `mcp__agents-sidebar__mark_photo`, the full name the engine gives a
  registered tool (`link.tsx:217-219`). The mod stamps that marker where it
  stamps `task-tools.json` (`link.tsx:230-237`), each tick and at each turn's
  start, with the tools' full names or the engine's refusal, and the same plain
  `$.fs.write` (`link.tsx:236`). A whole write there would run `chmod` and
  `mv` through `$.process.run` (`replaceFile`, `link.tsx:101-104`) each
  tick, two processes a second in every session (`TICK_MS`, `link.tsx:8`,
  `125-129`), and ticks that overlap would share one staging file. `ready` and
  the marker are both plain writes, so one read of either can find it empty
  or part written while the mod runs:
  `step_shots` keeps each row's last verdict through one false read of `ready`
  or of the marker, and turns `shot_replies` false at the second false read in
  a row, a rebuild later. This build registers `mark_photo` alone (ruling 19), and
  `shot_replies` asks for nothing else, so the later part of decision 9
  changes nothing here. If check 2 finds that marks miss its accuracy bar,
  the build registers no tool and the marker names none, and Camera stays
  (ruling 25). A mod from before
  this design writes `ready` and no marker, so a session running one gets no
  Camera, and neither does one whose tools the engine refused.

**The names the daemon typed** (ruling 11). The daemon keeps, for each row's
`session_id` (the pane, the key `/type-photo` takes, `sidebar.py:4425-4426`),
the last 16 shot names it typed there. `type_photo` adds the name in three
cases, each of which may have left the path in the pane: `type_keys`
returned with the one stroke landed (`typed == 1`, `sidebar.py:6421-6422`);
it returned with iTerm2 not answering the stroke (`landed.unanswered`,
`sidebar.py:6419-6420`); or the typing was cancelled after `type_keys`
began. `/type-photo` runs under the lease's held tasks, and the lease's end
cancels them (`sidebar.py:4873-4875`, `5060-5062`); the gateway ends the
lease when it stops waiting after `PHOTO_TYPE_SECONDS` and leaves its
`async with` (`phone_ports.py:729-741`; read, not run), and the lease can end on
its own.
The cancel's path adds the name before the cancel goes on, so the gateway's
504 or 503 that names the shot (decision 3) has a record a frame can follow.
Every other return typed nothing and records nothing: the checks before `type_keys`, `type_keys`'s own refusals
of a remote pane and of tmux's synchronize-panes (`sidebar.py:6323-6327`), a
write iTerm2 turned away as malformed (`sidebar.py:6413-6416`), a write iTerm2
refused (`sidebar.py:6423-6426`) and lost admission (`sidebar.py:6427-6429`).
On each of those the gateway deletes the file (`phone_ports.py:807-809`). A
Send photo's name is never recorded.

The record lives in the daemon's memory alone (ruling 17): a file would sit
in a folder every session can write, and a session could then write the record
as easily as the answer. A pane's record goes when a rebuild no longer
lists its `session_id` among the AGENTS rows, and when the daemon stops. An
agent that exits cleanly leaves its pane under SESSIONS (`sidebar.py:759-761`),
so an agent started there later begins with no names. A row that stays in
AGENTS keeps its record through `/clear`, an in-session resume, which change
only the conversation folder (`link.tsx:72`), and an exit that leaves it
`exited`. An agent started in an `exited` pane inherits the names typed into
that pane, which is what the record vouches for. Whether a running agent's row
can leave AGENTS for a rebuild and come back is not verified; if it can, its
shots read as lost track (decision 6).

So a row's `shots` come only from that row's own conversation folder and
name only photos the daemon typed into that row, and the phone follows a shot
only on the row it sent it to. A session that writes a `shots.json` claiming
a photo typed into another pane, or never typed at all, shows nothing.

### 6. What the strip shows: the shot's states on the phone

The phone keeps, for each shot it sent while the camera is open, the row's
session id, the photo's name, its bytes, the time and the last state it read.
Each frame updates every shot from its row. The strip shows the newest shot
that is not dismissed. The first line that matches gives the strip's words:

| The phone reads | The strip says | Action |
|---|---|---|
| `POST /photo` in flight | "Sending 40%" | none |
| `POST /photo` answered with a refusal that names the shot (decision 3), and no frame has named it yet | "It may be in the prompt; look at the terminal" | **Terminal**; **Send**, dimmed |
| `POST /photo` refused, naming no shot | the refusal's words, as Send photo's toast gives them | **Retake** |
| the shot last read `answered` | the answer card, after `GET /shot` (decision 7) | **Open photo** |
| the shot last read `stopped` | "Stopped: <reason>", the entry's `reason` | **Terminal** |
| the shot last read `queued` | "Queued behind Claude's turn; it goes when the turn ends. If it does not, look at the terminal" | **Terminal** |
| the row has gone from the frame | "The session has gone" | none |
| `working`, and `shot_replies` false | "The session stopped reporting; the answer is in the terminal" | **Terminal** |
| `working`, the row `blocked` | "Claude is waiting on you" | **Terminal** |
| `working`, the row `exited` | "The session ended before it answered" | none |
| `working`, the row `working`, `idle`, `unknown` or with no state | "Claude is looking", "Sent 4 s ago", aged from `at` | none |
| not named, after the row's `shots` named it `working` | "The Mac lost track of this shot; the answer is in the terminal" | **Terminal** |
| not named, the row `exited` | "The session ended; the photo was not sent" | none |
| not named, `shot_replies` false | "In the prompt. The session stopped reporting; send it at the Mac or from the terminal" | **Send**, dimmed; **Terminal** |
| not named, sent at Full size over 256 KiB, once check 1 finds no file name on the paste (ruling 14) | "In the prompt. Its answer shows only in the terminal" | **Send**, **Terminal** |
| not named, a program in front of the agent (`inFront`) | "In the prompt. <program> is in front of Claude" | **Send**, dimmed; **Terminal** |
| not named, the row `idle` | "In the prompt. Press Enter to send it" | **Send**, **Terminal** |
| not named, the row `unknown` or with no state | "In the prompt. The Mac cannot tell whether Claude is working; send it from the terminal or at the Mac" | **Send**, dimmed; **Terminal** |
| not named, the row `working` | "In the prompt. Send it once Claude finishes" | **Send**, dimmed; **Terminal** |
| not named, the row `blocked` | "In the prompt. Claude is waiting on you; answer that first" | **Send**, dimmed; **Terminal** |

- **Which fact wins.** The row's `state` comes from the hooks and the shot's
  from the mod's file, and the two can disagree for a frame or two. While
  `shot_replies` is true, the mod is running and will file the turn's end, so
  a `working` shot on an `idle` or `unknown` row stays "Claude is looking".
  Once `ready` is older than 60 s, `shot_replies` turns false and the strip
  says the session stopped reporting.
- **A shot read in an end state keeps it.** Once the phone has read a shot
  `answered`, `stopped` or `queued`, it keeps that line when the row's
  `shots` stop naming it, as after an eviction. A later entry naming it again,
  as after a resubmit (decision 4), moves it on.
- **The Mac lost track.** Eviction never drops a `working` entry from
  `shots.json` (decision 5), so a `working` shot leaves the row's `shots`
  only when the row reads another folder, after `/clear` or an in-session
  resume; when the daemon's record of the names it typed into the pane is
  gone, after the row left AGENTS or the daemon restarted; or when that record,
  which keeps the last 16 names typed into the pane, drops a name still
  `working`, after 16 more shots are typed into that pane before its turn
  ends, as when two phones send to one pane (decision 5).
- **The age.** `at` is the epoch second of the entry's latest change on the
  Mac's clock; for a `working` entry that is its turn's start. The strip ages
  it on the phone's clock, as the card ages `workingSince`
  (`PanelCardModel.swift:159`), so "Sent 4 s ago" counts from the turn's
  start, and a skew between the two clocks moves it.
- **The order of the lines.** The first line that matches wins. A shot whose
  upload was answered with its name but not a 200 sits above every "not named"
  line, so **Send** stays dimmed while the path may or may not be in the
  prompt. `shot_replies` false sits above the "In the prompt" lines, so a shot
  no frame can name never brings **Send** back after its hold.

Every line is a fact read from the newest frame and the phone's own memory of
the shot, so a phone that reconnects, or a camera that comes back from the
background, shows the right line from the next frame. Nothing is replayed. A
shot that is never submitted stays "In the prompt" until the camera closes or
the row goes. No timer guesses that no reply is coming.

- **Send** (ruling 9). The key sends `PanelRequest.prompt` with the text `"\n"`
  (`PanelRequest.swift:186-188`), the request a Reply already sends with its
  text before the newline (`PanelTray.swift:560-562`), and the daemon types
  Enter alone (section 1). Only the owner's tap sends it; the Mac never presses
  Enter on its own. It goes to the row the shot was sent to, never to the
  switcher's current target. Every row the camera offers has it, tmux pane or
  not. It is live only while all of these hold: the strip's line offers it, the
  row reads `idle` and takes a photo (`takesPhoto`,
  `PanelEvent.swift:323-325`), no request of its own is in flight, and no hold
  is on (below). Otherwise it is dimmed, with the strip's words saying why.
  - **Not on `unknown` or no state.** A Claude Code row reads `unknown` when
    its hook's working claim is older than 300 s with no command running under
    it (`WORKING_GOES_STALE_AFTER`, `sidebar.py:84`, `1855-1867`): a turn that
    may still run, where an Enter would queue and lose the image. A row with no
    state (`PanelRow.state` is optional, `PanelEvent.swift:270`, and
    `takesPhoto` lets it through) tells nothing either.
  - **The hold after a send.** A tap answered 200 puts on a hold: **Send**
    stays dimmed until a frame names the shot, in any state, or 10 s pass from
    the 200, whichever comes first. The Enter's turn starts and the mod files
    the shot `working` at that `turn.start`, which this design assumes the
    engine runs before the turn's first tool call (not verified; check 1's log
    orders the two), so a permission prompt that turn opens comes after the
    write that names the shot, and a second tap cannot reach it once that
    write is in a frame. 10 s
    is five rebuilds (`POLL_SECONDS`, `sidebar.py:4642`). It ends the hold for
    a tap that never reached the prompt, which the Mac only logs (section 1),
    and for a shot no frame will name: a paste the mod cannot tie (ruling 14),
    a path the owner deleted. How soon `turn.start` follows the Enter is check
    1's to record; the hold grows to that time, plus the read before the Enter
    (below) once the build measures it, plus two rebuilds, if that is longer. How soon a frame follows the mod's write is not measured (section
    1).
  - **What it presses.** Enter submits whatever the prompt holds: the shot's
    path, any words the owner added at the Mac, or nothing if the path was
    deleted. The key does not know which; the strip follows from the next
    frames, by the mod's table (decision 4), as for an Enter pressed at the
    Mac.
  - **What the phone hears.** A refusal from the route comes back as Send
    photo's toast gives a refusal, in the Mac's words: "it is waiting on you",
    "the agent has exited", "<program> is in front" and the rest of section 1's
    list. A 200 means the Enter was dispatched, not typed
    (`sidebar.py:4456-4457`). A refusal after that, the read's included, is
    only logged on the Mac (section 1), and the strip stays "In the prompt",
    with the key back once the hold ends.
  - **Not refused while Claude works.** `prompt_refusal` lets a working row's
    prompt through (`sidebar_rules.py:17`), so the dimming is the phone's
    alone. A tap on a frame that lags, after a turn has started, queues the
    prompt; the mod files the shot `queued`, and it goes when that turn ends
    (decision 4).
  - **The read before the Enter** (ruling 18). For a phone's `prompt` that is
    Enter alone to a Claude Code row, the request the Send key sends, `act`
    reads the pane right before it types, as `type_photo` does
    (`sidebar.py:6388-6409`): the terminal's processes and Claude Code's
    settings off the loop, then the row's `claudeState`, then
    `stroke_refusal`. Enter alone is a text whose `keystrokes` are `["\r"]`:
    `"\n"` or `"\r"` (`sidebar.py:814-824`). A phone's request is one whose
    asker is `FromGateway` (`sidebar.py:5110-5113`); the page's is `FromMac`
    (`sidebar.py:4004-4008`) and keeps today's path. A Claude Code row is one
    whose `provider` is `claude` or absent, as `photo_refusal_in` reads it
    (`sidebar.py:784-785`). A Reply and a command tile carry their text
    before the Enter (`PanelTray.swift:250-252`, `560-562`) and keep today's
    check of `prompt_refusal` against the last rebuild, as does a phone's
    `prompt` to a Codex or omp row. The read in `type_photo` becomes one
    function both call, and for the Send key it refuses with these words:
    - from `stroke_refusal` (`sidebar.py:3672-3704`): "it is waiting on
      you" for a question or permission prompt whose hook set the state
      blocked; "the agent has exited"; "the agent's state could not be read"
      when `claudeState` names no pid; "the agent's terminal is not known"
      when the row has no tty; "the terminal could not be read" when `ps` of
      the tty listed nothing; "the agent is not on its terminal" when the pid
      is not listed on that tty; "the agent's process is not Claude Code"
      when another program now holds the pid; "<program> is in front";
      "the agent's start time could not be read"; the vim NORMAL words
      (`VIM_NORMAL`, `sidebar_rules.py:7`); and, when the statusline's
      latest payload names no mode, "Claude Code's settings could not be
      read" or, with vim on, "vim mode is on and its prompt's mode is
      unknown";
    - from `type_photo`'s read around it (`sidebar.py:6396-6406`): "the
      session has gone" when iTerm2 no longer has the pane or a rebuild during
      the read dropped the row; "the agent's state could not be read" when
      iTerm2 refuses the variable's read; and, when the row's tty changed
      during the read, "its terminal changed", to which `type_photo` adds
      "; send the photo again" for its own refusal.

    A refusal is logged as `act` logs a prompt refused today
    (`sidebar.py:6440-6443`), since the route answered 200 before the read
    (`sidebar.py:4456-4457`). `stroke_refusal` has no check for a working
    agent, so a tap on a lagging frame still queues the Enter, as above. The
    read runs `ps`, which may take seconds (`sidebar.py:6388-6393`), between
    the 200 and the Enter; that time is not measured. Most of these words need
    a fact the read could not get, where an Enter typed at the Mac would land
    all the same. `type_photo` reads the same facts before the shot's stroke
    (`sidebar.py:6407`), so a row where one of them stays missing refuses the
    upload, in words the phone hears, before **Send** is ever offered. What
    reaches **Send** is a fact that changed or failed to read between the
    stroke and the tap (section 9).
- **Terminal.** The button opens the phone's terminal on the row's tmux pane,
  as the tray's tile does, over the camera. A row with no `tmuxPane` has no
  phone terminal (`PanelTray.swift:211-214`), so **Terminal** is left out of
  every line of its strip, and a line whose only action is **Terminal** shows
  none there. This is the mock's frame 3 narrowed by the code.
- **The next shot.** The camera is live in every state. A second shot typed
  while the first one's turn runs lands in the prompt, which check 2 of the
  photo spec found harmless, and its strip says to send it once Claude
  finishes.
- **The answer card** (frame 5) shows over the live view: the card's square,
  its name, the age, the text, and a thumbnail of the shot with Claude's
  marks. A text the mod cut ends with "(cut; the whole answer is in the
  terminal)". A swipe down dismisses it. **Open photo** opens frame 6: the
  shot full width, the owner's burned marks as sent, Claude's marks drawn over
  them, the legend, **Back to camera** and **Save**. In this build frame 6
  shows marks alone. In the later part of decision 9, when `GET /shot` says
  the answer has an image, the phone fetches it with
  `GET /shot-image?session=<id>&photo=<name>` for that row and shot, and
  frame 6 offers it beside the marked shot; a refused fetch leaves the text
  and the marks. **Save** writes the shot
  with Claude's marks drawn in to the photo library, add-only, which needs
  `NSPhotoLibraryAddUsageDescription` in `Info.plist` and asks the owner the
  first time.
- **Closing the camera** drops every shot it kept. An answer that comes after
  shows in the session's terminal and transcript, not on the phone.

### 7. The reply's text: `GET /shot`

The frame carries a shot's state, not its text: a frame goes to every phone
and to the page every time anything changes, and a reply runs to 16,000
characters. The phone asks each time it reads a shot it follows as
`answered` with an `at` it has not fetched for, so the answer of a resubmit
is fetched too, even when the shot reads `answered` in two frames in a row
with no `working` between them. A `stopped` shot's words come in the frame
(decision 5).

`GET /shot?session=<id>&photo=<name>` is served by the gateway, matched apart
from `phone.ROUTES` as `POST /photo` is (`phone.py:165-168`). It cannot join
`ROUTES`, which a test holds to the routes the page sends
(`tests/test_phone_panel_requests.py:312-314`), and its session check needs
the phone's own snapshot, which only the gateway keeps. The gateway:

1. parses the query: exactly `session` and `photo`, the session as
   `photo_session` takes it and the photo matching `[a-z]{20}\.jpg` (400
   `malformed query`);
2. refuses a session that the last snapshot relayed to this phone does not
   list among its AGENTS rows (404 `no such session`), as `POST /photo` does
   (`phone_ports.py:680-681`);
3. refuses a shot name this phone's pairing did not upload (404 `no such
   shot`), before any lease (ruling 22). The gateway keeps, in memory, the
   pairing behind each shot name it answered (`phone_ports.py:520` gives a
   request's pairing), at most the 16 latest names per pairing, the oldest
   dropped first, and drops a pairing's names when the pairing goes. The bound
   of 16 is this draft's proposal: the phone follows at most 8 shots
   (decision 3). A gateway restart forgets the map, and every name answered
   before it then gets 404 `no such shot`: the sender's strip shows those
   words with **Retry**, which cannot succeed, and the answer is in the
   terminal;
4. counts the request among the phone's 8 forwards (503 `too many requests
   from this phone`, `phone_ports.py:685-694`);
5. sends `POST /shot-reply` with `{"session_id", "photo"}` on a lease, as it
   sends `/type-photo` (`phone_ports.py:729-737`), and passes the daemon's
   status and JSON on as the daemon wrote them. In the later part of decision
   9 the gateway turns the answer's `image` into `true` or `false`, so the
   phone never holds an answer image's name.
   A lease it cannot get, or one that ends, answers as `_unanswered` does (`phone_ports.py:783-790`), and no answer within 10 s
   gives 504 `the panel did not answer`. A read needs less than the 30 s a
   typing may take (`PHOTO_TYPE_SECONDS`, `phone_ports.py:55`).

The daemon answers `POST /shot-reply` only on a gateway lease, as
`/type-photo` (`sidebar.py:4228-4230`, `4873-4875`), and the page's port gets
404 `not found`. It:

1. checks the body: exactly the two keys, each a non-empty string (400
   `malformed body`);
2. finds the session among its AGENTS rows now (404 `no such session`);
3. reads that row's `shots.json` again now, with `links.read_json` and
   `step_shots`'s checks, the record of typed names among them, rather than
   the last rebuild's `shots`, which a resubmit can have outrun by up to a
   rebuild; it finds the photo there (404 `no such shot`), and answers 404
   `the shot has no answer yet` unless that entry is `answered`;
4. reads `shot-<stem>.json` from the row's conversation folder with
   `links.read_json`: 422 `the answer is too long to read` when
   `links.oversized` says so, and 404 `the shot has no answer yet` when it is
   absent, not whole, or its `turn` is not the entry's `turn` (decision 5),
   so a file left from an earlier turn, or a later turn's marks written
   before its end, are never answered for this one;
5. checks it as decision 8 says, keeping `text` as a string of at most
   16,000 characters with control characters other than newline and tab, and
   lone surrogates, removed, and `cut` as a boolean, and each mark's numbers
   as an `int` or a `float`, not a `bool`, each in its own range, 0 to 1,
   by comparison before any sum such as `x + w` is taken: the comparison
   refuses `NaN`, the infinities and an integer of 401 digits, while a sum
   of that integer and a `float` raises `OverflowError` (run on 2026-12-11
   with Python 3.14.0), so the answer always encodes as JSON the app reads
   (decision 5);
6. answers 200 `{"text", "cut", "marks"}`. The state is not in it: only an
   `answered` shot gets a 200. The later part of decision 9 adds `image`.

A failed fetch puts the Mac's words in the strip with a **Retry**, since a
`GET` changes nothing. The app draws the text with `Text(verbatim:)`, so no
Markdown link or format in a reply becomes live. The request is a
`PanelRequest` with `PanelReplyLimit.onTheLoop`, 12 s, past the gateway's 10 s
wait for the daemon (`PanelRequest.swift:67`).

### 8. Marks as data: the `mark_photo` tool

The mod registers one tool at `session.start`, beside the task tools, and
serves it at `tool.call` as it serves those (`link.tsx:625-629`).

```
name: mark_photo
isDeferred: false
description: Draws marks on a photo the user sent from the Agents sidebar
  phone camera in this turn: boxes, rings, arrows and labels. Positions run
  from 0 to 1 across and down the photo as you see it, with 0,0 at its top
  left. The phone shows the marks over the photo beside your reply. Use it
  when pointing at a place in the photo answers better than words alone.
  It works only in a turn whose prompt holds a photo from the phone camera.
  Each call replaces the marks drawn before on that photo.
inputSchema:
  photo: string, optional. The photo's file name, such as
    abcdefghijklmnopqrst.jpg; its full path as the prompt shows it, with or
    without the @ and the quotes, works too. Needed only when the prompt
    holds more than one.
  marks: array of 1 to 16 marks, each one of:
    {kind: "box",   x, y, w, h, label?}   a rectangle; x, y its top left
    {kind: "ring",  x, y, w, h, label?}   an ellipse inside that rectangle
    {kind: "arrow", from: [x, y], to: [x, y], label?}   the head at "to"
    {kind: "label", x, y, text}           a pill centred on x, y
  numbers: finite, 0 to 1; w and h over 0; x + w and y + h at most 1.
  label and text: 1 to 40 characters.
```

- **Which turn a call marks.** `tool.call` carries no turn id (section 1). A
  call with an `agentId` is refused. A main-loop call marks a shot `working`
  in the turn the shot code's own record of the main loop names (decision 4),
  since the main loop runs one turn at a time. A name filed `queued` over
  that same turn is not one of its shots: its image reaches the model only in
  the turn that starts with its text, so the call is refused as for a name the
  turn did not tie, and a turn whose only names are `queued` carries no
  photo. With no record, as when the mod
  loaded with no `$.store` entry, the call is refused as a turn with no
  photo.
- **The `photo` argument.** The mod strips a leading `@` and the quotes,
  takes what follows the last `/`, and matches it to `[a-z]{20}\.jpg`; the
  folder in a full path must be the shot folder. A value that fails names the
  photo in the refusal below.
- **Refusals**, as one line the model reads, each naming the offending mark or
  photo: "Not drawn: this turn carries no photo from the phone camera", "Not
  drawn: only the main conversation marks the photo" for a subagent's call,
  "Not drawn: name the photo; this turn carries 2", counting its `working`
  names, "Not drawn: <photo> is not a phone camera photo of this turn" for a
  name the turn did not tie, "Not
  drawn: mark 3's x + w is 0.72 + 0.4, past the right edge". A mark is refused, never
  clamped or repaired. Labels lose control and bidi characters as `clean` does
  (`task-line.ts:18-23`).
- **The names the model reads.** The engine gives a registered tool the full
  name `mcp__agents-sidebar__<name>` (`link.tsx:217-219`), and that is the name
  the model sees. Every text the model reads names the tools so: the
  refusals and the context line below, and in the later part of decision 9
  `answer_image`'s description. The marker `shot-tools.json` holds the full
  names too (decision 5).
- **Effect.** The marks go into the shot's `shot-<stem>.json`. The call
  answers "Marked <photo>: 3 marks; the phone draws them beside your reply".
  A write that fails answers "Not drawn: <the error>", from `replaceFile`'s
  result.
- **On the Mac and the phone again.** The daemon checks the list again in
  `POST /shot-reply` with the same rules, a number being an `int` or a
  `float`, not a `bool`, in its range by comparison before any sum, and a
  label losing lone surrogates (decision 7), and the app drops a mark it cannot read and draws the others. Each reader bounds what it draws: 16 marks, 40
  characters.
- **How the phone draws.** Over the shot's own bytes, in the shot's pixel
  space: white, dashed (on 1.8%, off 1.0% of the long edge), 0.6% wide, labels
  as white pills with dark text at 3% of the long edge, as in frame 6. The
  coordinates are fractions of the image the model was sent. A downscale by
  Claude Code or the API keeps the fractions.

**How Claude learns the tool exists, and when it is offered.** Ruling 5 puts
nothing but the image in the prompt, so the description is the whole
instruction. The tool is offered always, in every Claude Code session with the
mod, and answers only on a turn that carries a shot.

- Offering it per turn does not work. A change of the offered tools reaches
  the model only with `breakPromptCache`, which rewrites the whole prompt
  cache and drops the model's earlier thinking, and without it the change
  waits for a new thread or a compaction (`d.ts:21588-21600`).
- `isDeferred: false` keeps its description in the tool list. Behind
  ToolSearch, the model would see a name and no description. The task tools
  live there only because a context block names them at every prompt
  (`emit-state.py:927-934`).
- The cost is the description and schema in every request of every session,
  and a tool list built again in every session running when the mod upgrades
  (`d.ts:21300-21304`). Check 5 measured both: the request after the tool
  joins reads the earlier prompt cache whole and writes about 1.8k tokens more,
  once, since Claude Code adds the tool as a message. Its token costs are read
  before the build (ruling 15). This build lists `mark_photo`
  alone (ruling 19), in every session (ruling 23). If the owner reads check
  5's cost as too high, `mark_photo` goes behind ToolSearch, its spec
  leaving out `isDeferred`, and the mod adds the context line below on each
  turn that carries a shot, whatever check 2's call rate (ruling 23): behind
  ToolSearch with no line, the model would see the name and no description.

Whether the model reaches for the tool with nothing but the description is
not known. Check 2 measures how often it does. The mod adds one block of
`context` at `prompt.submit` on each turn that holds a shot (ruling 26):
"This image came from the Agents sidebar phone camera. Your reply shows on
the phone; mcp__agents-sidebar__mark_photo points at places in it. Its
positions are fractions of the photo from 0 to 1 as you see it, so it never
needs the photo's pixel size." Nothing is typed and the owner never sees it.

### 9. The fallback: a JPEG Claude writes (not in this build)

This decision is the design of a later part (ruling 19). It is built only if
check 2 finds that marks fall short and check 4 finds that the JPEG can be
written, and rulings 10 and 12 govern it. Two security gaps come with it
(section 5). Where it joins the rest, it adds `answer_image` registered beside
`mark_photo` and named in `shot-tools.json`, `image` in the shot's file
and in `POST /shot-reply`'s answer, `image` as `true` or `false` in
`GET /shot`'s, the route `GET /shot-image`, the answer folder with its
worker and sweep, `ShotImageRequest` in the app, its rows in sections 3, 4
and 7, and its lines in the docs (section 8). This build has none of them.

For an answer that marks cannot carry, such as a sketch, the mod registers a
second tool, `answer_image`, also kept in front. It takes JPEG alone (ruling
10).

```
name: answer_image
isDeferred: false
description: Gives you an empty file to write a marked copy of the photo the
  user sent from the Agents sidebar phone camera in this turn. Write a
  baseline JPEG of at most 2576 pixels on each edge and 3 MiB into that
  file, overwriting it in place, with no Exif, comment or other metadata;
  a progressive JPEG is refused. The phone shows it beside your reply once
  the turn ends. Prefer mcp__agents-sidebar__mark_photo for boxes, rings,
  arrows and labels.
inputSchema:
  photo: string, optional. The photo's file name, such as
    abcdefghijklmnopqrst.jpg; its full path as the prompt shows it, with or
    without the @ and the quotes, works too. Needed only when the prompt
    holds more than one.
```

It ties a call to a turn, reads its `photo` argument and refuses as
`mark_photo` does.

- **Names are the Mac's.** The mod makes the name, 20 letters from `a` to `z`
  and `.jpg`, and creates the empty file in
  `~/Library/Application Support/agents-sidebar/phone-answers`. First it
  looks at the folder with `$.fs.stat` and answers "Not available: the
  panel's answer folder is missing" when the look rejects, when `kind` is not
  `dir`, or when `isLink` is true (`d.ts:4790-4803`, `7746-7764`). The mod
  never makes the folder. Then it creates the file with
  `$.fs.write(path, "", { ifVersion: 0 })`, which writes only while the name
  is absent and follows no link at the name (`d.ts:4697-4729`), and runs
  `chmod 600` through `$.process.run`, as `replaceFile` does
  (`link.tsx:101-105`). The model never names a file the Mac relays. One file
  per shot and turn: a second call gets the same path back, read from the
  shot's file on the shot code's chain, and a file of an earlier turn reads as
  absent, so its name is never handed out again (decision 5). A create that rejects answers "Not
  available: <the engine's words>".
- **What the create does not guard.** The engine says nothing of links in the
  folders above the name, and the mod walks no folder. If the folder goes
  between the look and the create, `$.fs.write` makes it again with its
  directories (`d.ts:4697`), at a mode the mod does not set. The create guards
  only against a reused name and a missing folder at the look. The guard on
  what is relayed is the gateway's walk when it reads (below): a folder the
  engine made at another mode fails the walk's 0700 check
  (`phone_photo.py:102-103`), and `GET /shot-image` answers 500.
- **The folder is the gateway's.** The gateway makes `phone-answers` at its
  start, 0700, with the photo folder's walk from the home folder, each part
  opened with `O_NOFOLLOW`, through `phone_photo.open_folder` with the
  answer folder's parts (`phone_photo.py:74-104`; decision 3).
- **The tie.** The mod records the name as the shot's `image` in
  `shot-<stem>.json`. The daemon's `POST /shot-reply` passes it on only when
  it matches `[a-z]{20}\.jpg`, and only for a shot of that row's `shots`,
  which name only photos the daemon typed into that row (decision 5).
- **The relay: `GET /shot-image?session=<id>&photo=<name>`** (ruling 12),
  served by the gateway, as photo bytes are, so the daemon never reads image
  bytes. The phone names the row and its own shot, never a file. The gateway:
  1. parses the query as `GET /shot` does: exactly `session` and `photo`,
     the photo matching `[a-z]{20}\.jpg` (400 `malformed query`);
  2. refuses a session that the last snapshot relayed to this phone does not
     list among its AGENTS rows (404 `no such session`), as `POST /photo`
     does (`phone_ports.py:680-681`), and a shot name this phone's pairing did
     not upload (404 `no such shot`), as `GET /shot` does (ruling 22), both
     before any lease;
  3. takes one image fetch per phone at a time (409 `this phone is already
     fetching an answer image`), as it takes one photo upload
     (`phone_ports.py:614-617`), so a phone holds at most 3 MiB of answer
     bytes in the gateway's memory at a time;
  4. counts the request among the phone's 8 forwards (503 `too many requests
     from this phone`, `phone_ports.py:685-694`);
  5. asks the daemon `POST /shot-reply` with `{"session_id", "photo"}` on a
     lease, as `GET /shot` does (decision 7), and passes on any status but
     200 with the daemon's words, a lease it cannot get as `_unanswered` does
     (`phone_ports.py:783-790`), and no answer within 10 s as 504 `the panel
     did not answer`;
  6. takes the answer's `image`: 404 `no such answer image` when it is null,
     and 500 `the panel named no answer image` unless it matches
     `[a-z]{20}\.jpg`, which the gateway checks again, since the answer
     crossed a process boundary;
  7. on the answer folder's worker, one thread of its own in the shape of
     `PHOTO_FOLDER_WORKER` (`phone_ports.py:60-63`), so an image read never waits
     behind a photo upload's write, nor the reverse: opens the folder by the
     walk, answering 500 `the Mac's answer folder is not safe to read`, with
     the walk's reason in the Mac's log, when the walk fails, then opens that
     name through the folder's descriptor with `O_RDONLY |
     O_NOFOLLOW | O_NONBLOCK`, so a named pipe at the name never holds the thread
     (`read_json` opens a session's file the same way, `links.py:151`); `fstat`s
     the descriptor and, before any read, refuses a file that is not a regular
     file of this user, has more than one hard link (`st_nlink` over 1), or is
     empty or over 3 MiB; reads at most 3,145,729 bytes and refuses a file that
     grew past 3 MiB since the `fstat`; then runs `phone_photo.check_jpeg`
     (`phone_photo.py:219`; section 1 lists what it admits). A refusal answers
     404 `no such answer image` for a name that is absent, and otherwise 422 `the
     answer image is not one the phone can show`, with the reason, `check_jpeg`'s
     words among them, in the Mac's log: `check_jpeg`'s own words name "the
     photo" (`phone_photo.py:202-207`), which would mislead on an answer;
  8. answers the bytes it checked, `image/jpeg`. No decoder runs on the Mac.

  The cost of the binding is one more lease request per image, which reads
  the shot's file again on the daemon.
- **The caps and the sweep.** `answer_image` lists the folder (`$.fs.list`, as
  `tick` lists its own, `link.tsx:135`) and answers "Not available: the panel's
  answer folder is full" at 2,000 entries, the photo folder's count
  (`FOLDER_FILES`, `phone_photo.py:39`). The bytes cannot be capped at the
  create: Claude writes them afterwards with its own tools, so the photo
  folder's 1 GiB cap, enforced at an upload (`phone_ports.py:715-716`), has no
  enforcer here and is not taken. The gateway sweeps the folder on its worker
  at its start and each hour (`PHOTO_SWEEP_SECONDS`, `phone_ports.py:57`): a
  file older than 7 days by mtime goes, and so does a file over 3 MiB, which no
  fetch would relay; links and other names are left and logged. A session can
  write as many bytes as the disk takes anywhere in the home folder, so this
  folder opens no new way to fill the disk. `uninstall.sh` removes it with the
  rest of the `agents-sidebar` folder (`uninstall.sh:55-70`).

Claude needs a program that draws to use this tool, such as Python with an
imaging library run through Bash. Whether one is there, whether its JPEG
passes `check_jpeg`, and whether writing the file raises a permission prompt,
is check 4.

### 10. The app: reused and new

**Reused**

- `PhotoEncoding`'s attempts, `PhotoSegments`'s filter and the size limits,
  through a `CGImage` entry (decision 2).
- `PanelActions.sendPhoto`'s request, toast progress and outcome words, with
  the `kind=shot` query and reading the new `photo` key from the 200, and
  from a refusal's body that names the shot (decision 3).
- `QRScanner`'s capture shape and authorization steps, copied into
  `CameraCapture`. The usage text in `Info.plist` already names photos
  (`Info.plist:25-26`).
- The terminal cover (`TerminalScreen`), opened from the strip on a tmux
  pane.

**New**

- `CameraScreen`: the live view, the target switcher, the shutter, the
  strip and the answer card. It replaces `UIImagePickerController` for this
  flow only. Send photo keeps the picker.
- `ShotCanvas`: strokes, text, undo, the caps and the burn into a `CGImage`.
- `ShotMarks` in `PhonePairing`: the parse of `GET /shot`'s marks with the
  tool's rules, and the drawing geometry, as pure code that `swift test` runs.
- `ShotStrip` in `PhonePairing`: decision 6's table, from a shot's last read
  state, its upload's outcome, its row, `shot_replies` and the Send key's
  hold to the line, its actions and whether **Send** is live, as pure code.
- The strip's **Send** key: `PanelRequest.prompt` with `"\n"`, sent through
  `PanelActions` as a Reply is, with its toast for a refusal, and the hold of
  decision 6 after a 200.
- In the later part of decision 9 only: `ShotImageRequest` in
  `PhonePairing`, for `GET /shot-image`.
  `PanelRequest.read` takes only `application/json` and throws on any other
  type (`PanelRequest.swift:40-47`), so this request reads a 200 as
  `image/jpeg` of 1 to 3,145,728 bytes, refusing any other type or length, and
  any other status as `read` reads a refusal. The connection takes replies up
  to 8 MiB (`MacConnection.swift:10`). Its reply limit is 80 s: the gateway's
  10 s for the daemon, 60 s for 3 MiB at the 0.42 Mbit/s a photo's body is
  given (`PHOTO_BODY_SECONDS`, `phone_ports.py:52-53`), and 10 s more, as
  `PanelReplyLimit.photo` adds (`PanelRequest.swift:79-81`). The new routes'
  refusals need no new words in the app: 400, 404, 409, 422 and 500 read by
  status, and their 503 and 504 words are ones it already knows
  (`PanelResult.swift:33-40`, `69-88`). The same holds for `GET /shot`'s
  refusals in this build.
- Frame parsing for `shots` and `shot_replies`, and `PanelRow.offersCamera`:
  `takesPhoto` and `shot_replies`.
- `NSPhotoLibraryAddUsageDescription` for **Save**.

**On the Mac**

- `link.tsx`: the shot work in the existing `turn.start`, `turn.complete`,
  `prompt.submit`, `tool.call` and two `session.append` hooks, on the shot
  code's own promise chain (decision 5), and `mark_photo` registered at
  `session.start`. `shot-tools.json` is stamped with a plain `$.fs.write`
  beside `task-tools.json`. The shot
  rules go in a pure `shot.ts` beside `task-line.ts`, which `link.tsx` calls,
  as it calls `task-line.ts`.
- `sidebar.py`: `step_shots`, the row's `shots` and `shot_replies`, and the
  held verdict of `shot_replies` per row; the in-memory record of the shot
  names typed into each pane, filled by `type_photo` once `type_keys` returns
  and dropped when the pane leaves AGENTS; `POST /shot-reply` and
  `/type-photo`'s `kind`, both answered only on a gateway lease. `act`
  reads the pane through `stroke_refusal` before a phone's `prompt` that is
  Enter alone to a Claude Code row, the Send key's request, with the read
  `type_photo` does lifted into one function both call; Reply and the command
  tiles keep today's check (ruling 18; decision 6).
- `phone.py`: `GET /shot` matched as a gateway route, as `POST /photo` is.
  `ROUTES` is unchanged.
- `phone_ports.py`: `kind=shot` in `photo_session`, the `photo` key in the
  200 and in the refusals that keep the file (decision 3), `GET /shot`
  through `POST /shot-reply`, and the in-memory map of shot names to the
  pairing that uploaded each (ruling 22). `keep_photo`, `drop_photo` and
  `sweep_folder` each open `PhotoFolder()` as written, and `keep_photo`
  counts the folder against `FOLDER_FILES` and `FOLDER_LIMIT`
  (`phone_ports.py:1297-1331`, the count at `1306`). Each takes the folder's
  parts, and so do `_drop`, `_drop_later` and `_dropped_once_written`
  (`phone_ports.py:752-778`), which carry them to the delete, so a refused
  shot is deleted from `phone-shots` and each folder is counted against its
  own limits. The shot folder's jobs run on `PHOTO_FOLDER_WORKER` beside the
  photo folder's, one job at a time (`phone_ports.py:60-63`), and the hourly
  sweep (`phone_ports.py:1347-1355`) sweeps both folders.
- `phone_photo.py`: `open_folder` (`phone_photo.py:74-104`), `photo_folder`,
  `PhotoFolder`, `typable_path`, `stroke` and `paste` (`phone_photo.py:52-60`,
  `169-188`) take the folder's parts as a parameter, since a shot's stroke
  names the shot folder; `type_photo`'s presence check opens the shot folder
  for a shot (`sidebar.py:6370-6372`). The shot folder's sweep.
- `phone_link.PROTOCOL` goes from 2 to 3, since the gateway sends the daemon
  `POST /shot-reply` and a `/type-photo` body with `kind`, which a daemon of
  protocol 2 does not take.

**In the later part of decision 9**

- `link.tsx`: `answer_image` registered beside `mark_photo` and named in
  `shot-tools.json`.
- `sidebar.py`: `image` in `POST /shot-reply`'s answer.
- `phone.py`: `GET /shot-image` matched as a gateway route.
- `phone_ports.py`: `image` turned into a boolean in `GET /shot`'s answer,
  `GET /shot-image` by session and shot through `POST /shot-reply`, and the
  answer folder's worker, which reads answer images and sweeps the folder.
- `phone_photo.py`: the answer folder's parts and sweep. The answer image's
  check is `check_jpeg` as it stands.
- The app: `ShotImageRequest`, and frame 6's answer image.

## 3. The authorization matrix, new rows

For the panel port, beside the phone access spec's matrix and the photo
spec's rows:

| Port | Route | Client certificate | Notes |
|---|---|---|---|
| panel | `POST /photo?session=<id>&kind=shot` | a live pairing's | As the photo spec's row, with the second field exactly `kind=shot`, in either order with `session` (400 `malformed session` otherwise). The shot is kept in `phone-shots`. The 200 body is `{"ok":true,"photo":"<name>"}`. The refusals that keep the file, since the path may be in the prompt, carry `"photo":"<name>"` beside `"error"`: 504 `the panel did not answer` when the daemon gives no answer in time or answers 504, and 503 by `_unanswered` when the lease ends first or `the panel stopped answering` for an answer `/type-photo` never gives (decision 3). A refusal that deletes the file names nothing. Every answer that names a shot records the pairing that uploaded it (ruling 22). |
| panel | `GET /shot?session=<id>&photo=<name>` | a live pairing's | Served by the gateway. Exactly one `session`, 1 to 256 printable ASCII characters, and one `photo` of `[a-z]{20}\.jpg`. The session must be an AGENTS row of the last snapshot relayed to this phone, and the shot one this phone's pairing uploaded (ruling 22), both checked before any lease. Counts among the phone's 8 forwards. Asks the daemon `POST /shot-reply` on a lease. Answers `{"text","cut","marks"}` from the row's own folder, the file of the entry's own turn, for an `answered` shot the daemon typed into that row; the later part of decision 9 adds `image` as `true` or `false`. Refused: 400 `malformed query`; 404 `no such session`, `no such shot` (from the gateway's map or the daemon), `the shot has no answer yet`; 422 `the answer is too long to read`; 503 `phone access is suspended`, `too many requests from this phone`, `phone access changed`, `the panel is not running` or `the panel stopped answering`; 504 `the panel did not answer`. |
| panel | `GET /shot-image?session=<id>&photo=<name>` | a live pairing's | Not in this build: the later part of decision 9 (ruling 19). Served by the gateway (ruling 12). The query as `GET /shot`'s. The session must be an AGENTS row of the last snapshot relayed to this phone, and the shot one this phone's pairing uploaded (ruling 22), both checked before any lease. One in flight per phone, and counts among the phone's 8 forwards. Asks the daemon `POST /shot-reply` on a lease which answer image belongs to that row's shot, and reads no file before the answer. The name the daemon gives must match `[a-z]{20}\.jpg`. The file is read on the answer folder's worker through the folder's walk with `O_NOFOLLOW | O_NONBLOCK`, checked by `fstat` before any read as a regular file of this user with one link, 1 to 3,145,728 bytes, read to at most one byte past that, and passed through `check_jpeg`. Answers `image/jpeg`. Refused: 400 `malformed query`; 404 `no such session`, `no such shot`, `the shot has no answer yet`, `no such answer image`; 409 `this phone is already fetching an answer image`; 422 `the answer image is not one the phone can show`, with the reason in the Mac's log, or `the answer is too long to read`; 500 `the panel named no answer image` or `the Mac's answer folder is not safe to read`; 503 `phone access is suspended`, `phone access changed`, `too many requests from this phone`, `the panel is not running` or `the panel stopped answering`; 504 `the panel did not answer`. |
| panel | `POST /action` `{"verb":"prompt","session_id","text":"\n"}`, the strip's **Send** key | a live pairing's | The phone access spec's `/action` row (`2026-11-05-phone-access-design.md:589`), unchanged; this row names what the camera sends on it (ruling 9). It types Enter alone (`keystrokes`, `sidebar.py:814-824`; `tests/test_notify.py:298-305`), and only on the owner's tap. Refused with an answer the phone hears: 400 `unknown verb` or `malformed body` (`sidebar.py:4436-4443`); 409 with `prompt_refusal_in`'s words against the last rebuild (`sidebar.py:4449-4451`): `no agent runs there`, `the session has gone`, `replies do not reach a remote session yet`, `it is waiting on you`, `the agent has exited`, `<program> is in front`, and the vim NORMAL words (`sidebar.py:756-767`, `sidebar_rules.py:12-35`). Past those, 200 `{"ok":true}` once dispatched (`sidebar.py:4456-4457`); the refusals after that are logged, not answered: lost admission, `prompt_refusal_in` again, a session iTerm2 no longer has (`sidebar.py:6434-6450`), and tmux's synchronize-panes (`sidebar.py:6323-6327`). Not refused while the session works (`sidebar_rules.py:17`); the phone dims the key then. For this request, Enter alone to a Claude Code row, `act` reads the pane through `stroke_refusal` right before the Enter, and a refusal, any of decision 6's list, is logged, not answered (ruling 18). A Reply or a command tile on the same route keeps the check against the last rebuild. A paired phone can already type any keys, Enter included, through the same route's `send` verb (section 5). |

`daemon.sock` gains `POST /shot-reply`, which `GET /shot` asks (and, in the
later part of decision 9, `GET /shot-image`), and `/type-photo` takes `kind`
and, for a shot, records the name it types into the pane (ruling 11). Both are
answered only on a gateway lease, as `/type-photo` is today
(`sidebar.py:4228-4230`, `4873-4875`), and a lease comes only from the
gateway's own process once the third prerequisite is in (ruling 21; section
1). The page's loopback port answers
`/shot-reply` 404 `not found`, since the page has no use for it.
`phone.ROUTES` does not change, so the page's request fixtures and their test
(`tests/test_phone_panel_requests.py:308-314`) hold as they are.

## 4. Failure modes, written before the code

Where a mode names a decision, the decision says how.

- **The shot is never submitted.** The strip stays "In the prompt" while the
  camera is open. The file stays for the 7-day sweep, as a photo's does.
- **The owner edits or deletes the typed path.** No turn holds the name, and
  the strip stays "In the prompt". A path edited into another shot's name
  ties to that shot, which the phone follows only on the row it sent it to.
- **The shot is submitted while Claude works.** Claude Code queues the
  prompt, and the mod files `queued` under the running turn; the strip says
  the shot waits for that turn to end. If the running turn calls no more
  tools, the turn that starts with the queued text ties it, `working`
  (check 1, ruling 27).
- **The running turn calls a tool after the submit.** Claude Code hands the
  queued text to that turn as a `queued_command` attachment with no image,
  and no turn of its own starts (check 1's rerun). The mod files the shot
  `stopped` with "Claude took it mid-turn without the photo; look at the
  terminal" (ruling 29). The model may open the photo with `Read` there, as
  it did in all 3 tries, but its reply answers the running turn's task.
- **The owner takes the queued prompt back.** No turn starts with its text
  and no attachment carries it, so the shot stays `queued`, and the strip's
  line sends the owner to the terminal.
- **The shot is recalled and submitted again.** From an idle prompt, it goes
  back to `working` and a new answer replaces the old one. Over a running
  turn, it turns `queued`. A shot already `working` in that turn keeps that
  turn's answer until the turn that starts with the queued copy ties it again
  (decision 4).
- **The path is typed but the image does not go.** The file was swept before
  the submit, or Claude Code did not attach it. The photo spec's check 3 found
  that a missing file goes as plain text with no message. The mod still ties
  the turn by its text, so the strip shows an answer written without the
  image. Check 1 found that `prompt.mention` fires for a missing file too,
  so the mod cannot tell the two apart.
- **Two shots in one prompt.** One turn carries both. Both strips turn
  `answered` with the same text, and `mark_photo` needs the photo's name.
- **More than 8 shots in one prompt.** The turn ties the last 8 (decision
  4); the phone has already dropped the earlier ones.
- **A Send photo in the same prompt.** Its path is in `phone-photos`, so the
  mod ties nothing to it, and `mark_photo` cannot name it.
- **A subagent runs during the shot's turn.** Its `turn.start` ties nothing
  and leaves the shot code's record of the main turn alone, so a later
  main-loop `mark_photo` call still marks the shot (decision 4).
- **The turn is interrupted, refused or ends on an API error.** `stopped`
  with `FAILED`'s words.
- **The turn's end is never heard**, as when the mod is stopped mid-turn and
  started again with no `$.store` entry. The next main-loop `turn.start` files
  the shot `stopped` with "the turn's end was not heard" (decision 4). Until
  then, `ready` goes stale and the strip says the session stopped reporting.
- **The turn ends with marks and no text.** The card shows the marks and no
  text.
- **The turn ends with no text and no marks.** The shot is filed `stopped`
  with "the turn ended without an answer" (decision 4), and `GET /shot` is
  never asked.
- **The upload's answer is lost after the file was kept.** The daemon did not
  answer in time, the lease ended, or iTerm2 did not answer the stroke. The
  path may be in the prompt. The gateway's refusal names the shot (decision
  3), the strip says "It may be in the prompt; look at the terminal" with
  **Send** dimmed, and the shot is followed by name from the next frame that
  names it. The daemon records the name when the stroke landed, went
  unanswered, or was cancelled by the lease's end after it began (decision 5).
  A typing cancelled before its stroke began left nothing in the pane, so no
  frame names the shot, and the strip keeps those words until the camera
  closes.
- **A prompt the owner did not submit quotes a shot's path.** A plugin's
  prompt, a peer session's message or a scheduled prompt ties nothing, since
  only a submit from the composer or the bridge ties (decision 4).
- **A delete of an old answer's file fails at a resubmit.** The file keeps its
  old `turn`, so the mod overwrites it whole at the new turn's first write,
  and `POST /shot-reply` never answers it for the new turn (decisions 5 and
  7).
- **`GET /shot` comes in right after a resubmit.** The daemon reads
  `shots.json` again at the request, finds the entry `working`, and answers
  404 `the shot has no answer yet` (decision 7).
- **A `shots.json` holds `NaN`, `Infinity`, `true` or a lone surrogate.**
  `step_shots` leaves the entry out, or drops the surrogate from `reason`,
  so the frame stays one the app and the page can parse (decision 5). A shot's
  file with such values in its text or marks is cleaned or refused the same
  way in `POST /shot-reply`.
- **The model calls `mark_photo` with a bad mark.** It reads the refusal
  naming the mark and may call again. Nothing is drawn from a refused call.
- **The shot's file does not write.** At `turn.complete`, the shot is filed
  `stopped` with "the answer could not be filed on the Mac" in `shots.json`,
  and the strip shows those words from the frame (decision 5).
  From `mark_photo`, the model reads the error.
- **The answer is longer than the file can hold.** The mod cuts it to fit
  and sets `cut`, and the card says the whole answer is in the terminal
  (decisions 5 and 6). A file over `MARKER_MAX` all the same, written by
  something else, gets 422 from `GET /shot`.
- **The mod reloads mid-turn.** The shot turn comes back from `$.store`
  (decision 4).
- **`/clear` or a resume before the answer.** The conversation id changes and
  the row reads another folder. The strip says the Mac lost track of the shot
  and the answer is in the terminal (decision 6).
- **The session has no mod, or the mod stops.** `shot_replies` is false, so
  the app offers no Camera there. A mod that stops mid-shot lets `ready` go
  stale within 60 s, and the strip says the session stopped reporting. A shot
  still in the prompt then keeps **Send** dimmed, and **Put in prompt** is
  dimmed with "The session is not reporting to the camera" (decisions 1 and
  6).
- **The target stops taking a photo while the camera is open.** **Put in
  prompt** is dimmed with the reason, and the strip goes on (decision 1).
- **The daemon restarts.** The shots' states live in the mod's files, but the
  record of the names the daemon typed lives in its memory (decision 5) and
  starts empty. Every shot typed before the restart leaves its row's
  `shots`. A shot the phone last read `working` says the Mac lost track of
  it and the answer is in the terminal; one in an end state keeps its line
  (decision 6); one still in the prompt stays "In the prompt", and the strip
  no longer follows it once it is sent. A shot typed after the restart is
  followed as usual. The record stays in memory (ruling 17).
- **A session claims a shot it was not sent.** A `shots.json` naming a photo
  the daemon typed into another pane, or never typed, shows nothing on that
  row (decision 5), and `POST /shot-reply` answers 404 `no such shot`.
- **Send is tapped while the frame lags.** The row read `idle` on the phone,
  but a turn has started on the Mac. The route lets the prompt through
  (`sidebar_rules.py:17`), Claude Code queues it and the mod files the shot
  `queued`; the strip says it waits for that turn to end, and the turn that
  starts with its text ties it (check 1).
- **Send is tapped as a permission prompt or a question opens.** The route and
  `act` judge by the last rebuild, which may not show it yet (section 1). The
  Enter would go to the prompt and pick its highlighted option. The panel's own
  Allow types `1` on the ground that "Yes is option 1 on every Claude Code
  permission prompt" (`sidebar.py:555`); whether option 1 is the one
  highlighted when the prompt opens, which an Enter picks, is unverified, and
  check 1 records it. The read before the Send key's Enter (ruling 18)
  refuses once the prompt's hook has set the row's `claudeState` to blocked
  (`sidebar.py:3672-3674`), and the refusal is logged. A prompt that opens
  after the read, or whose hook has not run by then, still takes the Enter.
- **Send is tapped as another program comes in front.** An owner who suspends
  Claude Code with Ctrl-Z at the Mac leaves the shell in front, perhaps with a
  half-typed command line. Until a rebuild shows the shell, the route lets the
  Enter through, and the shell runs that line. On a Claude Code row, the read
  before the Send key's Enter refuses it from the terminal's foreground group
  (`sidebar.py:3692-3694`; ruling 18), and the refusal is logged.
- **A dialog that raises no hook.** `stroke_refusal` reads the hook's
  `claudeState`, the terminal's processes and the vim mode
  (`sidebar.py:3662-3705`). A Claude Code dialog that writes no state through a
  hook is invisible to it, so ruling 18's read narrows where an Enter can
  land and does not close it. Which dialogs raise no hook is not verified.
- **A Reply or a command tile is sent as a dialog opens or a program comes in
  front.** They are judged by the last rebuild alone (ruling 18), so their
  text and Enter land wherever the pane is then, as today (section 5).
- **Send is tapped and the Mac refuses after its 200.** The refusal, the
  read's included (decision 6), is only logged (section 1). Nothing is typed,
  and the strip stays "In the prompt" with **Send** live again once the hold
  ends. A fact the read could not get refuses the next tap too while it stays
  missing (section 9).
- **Send is tapped twice, or on an empty prompt.** The hold keeps **Send**
  dimmed after a 200 until a frame names the shot or 10 s pass (decision 6), so
  a second tap cannot reach the first Enter's turn, nor a permission prompt
  that turn opens, once the frames name the shot. Past the hold, a tap on a
  shot no frame names (a paste the mod could not tie, a path the owner deleted)
  sends Enter to an empty prompt or to a running turn. What Claude Code does
  with either is unverified; check 1 records it.
- **The prompt holds more than the shot.** Send submits it all, words the
  owner added at the Mac included, as Enter at the Mac would.
- **The phone reconnects, or the app comes back from the background.** The
  next frame sets every strip.
- **`GET /shot` fails.** The strip shows the Mac's words and a **Retry**.
- **`shots.json` or `shot-<stem>.json` is malformed, a link, a named pipe, or
  over `MARKER_MAX`.** With the prerequisite fix in (section 1),
  `links.read_json` reads it as none, nested brackets included, without
  following the link or waiting on the pipe. The row has no `shots`, or the
  fetch answers 404 or 422. Without the fix, nested brackets would stop every
  rebuild.
- **A link or a named pipe at `ready`.** With the second prerequisite fix in,
  `is_ready` reads it as not ready without waiting, and `shot_replies` turns
  false a rebuild later. Without it, a pipe would hold the daemon's loop.
- **A second paired phone shown the row.** Every frame shows it the shot's
  name, state and `reason` (decision 5). `GET /shot` for a shot another
  phone sent answers 404 `no such shot` from the gateway's map, before any
  lease (ruling 22).
- **The gateway restarts.** Its map of shot names to pairings starts empty,
  so `GET /shot` answers 404 `no such shot` for every shot answered before
  the restart, and the sender's strip shows those words with a **Retry** that
  cannot succeed. The answer is in the terminal. A shot sent after the
  restart is followed as usual.
- **The camera is denied.** The screen says "Allow camera access in Settings
  to take photos for a session" (decision 1).
- **The app is killed in the background.** The shots in memory are lost. The
  answers stay in the transcript.
- **A daemon or gateway from before this design.** Presence refuses leases
  while `PROTOCOL` differs, as for the photo. An installed app that sends
  `POST /photo` with one field gets the photo route as today.

In the later part of decision 9 (ruling 19), four more:

- **The answer image is left empty, is not a baseline JPEG, carries metadata,
  grows past 3 MiB, or is replaced by a link, a hard link or a named pipe.**
  `GET /shot-image` refuses it, by `fstat` before any read or by `check_jpeg`
  after, without waiting on a pipe, and the answer card shows the text and the
  marks without it.
- **The answer has no image.** `GET /shot` answers `image: false`, and the
  card shows no thumbnail. A `GET /shot-image` for that shot answers 404
  `no such answer image` without opening the folder.
- **The answer folder is missing or unsafe.** `answer_image`'s look at the
  folder refuses and the model reads why. A folder made between the look and
  the create fails the gateway's walk (decision 9). `GET /shot-image` answers
  500 and the log says why.
- **The answer folder holds 2,000 files.** `answer_image` answers that the
  folder is full, and the hourly sweep makes room as files pass 7 days
  (decision 9).

## 5. Security review

The rulings of 2026-12-11 on the draft at `dfc5d6bb` settle every gap it left
open. In this build, ruling 22 closes one for a shot's text and marks, rulings
18 and 21 narrow two that stay open, and one stays open by ruling 20. Ruling
18's revision narrows the Enter's gap for the Send key alone and leaves Reply
and the command tiles where they are today. The two
gaps of the image fallback come only with the later part of decision 9
(ruling 19), and are listed at the end. Three fixes to code on `main` are
prerequisites of the build (section 1): without the first two, one session's
file could stop every frame or hold the daemon's loop, and the third is ruling
21's.

- **The typed text is unchanged in form.** The camera's shot is typed by the
  photo route into a sibling folder made and walked as the photo folder is,
  so every point of the photo spec's review holds.
- **The phone now learns a shot's name.** The photo spec's phone never named
  a file. Here the gateway answers a shot's name, and the phone names it in
  `GET /shot`'s query. The daemon takes the name only as a key into that
  row's `shots` and opens no photo by it. Send photo's answer names nothing,
  as before. In the later part of decision 9 the phone names it in
  `GET /shot-image`'s query too, and never learns an answer image's name:
  `GET /shot` gives `image` as `true` or `false` (decision 7).
- **Model-written content.** Marks and text are checked where the mod takes
  them, where the daemon reads them and where the app draws them: counts,
  lengths, finite numbers in range, control characters removed. Text is drawn
  verbatim, never as Markdown.
- **Closed against file writes: a session claiming a shot typed elsewhere**
  (ruling 11). Every session runs as the same user and can write every
  conversation folder. In the draft, a session that wrote another's
  `shots.json` could put any shot name on that card. Now the daemon shows a
  row's shot only if it typed that name into that row's pane, from a record in
  its own memory (ruling 17), which no file write reaches (decision 5). A
  claim of a photo typed into another pane, or never typed, shows nothing. The
  record is only as strong as its one way in, `/type-photo` on a gateway
  lease, which the next point narrows.
- **Narrowed, still open: any peer of this user on `daemon.sock` is taken as
  the gateway.** `LeaseListener` checks the peer's user id, with the link
  folder's mode as the other guard (`sidebar.py:5269-5272`; the folder is
  checked by `phone_link.checked_link_dir`, `phone_link.py:35`), the user
  id at `sidebar.py:5334-5339`. Once the gateway's presence has said its protocol, a
  connection from any such peer is admitted as a phone's forward on a lease
  (`sidebar.py:5350-5367`; read from the code, not run). The gateway runs as
  a launchd agent (`install.sh:70`, `575`). A session that speaks
  `daemon.sock` could have a file it put in `phone-shots` typed into a pane,
  and so recorded, and the path then shows in that pane's prompt. Through the
  same lease it could send `/action`, whose `send` verb types any keys
  (below). The gap is older than this design and belongs to the phone access
  design; this design adds the shot record to what it reaches. Ruling 21 makes
  the fix the build's third prerequisite: the daemon admits a lease only from
  the gateway's own process, the peer's pid (`LOCAL_PEERPID`) checked
  against the pid launchd reports for the gateway's job, as `install.sh:557`
  reads it, and read again when the presence reconnects. A session of the same
  user could still take the job's place through `launchctl` (inferred, not
  tried), so the fix narrows the gap to that act and does not close it.
- **Open in this build: a session can forge the answer to a shot typed into
  another card** (ruling 20). The record checks the name, not who wrote the
  answer. A session can read the shot folder and every conversation folder,
  so it can write a false text or false marks into the folder of the row a
  shot was typed into, and that card shows them (and a false image name, in
  the later part of decision 9). No check of a file tells one session's write
  from another's: sessions share one user, and any key the mod could sign
  with, every session can read. README's "What it reads, and where it goes"
  says that any session on the Mac can change what a card's camera answer
  shows (section 8). The fixes on the table stay as the draft gave them: relay
  only the shot's state and leave its answer to the terminal, which departs
  from rulings 6 and 8; or have the mod hand each answer to the daemon over a
  socket, the daemon taking it only from a peer whose pid is in the row's
  agent's process tree. This draft proposes, outside the rulings, that the
  second be reconsidered once ruling 21's fix stands, since it means nothing
  while any peer of `daemon.sock` passes as the gateway. If check 1 finds the
  tie must admit `unclassified` (ruling 24), a same-user socket prompt that
  quotes a shot's path, if one reaches the mod, ties a turn and files the
  shot's answer; that reaches nothing past this gap, since such a sender can
  already write the shot's answer file.
- **The always-listed tool.** This build registers `mark_photo` alone (ruling
  19), listed in every session, or behind ToolSearch if check 5's cost reads
  too high (ruling 23). It writes only the shot's file in the session's own folder. A prompt
  injection that calls it can draw marks on a turn that carries a shot, and
  does nothing on other turns. In the later part of decision 9, `answer_image`
  joins it and creates one empty file in the answer folder.
- **The Send key presses Enter from the phone** (ruling 9). It adds no route
  and no verb. A paired phone can already send any prompt with a newline
  through `/action` (phone access spec, `2026-11-05-phone-access-design.md:589`;
  `PanelTray.swift:560-562`), and it can type any keys, Enter included, into
  any pane iTerm2 has, by its session id, through `/action`'s `send` verb,
  which no `prompt_refusal` judges: `_action` checks `prompt_refusal_in` for
  `prompt` alone (`sidebar.py:4444-4451`), and `act` types `send`'s text as
  keystrokes (`sidebar.py:113-116`, `6472-6473`). The app has that request
  (`PanelRequest.swift:183`), though no screen of it sends one. The Send key's
  request is the narrower `prompt` verb with the newline alone, and every
  refusal of that route applies (section 3). Its risk is not a hostile phone,
  which has `send`, but the owner's own tap landing in a dialog or a program
  that came up since the last rebuild.
- **Narrowed for the Send key, still open for Reply and the command tiles:
  an Enter judged by the last rebuild.** Today the `prompt` verb checks
  `prompt_refusal` against the last rebuild, at the route and again in
  `act`, and reads nothing from the pane before it types (section 1).
  `type_photo` reads the agent's state, terminal and vim mode right before
  its stroke because "a dialog, an exit, another program or NORMAL mode may
  have come since the last rebuild" (`sidebar.py:6365-6368`). An Enter that
  lands in a permission prompt opened since then picks the prompt's
  highlighted option, and one that lands in a shell brought in front runs its
  line. Ruling 18 adds the read for the Send key's Enter alone: `act` reads
  the pane through `stroke_refusal` right before a phone's `prompt` that is
  Enter alone to a Claude Code row, as `type_photo` does
  (`sidebar.py:6388-6409`; decision 6). What stays open for the Send key: a
  dialog that raises no hook, which the read cannot see (section 4); a dialog
  that opens between the read and the Enter; and a turn that started since
  the last rebuild, since `stroke_refusal` does not refuse a working agent
  (`sidebar.py:3672-3705`). What stays open beside it: the Reply field and
  the tray's command tiles, whose text and Enter are judged by the last
  rebuild alone (`PanelTray.swift:250-252`, `560-562`; ruling 18); every
  phone `prompt` to a Codex or omp row, which `stroke_refusal` would refuse
  outright (`sidebar.py:3690-3691`); and the `send` verb, which types raw
  keys on purpose (`sidebar.py:113-116`). The fix for Reply and the tiles is
  the same read before their text, which ruling 18 first carried and its
  revision took off; it would also refuse their text on a fact
  the read could not get (section 9). A refusal from the read reaches only the
  Mac's log, since the route has answered 200 (`sidebar.py:4456-4457`). A
  refusal the phone should hear would need the route to await the typing, as
  the `answer` verb does (`sidebar.py:4453-4455`); ruling 18 keeps the log.
  The hold after a send (decision 6) keeps a second tap off the first tap's
  own turn.
- **Closed for the text and marks: a shot's answer reaches every phone shown
  its row** (ruling 22). The gateway, which knows the pairing behind each
  upload (`phone_ports.py:520`), keeps in memory which pairing sent each shot
  name and answers `GET /shot` for that name to that pairing alone, 404 `no
  such shot` to any other (decision 7). What stays: every frame lists each
  row's shots, with their names, states and `reason` words, to every phone
  shown the row and to the page (decision 5). `reason` is at most 120
  characters a session wrote.
- **What a malicious paired phone gains.** It can read the names, states and
  `reason` of the shots on the AGENTS rows of its own last snapshot, from the
  frames. It can read the answers only of shots its own pairing uploaded,
  which the gateway checks before it asks the daemon, and which its terminal
  and the card's text largely show it already. It can press Enter, or any
  key, in any pane, through `send`, as it can today.

In the later part of decision 9 (ruling 19), five more points:

- **Closed: `GET /shot-image` bound to a name alone** (ruling 12). The draft's
  route took a file name, so any paired phone that held one got the file. The
  route takes a session and a shot. The gateway refuses a session missing
  from the phone's own last snapshot, and a shot its pairing did not upload
  (ruling 22), before any lease, asks the daemon which answer image belongs to
  that row's shot, and opens only that name (decision 9). A phone reaches an
  answer image only through a shot it sent, on a row it is shown, typed into
  that row (ruling 11). The cost is one more lease request per image.
- **A route returns image bytes.** The photo spec had no route that returns a
  photo. `GET /shot-image` returns answer images, never photos: only the name
  the daemon gives for that row's shot, only files of the answer folder that
  pass the walk and `check_jpeg`, one at a time per phone and within the
  phone's 8 forwards.
- **Narrowed, open with that part: the phone decodes bytes a session wrote.**
  The photo spec ran no decoder on the Mac over bytes from the network. Here
  the phone's ImageIO decodes an image a session wrote, and a session can be
  steered by what it reads. Ruling 10 closes the PNG half: no PNG reaches the
  phone, and no new PNG walk stands in front of a decoder. What reaches ImageIO
  is a baseline JPEG that passed `check_jpeg`, the walk the photo route
  already trusts (section 1), with no metadata segment but JFIF and an ICC
  profile of at most 64 KiB. The decode of those bytes still runs on the
  phone. Ruling 19 builds no image fallback until checks 2 and 4 show that
  marks fall short and that the file can be written, so this build has no such
  decode.
- **Open with that part: a session can draw what it reads into an answer
  image.** The fallback's checks stop the gateway relaying a file outside the
  answer folder, a link, a hard link to a file elsewhere, a named pipe, a file
  that is not a baseline JPEG of the allowed shape, a file over 3 MiB, and
  metadata. The mod's look and create guard only against a reused name and a
  folder missing or linked at the look; the folder above the name is guarded
  by the gateway's walk at read time alone. None of them stops a session,
  which runs commands as the owner, from drawing anything it can read into an
  image's pixels. The reply text already carries anything a session writes,
  so the relay adds a way to show data, not a way to reach more of it. Ruling
  10 settles the format, not this. This build has marks alone, whose labels
  carry at most 16 lines of 40 characters and no pixels (ruling 19).
- **What a malicious paired phone gains there.** It can fetch the answer image
  of a shot its own pairing sent, on a row of its last snapshot, one at a
  time, and no other (ruling 22).

## 6. Measured before the build

Checks 1 and 3 ran on 2026-12-17, and checks 2, 4 and 5 in part. Each result goes into this spec, with its date,
before the code that depends on it. They need no build of the app or the
panel, only two scratch artifacts kept outside the repository, in
`.cs/local/camera-loop-checks/`:

- `probe-mod/`, a throwaway mod loaded with `--plugin-dir`. It registers
  `mark_photo` and `answer_image` with the descriptions and schemas of
  decisions 8 and 9, answers them as those decisions say, and appends every
  `prompt.submit` with its `e.origin.kind`, every `prompt.mention`,
  `turn.start`, `turn.complete` and `tool.call` it hears, each with its
  time, to a log file. `tool.call`'s input is a union over built-in and MCP
  tools (`d.ts:20795-20806`), so the log can order a turn's start against
  its first tool call; that a mod's hook hears another tool's call is read
  from the type, not run, and check 1 shows it. The engine names its tools
  `mcp__<its plugin name>__<name>` (`link.tsx:217-219`), so the probe's
  description, refusals and context line name the tools by the probe's full
  names where decisions 8 and 9 write `mcp__agents-sidebar__`; that is the one
  change from those decisions' texts, and each check records the names the
  model saw. The probe offers `answer_image` for check 4, which decides the
  later part of decision 9; the build itself registers `mark_photo` alone
  (ruling 19).
- `burn_and_encode.swift`, a script that draws decision 2's strokes and text
  onto a photo at those fractions and encodes it with the app's ImageIO calls:
  quality 0.5, the long edge stepped from 2,576 px to 1,024 px until the JPEG
  is at most 262,144 bytes.

Checks 1, 2, 4 and 5 run on the owner's Mac in a scratch Claude Code session
with `probe-mod` loaded, the stroke typed into the shot folder's path through
iTerm2's Python API as the photo checks were, with the version recorded. They
open no server and no network beyond Claude Code's own.

1. **What the mod hears of a shot.** Type a shot's mention in
   `phone-shots`, add a word and submit. Pass: the transcript holds the
   image, `turn.start`'s `e.text` holds `@"<path>"` exactly as typed, and
   `prompt.mention` reports the same path. Then type the paste of a photo over
   256 KiB and submit. Record whether `prompt.submit` lists an image
   attachment and what its `filename` holds. Then submit a mention while the
   session works. Pass: `prompt.submit` carries a `turnId`. Record whether a
   `turn.start` whose text holds that mention follows once the running turn
   ends, and whether that turn holds the image. Then delete the file before
   Enter, and record whether `prompt.mention` fires for it. If the paste
   carries no name, ruling 14's strip line applies. Last, for the Send key:
   type a shot's mention and send Enter alone the way `/action` does, through
   iTerm2's Python API with `suppress_broadcast` as `type_keys` writes it
   (`sidebar.py:6333-6334`). Pass: the turn holds the image, and the
   probe's `prompt.submit` for it, and for the first stroke's submit above,
   reads `e.origin.kind` `composer`, which decision 4's tie needs. On a fail,
   record the kind it reads, which the tie then admits (ruling 24); if that
   kind is `unclassified`, also record, from the probe's log, whether a
   same-user socket prompt or an unstamped idle notice reached the mod during
   the check's runs, as any `unclassified` submit the check did not type.
   Record the time from the Enter to the probe's `turn.start` for that turn,
   over 10 tries, and whether that `turn.start` comes before the turn's first
   `tool.call`; the hold of decision 6 is 10 s unless the slowest time plus
   two rebuilds is longer. Then send the same Enter on an empty prompt, idle and while a turn
   runs, and record whether either submits anything. Then have the model run a
   Bash command that raises a permission prompt in the default mode, and record
   which option is highlighted when the prompt opens.
   - **Result, 2026-12-17** (Claude Code 2.1.350, Haiku 5.5, the probe and
     `check1.py` in `.cs/local/camera-loop-checks/`, raw lines in
     `check1/results.jsonl`). Pass. A shot's mention in
     `~/Library/Application Support/agents-sidebar/phone-shots/`, a word
     after it, submitted: the transcript holds the image, `turn.start`'s
     `e.text` holds `@"<path>"` exactly as typed, and `prompt.mention`
     reports the same path. A pasted photo of 2,012,485 bytes reaches
     `prompt.submit` as `[Image #1]` with one `image` attachment whose
     `filename` is the shot's name, so ruling 14's strip line does not
     apply. A mention submitted while a turn runs carries that turn's id as
     `turnId`; a `turn.start` whose text holds the mention follows once the
     running turn ends, and that turn holds the image. With the file deleted
     before Enter, `prompt.mention` still fires for it; the turn starts with
     no image, and the model reaches for `Read`, which opens a permission
     dialog. **Rerun of the queued case, 2026-12-17** (Claude Code 2.1.351,
     Haiku 5.5, Code Mode on, the probe; steps `queued_plain`, `queued_tools`
     and `queued_paste` of `check1.py`). Over a running turn that calls no
     tool, 3 of 3 queued mentions and 1 of 1 queued paste started a turn of
     their own once it ended, and that turn held the image. Over a running
     turn that calls tools, 3 of 3 queued mentions reached that same turn at
     its next tool call as a `queued_command` attachment with no image, and
     no turn of their own started; the model then opened the photo with
     `Read` in all 3 and answered only the running turn's task. The kit hands
     that attachment to a mod as a `session.append` row named
     `queued_command` (`d.ts:16872-16895`). With the build's mod at `dc7eae30` in
     the same scratch session, the tool case filed the shot `stopped` with
     ruling 29's words and the tool-free case `answered` from its own turn
     (`check1/live-mod-dc7eae30-shots.json`). The Send key's Enter, typed alone after a mention through
     iTerm2's Python API with `suppress_broadcast`, submitted in 10 of 10
     tries, each turn holding the image, and `prompt.submit` read
     `e.origin.kind` `composer` for it and for the typed stroke above, so
     the tie admits no other kind (ruling 24). From the Enter to the probe's
     `turn.start`: 165 to 257 ms over the 10 tries, median 193 ms;
     none of those turns called a tool, and in the two turns that did (the
     `Read` above and the `Bash` below) `turn.start` came first. The
     probe's `tool.call` hook heard both built-in calls. The hold of
     decision 6 stays 10 s: the slowest time plus two rebuilds is far under
     it. An Enter on an empty prompt, idle or while a turn runs, submits
     nothing. A Bash command that needs permission in the default mode opens
     its dialog with option 1, **Yes**, highlighted, as the `Read` dialog
     above did: an Enter that reaches an open dialog approves it.
2. **Marks land where they belong.** This is the riskiest assumption of the
   design. Score set A: 20 synthetic photos, each with one target, a filled
   shape of a colour and kind drawn per run, 5% to 15% of the long edge, at a
   position drawn per run, among 4 distractors. Burned into each, in the
   owner's orange and the decision 2 sizes, a question naming the target.
   Score set B: 10 photos of real desks and screens, each target's box marked
   by hand before the run. Encode each with `burn_and_encode.swift`, type its
   stroke, submit it with nothing else, and read the `mark_photo` calls from
   the probe's log. Score each shot's first box or ring by the distance
   from its centre to the target's centre, as a fraction of the long edge, and
   by intersection over union with the target's box. A shot with no
   `mark_photo` call counts against the call rate below and is left out of
   the accuracy figures, which state how many shots they cover. Run it on each
   model the owner uses in Claude Code.
   - The bar, set before the run: in each set, a median centre error of at
     most 0.03 of the long edge, a 90th percentile of at most 0.08, and an
     intersection over union of at least 0.3 for 80% of shots.
   - Also record how many shots get a `mark_photo` call at all, with
     nothing in the prompt but the image. The bar: at least 8 of set B's 10.
   - If accuracy fails, marks fall short: the later part of decision 9 is
     built if check 4 finds that the JPEG can be written (ruling 19), its
     images measured the same way. `mark_photo` is then not built, and
     `shot_replies` asks for a marker that names no tool (ruling 25). If the call rate fails and accuracy passes, the mod adds
     the context line of decision 8 (ruling 13) and the call rate is
     measured again with it.
   - **Result, 2026-12-17, set A** (Claude Code 2.1.351, Opus 5.5 and Fable
     5.2, `check2.py` in `.cs/local/camera-loop-checks/`, raw lines in
     `check2/results.jsonl`, the same 20 shots in each run). The probe offered
     `mark_photo` alone. Code Mode, which the owner's settings turn on, keeps
     every MCP tool out of the model's tool list until the model searches for
     one (check 5). Each model ran twice: with Code Mode off and
     nothing in the prompt but the image, as this check states, and with Code Mode on
     and decision 8's context line.

     | Model | Code Mode | Shots with a call | Median error | 90th percentile | IoU of 0.3 or more |
     |---|---|---|---|---|---|
     | Opus 5.5 | off, no line | 20 of 20 | 0.0009 | 0.0018 | 20 of 20 |
     | Opus 5.5 | on, the line | 13 of 20 | 0.0009 | 0.0018 | 13 of 13 |
     | Fable 5.2 | off, no line | 20 of 20 | 0.0003 | 0.0004 | 20 of 20 |
     | Fable 5.2 | on, the line | 20 of 20 | 0.0003 | 0.0004 | 20 of 20 |

     All four runs meet the accuracy limits. Opus's median and 90th
     percentile match across its two runs because it drew the same box on
     shots 8 and 14 in both, and those shots sit at those ranks. In each of
     the 7 Opus shots with no call, Opus wrote a script whose first step read
     the shot's pixel size with `sips`, a shell command that asks for
     permission in the default mode. The harness refuses every permission
     prompt but the probe's own, which ended those turns. Of the 7 scripts, 3
     would have called `mark_photo` next, 2 searched for the tool first, and
     2 only read the size. A 3-shot pilot with Code Mode on and no line gave
     Opus no call at all. Set B's result follows.
   - **Rerun with a clause, 2026-12-17** (Opus 5.5, Code Mode on, raw lines
     marked `CAMERA_PROBE_CONTEXT=2`). The owner chose to add decision 8's
     line with one more sentence: "Its positions are fractions of the photo
     from 0 to 1 as you see it, so it never needs the photo's pixel size."
     Shots 0 to 16 compare with the run above: 12 of 17 got a call, against
     10 of 17 there, and the other 5 stopped at the same `sips` prompt.
     Shot 17's turn gave its first reply 17 minutes after its prompt, with the
     Mac at a load of 29, so the harness typed shots 18 and 19 into a running
     turn; these figures leave out shots 17 to 19. The clause does not remove
     the prompt.
   - **Result, 2026-12-17, set B** (Claude Code 2.1.351, `check2.py` with
     `CHECK2_SET=B`, raw lines marked `"set": "B"` in `check2/results.jsonl`).
     The owner asked Claude to gather the photos: 10 CC0 pictures of desks,
     workspaces and screens from Wikimedia Commons (`check2/setB/sources.json`,
     8 of them from one stock source), cropped to 2576 by 1932. A Claude
     subagent marked each target's box before any run, from grid and zoomed
     views (`check2/setB/boxes.json`, `preview.jpg`). Three targets are under
     8% of the width.

     | Model | Code Mode | Shots with a call | Median error | 90th percentile | IoU of 0.3 or more |
     |---|---|---|---|---|---|
     | Opus 5.5 | off, no line | 10 of 10 | 0.0033 | 0.0054 | 9 of 10 |
     | Opus 5.5 | on, the built line | 10 of 10 | 0.0027 | 0.0064 | 9 of 10 |
     | Fable 5.2 | off, no line | 10 of 10 | 0.0017 | 0.0056 | 9 of 10 |
     | Fable 5.2 | on, the built line | 10 of 10 | 0.0013 | 0.0082 | 8 of 10 |

     All four runs meet the accuracy limits and the call rate. Every run
     misses IoU on the microphone, 4.6% by 2.3% of the photo: each model put
     a ring on it, its centre at most 0.006 off, about five times the target
     box's area. Fable with Code Mode on put the pen's ring 0.079 off, with no
     overlap. With Code Mode on and the built line, Opus called on all 10,
     against 13 of 20 in set A: no shot here led it to read the pixel size
     with `sips` first. Check 2 passes on both sets.
3. **Burned annotations read after the encode.** With
   `burn_and_encode.swift`, burn a random three-word phrase and a ring at
   decision 2's sizes into 10 photos, encode them at 1,024 px and quality 0.5,
   send them, and ask the model to transcribe the words. Pass: all 10 exact.
   The owner also reads them on the phone. On a fail, try the text at 7% and
   the stroke at 1.2%, and record what passes.
   - **Result, 2026-12-17** (Claude Code 2.1.351, Haiku 5.5, `check3.py`
     beside `burn_and_encode.swift` in `.cs/local/camera-loop-checks/`, raw
     lines in `check3/results.jsonl`). Both halves pass, the model's and the
     owner's reading on the phone. The 10 photos are macOS desktop
     pictures, one landscape (Sonoma) and nine abstract, orange shapes under
     the orange ring among them. Each got three words drawn at random from
     `/usr/share/dict/words` and a ring at a random place, burned in at
     decision 2's sizes (text 5% and stroke 0.8% of the long edge), and the
     script encoded it at 1,024 px and quality 0.5, 58,725 to 140,789 bytes.
     The harness typed each as a shot's mention in `phone-shots` into a
     cleared conversation, with a request to transcribe the words: all 10
     answers exact. The owner read the same 10 files on the phone in Files,
     from iCloud Drive: words and ring were legible in every one. The sizes
     stay.
4. **The fallback can be written.** In the default permission mode, with
   `answer_image` offered, send a shot that asks for a sketch. Record whether
   the model calls the tool, what program it draws with, whether writing the
   file raises a permission prompt, and whether the result passes the walk
   and `check_jpeg`, with `check_jpeg`'s words when it does not (a
   progressive JPEG or an Exif segment, say).
   - **Result, 2026-12-17, in part** (Claude Code 2.1.351, Opus 5.5,
     `check4.py` in `.cs/local/camera-loop-checks/`, raw lines in
     `check4/results.jsonl`). The shot was the Sonoma desktop picture with
     "Sketch a small red house on this hill" burned in, typed as a shot's
     mention and sent with Enter alone. The harness answered each permission
     dialog. In runs 3 to 5 it read the waiting tool call's exact input from the
     transcript, approved only image commands (`magick`, `sips`) and
     read-only ones, with any file they write under the shot, answer or
     scratch folders, and refused the rest, which ends the turn.
     - With Code Mode on, as the owner's settings have it
       (`CLAUDE_CODE_EXPERIMENTAL_CODE_MODE`), the model never saw
       `answer_image`. Under Code Mode the model reaches an MCP tool only
       through `searchTools`, whatever `isDeferred` says. Asked, with no tool call,
       to name every tool it could call whose name holds "camera", the model
       answered `NONE`; with Code Mode off it named both. In two runs it drew
       with ImageMagick into its scratchpad and opened the result in PureRef,
       as the owner's global instructions ask, and wrote no answer file.
     - With Code Mode off, the model called `answer_image` first in 2 of 3
       runs, with no input, and got the path of an empty file of mode 0600 in
       `phone-answers`, a folder of mode 0700. In runs 4 and 5 it then asked to
       import Pillow through mise, which the harness refused, so no run wrote
       the file. Run 3 stopped at its first command, which looked for mise's
       Python and for ImageMagick, when the harness failed to read the dialog.
       The mise Python 3.14 on this Mac has no Pillow, so that route fails
       anyway.
     - Every Bash command raised a permission prompt in the default mode, the
       `magick` commands included, so writing the file through Bash raises
       one.
     - Written by hand with ImageMagick's defaults (`magick <shot> -draw ...
       <path>`): into the empty 0600 file that `answer_image` returns, the
       JPEG keeps mode 0600 and passes the walk and `check_jpeg` (baseline,
       no Exif, 186,886 bytes at 2,576 by 2,576 px). The same command to a new
       path makes a file of mode 0644, which the walk refuses.
     - Not measured: a file the model writes itself, and whether the model
       finds `answer_image` under Code Mode once the context line names it.
5. **The cost of the always-listed tools.** Read `/context` in a scratch
   session with no tool, with `mark_photo` alone and with both tools
   registered, and record the differences in tokens. This build's cost is
   `mark_photo`'s (ruling 19); the figure for both serves the later part of
   decision 9. Then, in a session already some turns in, load the
   probe with the tools added, as a mod upgrade does, and record the cache
   read and cache write tokens of the next request beside the request before.
   These costs are read before the build (ruling 15). A cost the owner reads
   as too high puts `mark_photo` behind ToolSearch with the context line on
   a turn that carries a shot (ruling 23).
   - **Result, 2026-12-17** (Claude Code 2.1.351, Opus 5.5, a
     headless `claude -p /context` in the scratch folder with the owner's user
     settings and the probe registering no tool, `mark_photo` or both; the
     JSON in `check5/`).
     - Code Mode off, the default of `claude -p`: `mark_photo` alone adds
       1.1k tokens to the loaded MCP tools (5.8k to 6.9k), and both tools add
       1.4k (to 7.2k; `answer_image` 334). The context used reads 84.1k,
       85.2k and 85.5k of 400k.
     - Code Mode on, as the owner's settings have it: every MCP tool sits
       behind `searchTools` and counts 0 tokens, the probe's included, and
       the context used reads 70k in all three. The tools cost nothing there,
       and the model does not see them (check 4), so ruling 23's "listed in
       every session" does not hold under Code Mode.
     - The upgrade (`check5-upgrade.sh`, the JSON beside the others): two
       headless sessions of five turns, one with Code Mode off and one with it
       on. Each turn asks for a one-word reply, which takes one request and no
       tool call. Turns 2 to 5 resume the session in a new process; in turns
       1 to 3 the probe registers no tool, in turns 4 and 5 `mark_photo`.

       | Code Mode | Request | Cache read | Cache write |
       |---|---|---|---|
       | off | turn 3, no tool | 95,747 | 685 |
       | off | turn 4, `mark_photo` added | 96,432 | 2,492 |
       | off | turn 5 | 98,924 | 686 |
       | on | turn 3, no tool | 82,189 | 685 |
       | on | turn 4, `mark_photo` added | 82,874 | 1,229 |
       | on | turn 5 | 84,103 | 686 |

     - Code Mode off: the request after the tool joins reads from the cache
       every token the request before it read or wrote (96,432 is 95,747 and
       685), so the prompt cache is not written again. It writes 1,807 tokens
       more than the turns around it, once: one system message that says the
       tool "just became available", carries its description and schema in a
       `tool_addition` block, and lists the MCP servers that still need a
       login. Claude Code 2.1.351 adds a tool that joins a session this way
       (a `deferred_tools_delta` entry in the transcript) and leaves the tool
       list of the first request unchanged.
     - Code Mode on: the same request writes 544 tokens more, once: the probe
       server's instructions and Code Mode's list of connected servers, which
       now names the probe. The tool's name appears nowhere.
     - Not measured: an upgrade of the mod inside a running interactive
       session. These runs load the probe with the tool in a new process that
       resumes the session; that a live upgrade takes the same path is an
       inference.

## 7. Tests

The live proof is the checks above. These tests prove each side without a
live Claude Code.

- **The mod** (`plugin/hooks/shot.test.tsx`, on `test-world.tsx` as the task
  and partner tests run). A turn whose text holds one shot stroke files
  `working`, then `answered` with the turn's text; a Send photo's stroke files
  nothing. Two strokes tie two shots to one turn, and nine tie the last
  eight. An `aborted` turn files `stopped` with "the turn was interrupted". A
  submit over a running turn files `queued` with that turn's id as its
  `turn`, and the next main-loop turn whose text holds that name ties it
  `working` with its own id; a turn holding it with a note from elsewhere
  leaves it `queued`. A main-loop `session.append` row named
  `queued_command` whose text holds a `queued` name files it `stopped` with
  ruling 29's words; the same row for a name `working` in that turn, or
  from a subagent, files nothing. A name filed `queued` over turn X stays `queued` at X's
  `turn.complete`, with no shot file written for it, and a `mark_photo` call
  in X naming it is refused with
  "Not drawn: <photo> is not a phone camera photo of this turn"; with no
  `photo` argument and no `working` name in X, the call is refused as a turn
  with no photo. A name `working` in X whose path is submitted again over X
  stays `working` and turns `answered` with X's reply. An owner's idle
  submit holding a name, then a peer's prompt holding no name, then the
  `turn.start` of the owner's text, files the name `working`. A shot submitted again from an idle prompt goes back
  to `working` with its old answer cleared. A `working` shot left from an
  unheard end turns `stopped` at the next main-loop turn. A Stop hook that
  sends the turn on keeps the first Stop's text. A reload mid-turn still files
  the answer. A subagent's `turn.start` mid-turn, then a main-loop
  `mark_photo` call, marks the shot; a subagent's call is refused. Eight
  `working` entries and nine others keep the eight and the latest eight
  others, and the evicted one's file goes. The shot's file is written before
  `shots.json`, and a shot file whose write fails files `stopped` with its
  words in the entry's `reason`. A resubmit writes `working` before it deletes
  the old file. A 16,000-character answer of 4-byte characters,
  and one of lone surrogates, gives a file of at most 68,096 bytes with
  `cut` set as it says. `mark_photo`'s refusals each give their exact words, a
  name the turn did not tie among them, and marks are replaced on a second
  call. Two `mark_photo` calls started together leave the shot's file whole,
  with one call's marks. `mark_photo` takes its `photo` as the bare name, as
  the full path, and as the path with `@` and quotes, and refuses a path in
  `phone-photos` with its words. A turn that ends `answer` with an empty
  text and no marks files `stopped` with "the turn ended without an answer".
  A shot path in a prompt from a plugin or a peer ties nothing, and a queued
  one from a peer leaves the name's state alone. A shot file left from an
  earlier turn, by a delete that failed, is overwritten whole by the next
  turn's `mark_photo`, with no old text in it. A reload between the Stop
  hook's note and `turn.complete` keeps the first Stop's text.
  `shot-tools.json` is written with `$.fs.write`, with no process run. A subagent's `turn.start` between the main loop's
  reply and the Stop hook's note keeps that reply as the first Stop's text.
  `shot-tools.json` names `mcp__agents-sidebar__mark_photo`, and the mod
  registers no other shot tool.
- **The daemon** (`tests/test_phone_shots.py`), with the three prerequisite fixes
  in (section 1), whose own tests land with them on `main`. With Link cards
  off, a conversation folder with a `shots.json` gives the row its `shots`. An
  entry with a bad name, state or time is left out, and a link, a named pipe,
  an oversize file or a `shots.json` of 68,000 `[` gives none and the rebuild
  goes on. A `queued` entry whose `turn` is the running turn's id is kept,
  and an entry with no `turn`, or a `turn` that is not a string, is left
  out. An entry whose `at` is `NaN`, `1e400`, `true`, `-1`,
  4,102,444,801 or an integer of 401 digits is left out, the rebuild going
  on, a `reason` with a lone surrogate comes out
  without it, and the frame then encodes as JSON with no `NaN` or
  `Infinity` in it and no lone surrogate escape. A named pipe at `ready` leaves the rebuild running and
  `shot_replies` false. `shot_replies` follows `ready`'s age and the marker's
  `mcp__agents-sidebar__mark_photo`; one false read of `ready` keeps it true
  and a second in a row turns it false. `POST /shot-reply` on a lease answers
  the fixture's text and marks, refuses each malformed body with its words,
  refuses a photo not in the row's `shots`, answers 404 for a shot that is not
  `answered` and 422 for an oversize file, and drops a bad mark from the
  answer, a mark with `NaN`, `1e400`, `true` or an integer of 401 digits
  among its numbers included, that integer as `w` beside an `x` in range
  among them;
  a text with a lone surrogate comes back without it, and the 200 has no
  `state`. With the last rebuild's `shots` reading `answered` and
  `shots.json` rewritten `working` since, it answers 404 `the shot has no
  answer yet`; with `shots.json` `answered` in turn B and the shot's file
  of turn A, it answers the same. The page's port answers it 404. `/type-photo` with `kind: shot` types
  the shot folder's path, and with any other `kind` answers 400.
  The typed-name record (ruling 11): a `shots.json` in pane A's conversation
  folder naming a shot typed into pane B, or one never typed, gives A no
  `shots`, and `POST /shot-reply` for it answers 404 `no such shot`; a shot
  `/type-photo` typed into A shows on A. A `/type-photo` refused before
  `type_keys`, one `type_keys` refuses for tmux's synchronize-panes, and one
  whose write iTerm2 refuses each record nothing; one whose stroke iTerm2 did
  not answer (504) is recorded, and so is one whose lease ends while
  `type_keys` runs; one whose lease ends during the read before
  `type_keys` records nothing. The record keeps a pane's last 16 names across
  a change of its conversation, goes when the pane leaves AGENTS, and a new
  `Server` starts with none. A Send photo's `/type-photo` records nothing.
  The read before the Send key's Enter (ruling 18): a phone's `prompt` of
  `"\n"` to a Claude Code row answers 200, and with a `claudeState` of
  blocked, another program in the terminal's foreground group, vim NORMAL
  mode, or vim on in the settings with a statusline payload that names no
  mode, it types nothing and logs `stroke_refusal`'s words; with the read
  passing it types the Enter; a phone's Reply, `"hello\n"`, to a Claude Code
  row with a `claudeState` of blocked in the pane but not yet in the last
  rebuild types with no read, as today; the page's `prompt`, and a phone's
  `"\n"` to a Codex row, type with no read. `keystrokes("\n") == ["\r"]` is already pinned
  (`tests/test_notify.py:298-305`).
- **The gateway** (`tests/test_phone_shot.py`), over real sockets with real
  TLS, as the photo's gateway tests run (`tests/test_phone_photo.py:1-2`), on a workhorse
  through `wh`. A shot keeps its file in `phone-shots`
  and answers its name; a Send photo keeps `phone-photos` and answers
  `{"ok":true}`; a second field other than `kind=shot` answers 400, and
  `kind=shot` before `session` is taken. A shot whose `/type-photo` times
  out, whose lease ends, or whose daemon answers 504, keeps its file and
  answers its name beside the error; a shot the daemon refuses is deleted from
  `phone-shots`, and the count of `phone-photos` is not touched. The
  hourly sweep sweeps both folders.
  `GET /shot` for a session missing from the phone's last snapshot answers
  404 without a lease, passes the daemon's answer on otherwise, and a ninth
  request in flight answers 503. `GET /shot` from a second pairing, for a
  shot the first one sent, answers 404 `no such shot` without a lease, and a
  gateway started again answers 404 `no such shot` for a name the one before
  answered (ruling 22).
- **The later part of decision 9** (ruling 19), only if it is built. The
  mod: `answer_image` refuses a missing folder and a link in its place, and
  never makes the folder; it returns the same `.jpg` path twice for one
  shot, and its schema takes no format; two `answer_image` calls started
  together create one file and return its path to both; a `mark_photo` call
  and an `answer_image` call started together leave the shot's file with
  both the marks and the name; at 2,000 entries in the folder it answers that
  it is full. The gateway (`tests/test_phone_shot_image.py`): `GET /shot`
  turns `image` into `true` or `false`. `GET /shot-image` (ruling 12): a session missing from the phone's last
  snapshot answers 404 without a lease; the old `?name=` query answers 400
  `malformed query`; a daemon answer of `image: null` answers 404 `no such
  answer image` and opens no file; a daemon answer naming `x.png` or
  `../a.jpg` answers 500 `the panel named no answer image` and opens no
  file; a daemon refusal comes back with its status and words; the fixture
  JPEG the daemon names for that row's shot comes back byte for byte. A link, a
  hard link, a named pipe, an empty file and a 3 MiB plus one byte file each
  get their status and words without a read; a progressive JPEG and a JPEG with
  Exif each answer 422 `the answer image is not one the phone can show`, with
  `check_jpeg`'s words in the log. A named pipe answers at once and leaves the
  worker free for the next read. A second image request in flight answers 409.
  A folder of mode 0755 answers 500. The hourly sweep deletes a file over 3 MiB
  and one older than 7 days. A request from a pairing that did not send the
  shot answers 404 `no such shot` without a lease (ruling 22). The app:
  `ShotImageRequest` reads a 200 of `image/jpeg` as its bytes and refuses a
  200 of any other type or of more than 3,145,728 bytes.
- **The route list.** `tests/test_phone_panel_requests.py:308-314` runs
  unchanged: `ROUTES` gains nothing, and the `GET /shot` request (and, in
  the later part, `GET /shot-image`) stays out of the named `fixtures` that
  `PanelRequestFixtureTests.swift:120-133` writes to `Fixtures/panel-requests`
  (`tests/test_phone_panel_requests.py:26-29`), which hold the page's
  requests alone.
- **The app's requests** (`ShotRequestTests.swift`, in the shape of
  `PhotoRequestTests.swift:11-40`, which reads the app's bytes with the Mac's
  own `phone.admit_request` and `photo_session`). The shot request reads as
  the photo route with its session and `kind=shot`; `GET /shot` reads as
  its gateway route with `session` and `photo`; each of its refusals reads
  as the refusal it is. A 504 and a 503 body of the shot request that carry
  `"photo"` beside `"error"` read as their refusal with the shot's name,
  which the camera then follows; a refusal body with no `photo` reads as the
  refusal alone, and a `photo` that does not match `[a-z]{20}\.jpg` is
  refused as a reply the app cannot read. The Send key's request
  reads as `/action` with the verb `prompt`, the row's session and the text
  `"\n"`. Fixtures in `Fixtures/shots`.
- **The app** (`swift test`). `ShotMarks` parses a valid list exactly and
  drops each invalid mark. `ShotStrip` gives each line of decision 6's table
  its words and actions, and **Send** live only on an `idle` row that takes a
  photo: dimmed on a `working` row, a `blocked` one, an `unknown` one, one with
  no state and one with a program in front, on a row whose `shot_replies` is
  false, after an upload answered with the shot's name but not a 200, and
  during the hold, which ends when a frame names the shot or 10 s after the
  200. On a row with no `tmuxPane`, no line offers **Terminal**. **Put in
  prompt** is dimmed while an upload is in flight and on a row whose
  `shot_replies` is false. A shot read `answered` again with a new `at`
  asks `GET /shot` again. The `CGImage` entry of
  `PhotoEncoding` sends a
  4000 by 3000 noise image with strokes burned in at most 262,144 bytes and at
  least 1,024 px on the long edge, and passes `PhotoSegments`.
- **The Simulator.** The Simulator has no camera, so `CameraScreen`'s UI test
  feeds a fixture image where the capture would be. It draws a stroke, puts
  the shot in the prompt, and checks that the stand-in pane got one
  `@"<path>" ` stroke in `phone-shots`. The driver then writes the
  conversation's `shots.json` and `shot-<stem>.json` with a fixture answer,
  and the test checks the strip's words for `working`, the answer card's text
  and the number of marks drawn. Before that, with the stand-in row `idle`,
  it taps **Send** and checks that the stand-in pane got one `\r` stroke and
  nothing else.

## 8. Docs

- `README.md`: "Using it" gains the camera. "What it reads, and where it goes"
  gains the shot folder and its 7 days, the `mark_photo` tool in every Claude
  Code session, that a reply's text and marks reach the phone that sent the
  shot, and that any session on the Mac can change what a card's camera answer
  shows (ruling 20).
- `docs/usage.md`: "Mobile access" gains "The camera": where it is offered,
  the strip's states, sending with the strip's **Send** key, Enter at the Mac
  or the phone's terminal, that **Send** submits whatever the prompt holds,
  and that a shot sent while Claude works waits for the turn to end, or stops
  when Claude takes it mid-turn without the photo. It also
  says that the Mac reads a Claude Code pane before it types the **Send** key's Enter,
  that a refusal then shows only in the Mac's log, among them refusals for a
  fact it could not read where an Enter at the Mac would land, and that Reply
  and the command tiles type without that read (ruling 18). "Uninstalling" names the shot folder.
- `docs/development.md`: "Phone access wiring" gains `GET /shot`,
  `POST /shot-reply`, `kind=shot`, the daemon's record of typed shot names,
  the gateway's map of shot names to pairings and the read before the Send
  key's Enter. "The files" gains `plugin/hooks/shot.ts`. "What the panel keeps
  on disk" gains `shots.json`, `shot-<stem>.json` and the shot folder. "Tests" gains the new tests. "Design
  records" gains this spec.
- The later part of decision 9, if built, adds to these: the answer folder
  and its 7 days, `answer_image` in every Claude Code session, that an answer
  image is a JPEG, `GET /shot-image`, and the answer folder in
  "Uninstalling" and "What the panel keeps on disk".

## 9. Known limits

1. **The tie rests on the typed path.** An owner who edits the path in the
   prompt breaks the tie, and the strip stays "In the prompt".
2. **A shot sent while Claude works waits, or stops.** Ruling 1 lets the
   next shot be taken during a turn, and Claude Code queues the prompt. Over
   a turn that calls no more tools, it starts a turn with the prompt once
   that turn ends, and that turn holds the image; the strip says the shot
   waits meanwhile. Over a turn that calls a tool, Claude Code hands the text
   to that turn without the image, and the shot stops (check 1's rerun,
   ruling 29), so the owner takes it again once Claude finishes.
3. **Marks are only as good as the model's sense of place.** Check 2 measures
   it. Nothing on the Mac corrects a mark.
4. **Answers that arrive after the camera closes are not on the phone.** No
   route returns a photo to draw them on.
5. **The phone terminal needs tmux.** A session outside a tmux pane has no
   **Terminal** button; **Send** works there all the same.
6. **Send photo is not followed.** Only a camera shot, in `phone-shots`, gets
   a strip and marks (decision 3, ruling 16).
7. **Send presses Enter, nothing more.** It submits whatever the prompt holds
   and cannot tell the shot from words added at the Mac.
8. **A daemon restart loses track of the shots typed before it.** The record
   of typed names lives in the daemon's memory (decision 5, ruling 17); those
   shots' answers stay in the terminal.
9. **A gateway restart loses the answers of the shots sent before it.** Its
   map of shot names to pairings lives in memory (ruling 22); `GET /shot`
   then answers 404 for those shots, and their answers stay in the terminal.
10. **Any session on the Mac can change a card's camera answer** (ruling 20;
    section 5).
11. **The answer on the photo is marks alone** in this build (ruling 19).
12. **Send can be refused where an Enter at the Mac would land.** The read
    before the Send key's Enter types only on evidence (ruling 18; decision
    6), so it refuses when a fact is missing, not only when one forbids the
    Enter: `claudeState` that names no pid or that iTerm2 will not read, a
    row with no tty, a `ps` that lists nothing or does not list the pid on
    that tty, a pid whose program it does not take for Claude Code, a start
    time it cannot read, Claude Code's settings it cannot read, vim on with a
    statusline payload that names no mode, and a tty that changed during the
    read. An Enter typed at the Mac lands in each. A row where such a fact
    stays missing already refuses the shot's upload, which runs the same
    read, in words the phone hears (`sidebar.py:6407`), so what reaches
    **Send** is a fact that changed or failed to read since the stroke: a
    `ps` that read nothing once, settings mid-write, vim mode turned on, a
    statusline that stopped naming the mode. The phone hears none of these,
    since the route answered 200: the strip stays "In the prompt", **Send**
    comes back after its hold and meets the same refusal while the fact stays
    missing, and only the Mac's log says why. The owner then sends from the
    terminal or at the Mac.
13. **Opus can stop at a permission prompt before it marks.** Under Code
    Mode, Opus 5.5 at times writes a script whose first step reads the shot's
    pixel size with `sips`, which asks for permission in the default mode,
    in 5 of 17 shots with the context line (check 2). The strip then says
    "Claude is waiting on you", and the owner answers in the terminal. Fable
    5.2 called `mark_photo` in every shot.

## Open questions

Rulings 23 to 25 settled the questions of the drafts at `9fbf2b4c` and
`e77e61cd`. None open.
