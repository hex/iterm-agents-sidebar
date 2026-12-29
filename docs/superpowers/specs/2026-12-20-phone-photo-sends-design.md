# A phone photo that sends itself

Date: 2026-12-20. Builds on [the phone photo design](2026-12-09-phone-photo-design.md)
and changes its decision 2 ("never Enter") for **Send photo** only.

## Goal

Send photo in the phone app types the photo into the Claude Code session's prompt and then
submits it, with words written on the phone, so nobody has to press Enter at the Mac or in
the phone's terminal. The camera's **Put in prompt** keeps today's behaviour: it types and
never submits.

## Rulings (2026-12-20)

1. **Words in the sheet.** The photo sheet gets a text field. The Mac types the photo, then the
   words, then submits. An empty field sends the photo alone.
2. **Send at turn end.** When Claude is mid-turn, the photo is typed at once and the submit waits
   for the turn to end. If someone typed at the Mac in the meantime, the mod's send check holds
   the prompt, as it holds a phone Reply today. Ruling 3 changed the first sentence: the photo
   itself waits too.

## Rulings (2026-12-21)

3. **Held photos stay out of the prompt.** Review found that a photo typed mid-turn makes Claude
   Code hold an answer to Claude's question as unsent text, so the turn never ends. While a turn
   runs, the Mac holds the photo untyped. At the turn's end the Mac types it with its words and
   sends it.
4. **A quiet turn holds.** A working claim older than `WORKING_GOES_STALE_AFTER` (300 s) with no
   tool running reads `"unknown"` on the card. For a photo send it counts as a running turn, so
   the send waits for it.

## Why the Enter is typed

A mod's `$.prompt.submit` cannot carry the photo: the engine's documentation says `@file`
mentions and pasted images are not expanded for a plugin's prompt, `asUser` or not. The
photo and the words therefore go through the prompt box as keys, and the submit is the checked
`ctrl+x enter` the phone's Reply already uses (`checked_prompt`, `send.json`, the mod's
verdict). A submit while the turn runs is not an option either: check 2 of the photo design
found that a queued prompt's `@` mention is not expanded, so the image would be lost.

## Data shapes

App to gateway:

    POST /photo?session=<id>&send=1[&words=<percent-encoded UTF-8>]

`send=1` asks for the submit. `words` is optional and needs `send=1`. Neither may come with
`kind=shot`. Without `send`, the request means what it means today, so an app built before this
change keeps its behaviour and its toast (kept by ruling, 2026-12-21).

Words are refused with 400 before the photo is kept when they are over 2,000 UTF-8 bytes, hold
any control character (C0, DEL or C1; a newline would submit early), or start with `/` (the box
would read them as a command). The app caps the field at 500 characters and refuses the same
characters before it uploads.

Gateway to daemon:

    POST /type-photo {"session_id", "photo", "send": true[, "words": str]}

`send` and `kind` exclude each other. The daemon checks the words again by the same rules.

Daemon to gateway, for a request with `send`:

    200 {"typed": true, "sent": "now" | "turn end" | "no"[, "reason": str]}

`reason` comes exactly when `sent` is `"no"`. A photo held untyped (ruling 3) answers
`200 {"typed": false, "sent": "turn end"}`. A request without `send` still gets exactly
`{"typed": true}`; the gateway refuses any other shape for it, as today. Refusals keep today's
statuses and shapes.

Gateway to phone: 200 `{"ok": true, "sent": ..., ["reason": ...]}`.

Daemon state, per session id:

    PendingPhotoSend:  words (str, "" for the photo alone), pairing (the pairing id that sent it),
                       conversation, leases (one open lease per pairing that added a photo),
                       photos (each held photo's name and folder, in arrival order),
                       in_prompt (a photo of this send is already in the prompt: a turn started
                       between its stroke and the Enter), other_photo_ns (when a photo or shot
                       went in without a send during the hold; a box report filed after it decides)
    PhotoSendNotSent:  reason (str), at (time); kept 10 minutes

Snapshot row field `photo_send`, present only while one of those exists:
`{"state": "waiting"}` or `{"state": "not sent", "reason": str}`.

## The send

One photo send runs at a time per session (a lock of its own, held from the stroke through the
verdict), so a second photo never lands between another's stroke and its submit.

1. **Turn running?** If the row reads working or blocked, a send is already held for the session,
   or the live `user.claudeState` read under `answer_locks` says working (a quiet claim included,
   ruling 4), run the checks the stroke would make first (the photo is in the folder, the session
   and its row exist, `photo_refusal_in`, a typable path), then hold the photo untyped in a
   `PendingPhotoSend` and answer `"turn end"`. A photo that comes while the Mac holds one joins it:
   the Mac adds its words after the held words with one space, and it answers `"turn end"`.
2. **Type the photo** as today (`type_photo`: refusals, `answer_locks`, the stroke). Before
   taking `answer_locks`, wait up to 5 s for a box reading of `"empty"`, `"draft"` or `"photos"`;
   step 1's live `user.claudeState` read comes after this wait.
   Under `answer_locks`, after the pane checks, read the box once more right before the stroke;
   that reading decides. `"empty"` goes on to step 3. `"photos"` or `"draft"` gets the photo typed
   with no Enter, and the answer is `"no"` with "the prompt already held photos that were not
   sent" or "the prompt holds text typed at the Mac"; any other reading the same with "the Mac
   could not check the prompt".
3. **Wait for the box report.** Outside `answer_locks`, poll `prompt_box` until it reads
   `"photos"`, for at most `PHOTO_BOX_SECONDS` = 5. The mod reports the box a moment after it
   changes; a pasted photo over 256 KiB reads `"photos"` once Claude Code shows it as
   `[Image #N]`.
4. **Read the pane again**, under `answer_locks`, right before the submit: `pane_refusal` and the
   live `user.claudeState`. A turn that started since the rebuild makes it a held send
   (`"turn end"`).
5. **Submit**: `type_prompt` with `[words, "\r"]`, or `["\r"]` for the photo alone, through
   `checked_prompt`. Its outcome is the answer: none is `"now"`; any refusal is `"no"` with its
   words.

**Held sends.** Each rebuild looks at the held sends. When the row reads idle, a task of its own
waits up to `PHOTO_BOX_SECONDS` for a fresh box report. An empty box, or one that holds only the
hold's own photo (`in_prompt`), gets the held photos typed in order, then steps 3 to 5. Text typed
at the Mac, photos put in without a send (a photo or shot typed during the hold, until a box
report filed after its stroke reads empty, or `"photos"` before the hold typed any), an emptied box after the hold's photo went in, or no fresh report: the Mac types the held
photos with no Enter and the hold drops with its reason. A turn running again while the held
photos go in keeps the hold: those already typed set `in_prompt`, and the rest stay held. A hold
that has found the box not fit to send drops with that reason instead once one of its photos went
in that pass, and the photos not yet typed stay out of the prompt; a pass that typed nothing keeps
the hold, and the next idle reads the box again, except an emptied box after the hold's photo went
in, which drops the hold at once. Only an empty reading needs a box
report filed after an extra photo's stroke; text or photos read from an older report decide at
once, since a stroke only adds to the box and the mod files a report only when its kind changes. Sent: the hold goes. A turn running again at step 4: it stays
held. Anything else drops it and records `PhotoSendNotSent`. It is also dropped, with a reason,
when the session exits or its card goes, and when the pairing that sent it no longer holds phone
access (Forget, a suspension, Reset, Mobile access off): a device that lost access does not get a
deferred action run for it. A Forget of any device shuts every request lease, so it drops every
held send.

Before the turn ends, no box reading drops a hold: the held photo is not in the prompt yet
(ruling 3). Only the session, exit, access and conversation cases above do. A hold has no timeout
of its own: at the turn's end, the 5 s wait gives the reason when the report never comes. Without a
fresh `checks-sends`, `photo_box` reads a box that would read `"draft"` or `"empty"` as
`"unchecked"`, so the send answers "the Mac could not check the prompt" there, never "text typed
at the Mac". A session whose mod is not running (`ready` stale) answers the same.

## What the person sees

- Phone toast: `"now"` reads "Photo sent"; `"turn end"` reads "Photo held; it sends when Claude's
  turn ends"; `"no"` reads "Photo typed, not sent: <reason>". A 504 keeps today's "may have
  happened" wording.
- The photo sheet: the line under the title reads "The Mac puts the photo into the prompt and sends
  it, with your message." The field's placeholder is "Message (optional)".
- The Mac card and the phone card show one line while `photo_send` is present: "Phone photo sends
  when the turn ends", or "Phone photo not sent: <reason>". Text or photos left in the prompt when
  the turn ends stop a held send, and the held photos then go in after them, unsent; those the Mac
  has not typed when a new turn starts stay out of the prompt.

## Failure list

Each case and what happens:

1. Idle, with words: typed, submitted, `"now"`.
2. Idle, no words: a checked lone Enter into a box that reads `"photos"`, `"now"`.
3. The box held unsent text typed at the Mac before the photo: it reads `"draft"`, nothing is
   submitted, `"no"`; the photo stays typed after that text, as today.
4. Mid-turn: held untyped, `"turn end"`; typed and submitted at the first rebuild that reads idle
   with an empty box.
5. Someone types at the Mac before the turn ends: the box reads `"draft"` at the turn's end, the
   Mac types the held photos after the text with no Enter, and the hold drops with "the prompt
   holds text typed at the Mac".
6. A photo or shot put in without a send during the hold goes in at once. At the turn's end the
   held photos follow it with no Enter, and the hold drops with "the prompt already held photos
   that were not sent". If it left the prompt first (sent from the composer or cleared) and the
   mod filed the empty box after its stroke, the held send goes as from an empty box.
7. Claude asks a question or a permission mid-turn: the row reads blocked, the hold stays, and the
   prompt holds nothing of the hold's, so the answer goes in.
8. A prompt queued at the Mac starts the next turn as this one ends: step 4 reads working, the hold
   stays until that turn ends.
9. The session exits or closes: the hold drops.
10. A second photo while one is held: joins it (step 2).
11. The mod cannot check (vim mode, a key binding takes `ctrl+x enter`, no fresh `checks-sends`, no
    mod running): the box does not read `"photos"`, `"no"`, "the Mac could not check the prompt".
12. A running mod gives no box report within 5 s: `"no"`, "the Mac did not find the photo in the
    prompt within 5 s".
13. No verdict within `SEND_SECONDS`: `"no"` with checked_prompt's "unconfirmed" words; the prompt
    may have gone in, as for Reply.
14. The panel restarts while it holds a send: it forgets the hold and never types the held
    photos, which stay in the folder until the sweep, and the card line goes. Holds live in memory
    only.
15. The gateway's 30 s wait (`PHOTO_TYPE_SECONDS`) runs out: 504 as today.
16. An app built before this change sends no `send`: today's behaviour. An app built after it,
    paired with a Mac that predates it, gets 400 from the gateway's query check: update the Mac
    first.
17. Words over the cap, with a control character, or starting with `/`: 400 before the photo is
    kept.
18. The pairing loses access while a send is held: the hold drops at the next rebuild.
19. A quiet turn (a working claim older than 300 s, no tool running): held as mid-turn (ruling 4).
20. A turn starts between a photo's stroke and its Enter, for an idle send or a held one: `"turn
    end"` with the photos typed so far in the prompt and the rest still held. At the next idle the
    Mac types the rest and sends if the box holds only the send's photos; an emptied box drops the
    hold with "the prompt no longer holds the photo". A held send that has found the box not fit to
    send drops with that reason when the turn starts after one of its photos went in, and the rest
    stay out of the prompt; with none typed it stays held, unless the box emptied after its photo
    went in. Until then the photos in the prompt hold an
    answer as unsent text. The window runs from the first stroke to the Enter: the wait for the box
    report (up to 5 s) and a read of the pane.
21. An idle send into a prompt that already holds a photo or shot put in without a send: the photo
    goes in after it with no Enter, and the answer is `"no"` with "the prompt already held photos
    that were not sent". The Mac learns of a photo or shot only from the mod's report: one put in
    a moment before (from another phone) whose report has not landed by the read right before the
    stroke reads as an empty box, and it goes out with the send.

A turn that starts in the moment between step 4's read and the Enter makes the submit a queued
prompt, and the image is lost (check 2). The window is the time one key takes to reach the pane.

## Tests

- Daemon: an idle send types the words and `ctrl+x enter` and answers `"now"`; a mid-turn photo
  answers `"turn end"`, types nothing while the turn runs, and goes in with its submit once a
  rebuild reads idle; an answer goes in during the hold; a box with text typed at the Mac
  answers `"no"` and types no Enter; a photo or shot put in without a send during a hold is never
  submitted; a quiet working claim holds; a held send drops when the session went or the pairing
  lost access; a second held photo joins the first.
- Gateway: the query rules (send, words, kind) and the answer shapes, an old request's exact
  `{"typed": true}` and a held photo's `{"typed": false, "sent": "turn end"}` included.
- Mod: none; the send check is unchanged.
- App: the request carries `send=1` and the words; the three toasts.
- Live: not run; the merge rests on the tests above (ruled 2026-12-21).

## Docs

`docs/usage.md` (the photo section), `README.md` where it describes the photo, and a note under
decision 2 of the photo design that points here.
