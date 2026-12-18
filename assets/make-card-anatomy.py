# ABOUTME: Draws assets/card-anatomy.svg for the README: one card carrying everything a
# ABOUTME: card can, each part joined by a leader to what it means. Names are invented.
import pathlib, sys
from panel_draw import *  # noqa: F401,F403

W, H = 880, 504
CX, CW, CT = 24, 404, 22
PAD = 16
TX = CX + PAD
LX = CX + CW + 40   # where the leaders' words start
EFFORT_HIGH = "#929efa"


def meta(x, baseline, items, ink=DIM):
    """A child row's facts line, in the panel's 10px mono face, middots between.
    An item is (mark, words, colour), the mark None for words alone."""
    for i, (name, words, colour) in enumerate(items):
        if i:
            text(x + 4, baseline, "·", fill=DIM, size=10, family=MONO, extra=' opacity="0.6"')
            x += 4 + 6 + 4
        if name:
            mark(name, x, baseline - 8.5, 9, colour or ink)
            x += 12
        text(x, baseline, words, fill=colour or ink, size=10, family=MONO)
        x += width_of(words, 10, MONO)
    return x


def trunk(x, top, mids):
    """The line the children hang from: down from x through the last child's
    middle, with an elbow into each. Rows sit flush, so the panel's per-row
    elbows join into one line, and this draws that line."""
    A(f'  <path d="M{x} {top} v{mids[-1] - top}" fill="none" stroke="{RULE}" stroke-width="1"/>')
    for mid in mids:
        A(f'  <path d="M{x} {mid} h8" fill="none" stroke="{RULE}" stroke-width="1"/>')


def stacked_dots(x, mid, hue):
    """A child's busy dots as page.html stacks them, 2px each and 1.5px apart, caught mid-cascade."""
    for i in range(3):
        A(f'  <circle cx="{x+4}" cy="{mid+(i-1)*3.5}" r="1" fill="{hue}" opacity="{(0.35, 1, 0.35)[i]}"/>')


NOTES = Notes(LX)
note = NOTES.add


A(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" role="img" '
  f'aria-label="A card, Card anatomy Task first and Provider badge Icon in the corner, with its session\'s name, agent mark, Working pill, '
  f'task title, report age, branch, model, a busy teammate, context and CPU. '
  f'A progress bar shows the reported percent and current activity, with a port it listens on at that line\'s end. Then a teammate, running and finished subagents, '
  f'a Codex job, the task list, scheduled prompts and background shells. Lines join each part to its explanation.">')
A('  <title>What a card carries</title>')
A(f'  <rect width="{W}" height="{H}" rx="16" fill="{BG}"/>')

# The card and its own lines.
card(CX, CW, CT, H - 2 * CT)
x = name_line(TX, CT + 25, "token-parser")
mark("claude", CX + CW - PAD - 14, CT + 15, 14, DIM)
note(x + 14, CT + 21, "The session, then its folder if named otherwise; the mark is a setting")
pill(CX + CW - PAD - 22, CT + 13, "Working", LIT, mix(LIT, CARD, .14))

text(TX, CT + 52, "Refactor the token parser", fill=FG, size=17, weight=600, extra=' letter-spacing="-0.4"')
note(TX + width_of("Refactor the token parser", 17, weight=600) + 14, CT + 47, "The task it reports, in its own words; its state sits in the pill")

text(TX, CT + 70, "Updated 10 s ago", fill=DIM, size=10)
note(TX + width_of("Updated 10 s ago", 10) + 14, CT + 66, "How long since it last reported")

fy = CT + 90
x = chips(TX, fy, [("branch", "main", None), ("model", "Fable 5.1", None)])
text(x + 5, fy, "[", fill=DIM, size=12.5, family=MONO)
text(x + 12, fy, "h", fill=EFFORT_HIGH, size=12.5, weight=600, family=MONO)
text(x + 20, fy, "]", fill=DIM, size=12.5, family=MONO)
# The working teammates' dots and count follow the model, as page.html builds the line, then context and CPU:
# the dots stacked in the 8px mark slot, as a child's are, the count 3px past it.
x = middot(x + 27, fy)
for i in range(3):
    A(f'  <circle cx="{x+4}" cy="{fy-4+(i-1)*3.5}" r="1" fill="{DIM}" opacity="0.75"/>')
text(x + 11, fy, "1", fill=DIM, size=12.5)
x = middot(x + 11 + width_of("1", 12.5), fy)
mark("gauge", x, fy - 11, 13, ALERT)
text(x + 17, fy, "82%", fill=ALERT, size=12.5)
x = middot(x + 17 + width_of("82%", 12.5), fy)
mark("cpu", x, fy - 11, 13, ALERT)
text(x + 17, fy, "CPU", fill=ALERT, size=12.5)
note(x + 17 + width_of("CPU", 12.5) + 14, fy - 4, "Branch, model and effort, busy teammates, then context and CPU")

bar(TX, CT + 100, CW - 2 * PAD, 140)
text(TX, CT + 118, "38% \u00b7 Reading code", fill=DIM, size=10)
# A port its session listens on ends the line, as a pill in its language's tint: one note for the line and its pill.
A(f'  <rect x="{CX + CW - PAD - 38}" y="{CT + 106}" width="38" height="16" rx="4" fill="{mix(KIND_JS, CARD, .14)}"/>')
text(CX + CW - PAD - 19, CT + 118, ":5173", fill=KIND_JS, size=10, weight=600, extra=' text-anchor="middle"')
note(CX + CW - PAD + 6, CT + 114, "Its estimate and what it is doing; a port it listens on ends the line")
fy = CT + 118

# A teammate, with the elbow the panel draws.
ry = fy + 12
kids_top, mids = ry, [ry + 13]
stacked_dots(CX + 48, ry + 13, LIT)
text(CX + 66, ry + 17, "reviewer", fill=DIM, size=13, weight=500)
note(CX + 66 + width_of("reviewer", 13) + 16, ry + 13, "A teammate, running in a pane of its own")

# Subagents: one running, one it started, one finished.
ry += 30
mids.append(ry + 13)
stacked_dots(CX + 48, ry + 13, LIT)
text(CX + 66, ry + 17, "explorer", fill=DIM, size=13, weight=500)
text(CX + 66, ry + 31, "Reading code", fill=DIM, size=11)
meta(CX + 66, ry + 45, [("claude", "Opus 5", None), (None, "3m", None)])
note(CX + 66 + width_of("explorer", 13) + 16, ry + 13, "A running subagent: what it is doing, its model and how long")

ry += 50
trunk(CX + 54, ry - 4, [ry + 13])
stacked_dots(CX + 66, ry + 13, LIT)
text(CX + 84, ry + 17, "tests", fill=DIM, size=13, weight=500)
meta(CX + 84, ry + 31, [("claude", "Opus 5", None), (None, "40s", None)])
note(CX + 84 + width_of("tests", 13) + 16, ry + 13, "One a subagent started, a step in")

ry += 36
mids.append(ry + 13)
mark("check", CX + 48, ry + 8, 10, LIT)
A('  <g opacity="0.5">')
text(CX + 66, ry + 17, "indexer", fill=DIM, size=13, weight=500)
meta(CX + 66, ry + 31, [("claude", "Opus 5", None), (None, "12m", None)])
A('  </g>')
note(CX + 66 + width_of("indexer", 13) + 16, ry + 13, "A finished one, kept until your next prompt")

# A Codex job started through the codex plugin.
ry += 36
mids.append(ry + 13)
trunk(CX + 36, kids_top, mids)
stacked_dots(CX + 48, ry + 13, LIT)
text(CX + 66, ry + 17, "Codex review", fill=DIM, size=13, weight=500)
meta(CX + 66, ry + 31, [("openai", "reviewing", None), (None, "5m", None)])
note(CX + 66 + width_of("Codex review", 13) + 16, ry + 13, "A Codex job the session started, with its phase")

# The session's open tasks, folded into one line.
ty = ry + 44
A(f'  <line x1="{CX+10}" y1="{ty}" x2="{CX+CW-10}" y2="{ty}" stroke="{CARD_BORDER}" '
  f'stroke-dasharray="1 2"/>')
mark("tasks", CX + 12, ty + 8, 10, DIM)
text(CX + 28, ty + 17, "3", fill=FG, size=11, weight=500)
text(CX + 28 + 7.1 + 3, ty + 17, "open \u00b7 1 started \u00b7 5 done", fill=DIM, size=11)
text(CX + CW - 18, ty + 18, "›", fill=DIM, size=13)
note(CX + 28 + 7.1 + 130.7 + 16, ty + 13, "Its task list: open, started and done; a click lists the open ones")

cy = ty + 26
A(f'  <line x1="{CX+10}" y1="{cy}" x2="{CX+CW-10}" y2="{cy}" stroke="{CARD_BORDER}" '
  f'stroke-dasharray="1 2"/>')
mark("clock", CX + 12, cy + 8, 10, DIM)
text(CX + 28, cy + 17, "2", fill=FG, size=11, weight=500)
text(CX + 38, cy + 17, "scheduled", fill=DIM, size=11)
text(CX + CW - 18, cy + 18, "›", fill=DIM, size=13)
note(CX + 28 + width_of("2 scheduled", 11) + 16, cy + 13, "Scheduled prompts open to their text and next run")

# Background shells, folded into one line and opened.
sy = cy + 26
A(f'  <line x1="{CX+10}" y1="{sy}" x2="{CX+CW-10}" y2="{sy}" stroke="{CARD_BORDER}" '
  f'stroke-dasharray="1 2"/>')
mark("shells", CX + 12, sy + 8, 10, DIM)
text(CX + 28, sy + 17, "2 commands running", fill=DIM, size=11)
text(CX + CW - 18, sy + 18, "›", fill=DIM, size=13, extra=f' transform="rotate(90 {CX + CW - 15} {sy + 13})"')
note(CX + 28 + width_of("2 commands running", 11) + 16, sy + 13, "Background shells, folded; a click opens them")
trunk(CX + 17, sy + 22, [sy + 26 + i * 22 + 11 for i in range(2)])
for i, cmd in enumerate(("npm run dev", "pytest -x tests/")):
    y = sy + 26 + i * 22
    mark("shells", CX + 29, y + 5, 11, DIM)
    text(CX + 45, y + 14, cmd, fill=FG, size=10, family=MONO, extra=' opacity="0.72"')
note(CX + 45 + width_of("pytest -x tests/", 10, MONO) + 16, sy + 26 + 22 + 11, "A command; a click shows the whole of it, with Copy")

NOTES.draw()
A('</svg>')
pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
             pathlib.Path(__file__).resolve().parent / "card-anatomy.svg").write_text("\n".join(out) + "\n")
