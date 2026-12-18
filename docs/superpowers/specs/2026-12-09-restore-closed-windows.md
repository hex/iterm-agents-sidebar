# Restore the windows iTerm2 closed: design

Decided 2026-12-09 by the owner. Supersedes the "Window snapshots" half of
`2026-10-30-resume-and-snapshots-plan.md`, which waited for a layout actually
lost.

## What it does

When iTerm2 quits or crashes with sessions open, the daemon dies with it. At
the next start the panel shows one offer line, for example
**6 sessions in 2 windows were open when iTerm2 closed**, with **Restore** and
**Dismiss**. Nothing opens before the click. Restore rebuilds each window:
its tabs in order, each tab's split arrangement and pane sizes, each pane in
its last directory. A pane that ran Claude Code, Codex or a cs session resumes
its conversation there with the same command the Exited card's Resume types
(`resume_command`); every other pane is a shell in its directory. Dismiss
drops the offer. The restored agents get their cards through the hooks, as any
new session does.

Rulings behind it:

1. The sidebar saves and rebuilds the layout itself. iTerm2's own window
   restoration stays as the owner set it (off) and is not read or changed.
2. An offer with one click, never an automatic restore: a quit the owner
   meant is undone by nobody.
3. Every pane comes back, not only agent panes.

## Data

The daemon keeps one file, `layout.json` in `STATUS_DIR`, written with
`write_private` whenever the layout read on a rebuild differs from the last
one written. A read that drops a written window, none of whose panes is open,
is written only once reads have dropped the same windows for 15 s
(`layout.SHRINK_HOLD`, measured on `time.monotonic()`, so setting the wall
clock neither ends nor stretches it; the saved time stays wall time), so the
windows a quit closes in its last seconds stay saved; dropping another window
starts the wait again. Until its first write, a
daemon measures a drop against the file it read at start, less the windows it
offered then, which are closed. A read that drops none
(a window added, a pane closed or resized in a window that stays) is written
at once:

```json
{"version": 1, "saved": 1796700000.0, "windows": [
  {"frame": [x, y, width, height], "tabs": [ <node>, ... ]}
]}
```

A node is a pane or a split:

```json
{"pane": {"session": "<iTerm2 session id>", "path": "/abs/dir" | null,
          "provider": "claude" | "openai" | null,
          "conversation": "<uuid>" | null,
          "columns": 120, "rows": 40}}
{"split": {"vertical": true, "children": [ <node>, <node>, ... ]}}
```

A split's children are in iTerm2's order (left to right when vertical, top to
bottom otherwise). `provider` and `conversation` come from the rebuild's own
rows, never from the page. Tabs of iTerm2's tmux integration and the hotkey
window are not saved: tmux keeps its own windows, and iTerm2 recreates the
hotkey window. A pane on another machine (ssh, et) is saved as a shell in its
local directory with no provider. While a pane is maximized, `tab.root` holds
only it and iTerm2 lists the others as `minimized_sessions`: the tab is saved
as the node `layout.json` already holds for exactly those panes, each visible
pane's directory, provider and conversation taken from the fresh read and its
cells from the node (maximized, it reads the whole tab), read from the
file at start until the daemon first writes, else as the visible tree with one
log line naming the panes left out.

At start, before its first write, the daemon reads `layout.json`. A saved
window whose panes' session ids are all absent from iTerm2 now is a closed
window. When there is at least one, the daemon writes them to
`closed-layout.json` (same shape) and the panel offers them; that file is the
offer, so a second daemon restart before the click keeps it. When that write
fails, the windows stay pending (`Keeper.load`'s `unfiled`): every write of
`layout.json` keeps them, so no restart loses them, and each rebuild tries
`layout.file_offer` again before it reads the layout, logging each distinct
failure once. Once filed, `Keeper.filed` drops them from the writes and from
the baseline a later read meets, as the windows offered at start. Restore and
Dismiss both delete it and take its windows out of `layout.json`
(`Keeper.forget`, under the lock `keep` writes under), so a restart before
the next write offers them no more. Each names the offer it acts on by
`layout.identity`, a SHA-256 of its windows as the file holds them, which the
frame's `closed_windows` carries as `offer` and the page posts back as
`{"offer": ...}`: an offer that gained a window, even from the same
`layout.json` and so with the same saved time, is another offer. The daemon
answers 409 and puts the file back when the offer filed now is another, and
the next frame offers that one. When `Keeper.forget` cannot write
`layout.json`, the daemon files the offer again (`layout.put_back`, by a
link, never over an offer filed since) and answers 409 with the error before
any window opens or the daemon acknowledges a Dismiss; when that link fails
too, the windows wait as unfiled ones do (`Keeper.hold`). A saved window with any pane still open is not closed:
a daemon restart while iTerm2 runs (an update's re-exec) offers nothing.

`layout.json` and `closed-layout.json` are parsed at the boundary: an
unknown version, a wrong type or a conversation id that does not match
`CONVERSATION_ID` makes the whole file unusable. The daemon then logs why
once, offers nothing and renames the file aside with a `.bad` suffix rather
than reading part of it.

## Restore

For each closed window, in saved order: create the window in the first pane's
directory, split each tab as saved, set each pane's columns and rows through
`preferred_size` and the tab's `async_update_layout`, then set the window's
frame when it lies on a current display (otherwise iTerm2 places it). Each
pane gets its directory through a write-only profile, as `open_tab_and_type`
does, so no path crosses a shell. Then, per agent pane, wait for its shell
within `SHELL_WAIT` and type the resume command through `type_keys`, the one
place the daemon types.

A pane types nothing, and stays a shell in its directory, when:

- its directory is gone (it opens in the home directory instead);
- `resume_command` returns None, or `conversation_saved` finds no transcript;
- its conversation is live in a pane now, or an earlier pane of this restore
  already resumed it.

Restore answers the page with what it did: windows and panes opened, agents
resumed, and each pane it left as a shell with the reason. The log gets the
same lines. A second Restore, or a Restore after Dismiss, is refused: the
offer file is gone.

## The panel

One offer line in the existing offer area (`sl-offer`, `ts-offer` pattern),
shown while `closed-layout.json` exists: the count of panes and windows, and
the two buttons. Restore is only offered to an asker the panel admits, as
Resume is. No setting: nothing opens without the click.

## Failure modes the tests cover

1. A daemon restart with iTerm2 still open offers nothing.
2. Only fully closed windows are offered; a window with one live pane is not.
3. Restore twice, or after Dismiss: refused, nothing opens.
4. A gone directory, a conversation with no transcript, one live elsewhere,
   one already resumed earlier in the same restore: shell only, reason given.
5. A malformed, unknown-version or wrong-shaped file: no offer, logged once,
   renamed to `.bad`.
6. A conversation id that is not a UUID never reaches a typed command.
7. tmux integration tabs are never saved.
8. A failed write of `layout.json` is logged with the OS error, never
   silent.
9. The split tree read back after a restore has the saved shape (live check).
10. A quit whose rebuilds see the windows close one after another keeps all of
    them in `layout.json`.

## Not in scope

- Restoring windows iTerm2 closed while it kept running (a closed tab or
  window is a choice: the file follows a tab within a rebuild and a window
  after 15 s).
- Scrollback, pane titles, profiles other than the default, badges.
- Moving windows to the Spaces they were on.
