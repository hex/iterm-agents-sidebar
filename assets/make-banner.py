# ABOUTME: Draws assets/banner.svg, the README banner: an iTerm2 window with Claude Code
# ABOUTME: on the left and the Agents panel docked on the right, looping two story beats.
"""The marks are read out of page.html, so the drawing cannot drift from the
panel's icons; the colours are copied from its dark-theme tokens, through
panel_draw. Session names are invented.
"""
import os, pathlib, re, sys
from panel_draw import *  # noqa: F401,F403

#: The README banner is wide and short. BANNER_H=864 draws the same window
#: taller, 16:9, for a place that crops anything wider (a social post's
#: preview); the panel flows from the top, so the extra height is floor.
W, H = 1536, int(os.environ.get("BANNER_H", 856))
CYCLE = "11s"

# The window nearly fills the frame: what is left is room for its shadow,
# because the transparent margin reads as a white border on GitHub.
WX, WY, WW, WH = 16, 12, 1504, H - 36
BAR = 44
PANEL_W = 430
PX = WX + WW - PANEL_W
CARD_X, CARD_W = PX + 14, PANEL_W - 28


def cycle(attr, values, key_times, **kw):
    """One SMIL animation over the whole loop, so every beat stays in step."""
    bits = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in kw.items())
    return (f'<animate attributeName="{attr}" dur="{CYCLE}" repeatCount="indefinite" '
            f'values="{values}" keyTimes="{key_times}" {bits}/>')


A(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" '
  f'role="img" aria-label="An iTerm2 window with the Agents panel docked on the right, Card anatomy Name first and Provider badge '
  f'Tag by the name: the search field and its state chips, then one card per session, each with a Working, '
  f'Waiting or Idle pill, a server a session runs as a port pill in its language\'s tint at the end of its card\'s report line, '
  f'the one waiting on a question turning amber, a terminal running a command under Sessions, '
  f'and under the cards the History fold, then Accounts, the taskmaster\'s hood and the release">')
A('  <title>Agents sidebar</title>')
A(f'''  <defs>
    <filter id="drop" x="-6%" y="-14%" width="112%" height="140%">
      <feDropShadow dx="0" dy="6" stdDeviation="10" flood-color="#1c1c1e" flood-opacity="0.22"/>
    </filter>
    <pattern id="tickmask" width="9" height="5" patternUnits="userSpaceOnUse">
      <rect width="5" height="5" fill="#ffffff"/>
    </pattern>
    <mask id="tick"><rect width="{W}" height="{H}" fill="url(#tickmask)"/></mask>
    <clipPath id="window"><rect x="{WX}" y="{WY}" width="{WW}" height="{WH}" rx="16"/></clipPath>
  </defs>''')

A(f'  <g filter="url(#drop)"><rect x="{WX}" y="{WY}" width="{WW}" height="{WH}" rx="16" '
  f'fill="{TERM_BG}"/></g>')
A('  <g clip-path="url(#window)">')
A(f'  <rect x="{PX}" y="{WY}" width="{PANEL_W}" height="{WH}" fill="{BG}"/>')
# iTerm2's Minimal theme: the tabs share the title bar's row and the terminal's
# own colour, the one in front a shade lighter, each tab named by its session
# with its Cmd-number at the right.
TAB_BG, TAB_EDGE = "#0a0a0b", "#26262a"
A(f'  <rect x="{WX}" y="{WY}" width="{WW}" height="{BAR}" fill="{TAB_BG}"/>')
A(f'  <line x1="{WX}" y1="{WY+BAR}" x2="{WX+WW}" y2="{WY+BAR}" stroke="{TAB_EDGE}"/>')
A(f'  <line x1="{PX}" y1="{WY+BAR}" x2="{PX}" y2="{WY+WH}" stroke="{TAB_EDGE}"/>')
for i, colour in enumerate(("#ff5f57", "#febc2e", "#28c840")):
    A(f'  <circle cx="{WX + 26 + i*20}" cy="{WY + BAR//2}" r="6" fill="{colour}"/>')

TABS = ["\u2733 atlas", "\u2733 beacon", "\u2733 ember", "~/src/website"]
TAB_X0, TAB_X1 = WX + 92, WX + WW - 40
TAB_W = (TAB_X1 - TAB_X0) / len(TABS)
IN_FRONT = {0: cycle("opacity", "1;1;0;0;1;1", "0;0.53;0.55;0.86;0.88;1"),
            1: cycle("opacity", "0;0;1;1;0;0", "0;0.53;0.55;0.86;0.88;1")}
BEHIND = {0: IN_FRONT[1], 1: IN_FRONT[0]}


def tab_label(x, title, colour, weight):
    A(f'<text x="{x + TAB_W/2:.1f}" y="{WY+27}" fill="{colour}" font-size="13" '
      f'font-weight="{weight}" text-anchor="middle" font-family="{SANS}">{title}</text>')


for i, title in enumerate(TABS):
    x = TAB_X0 + i * TAB_W
    if i:
        A(f'  <line x1="{x:.1f}" y1="{WY+12}" x2="{x:.1f}" y2="{WY+BAR-12}" stroke="{TAB_EDGE}"/>')
    if i in IN_FRONT:
        # In front: the terminal's own colour from the top edge down through the
        # rule, so the tab and the terminal read as one surface.
        A(f'  <g opacity="{1 if i == 0 else 0}">{IN_FRONT[i]}'
          f'<rect x="{x:.1f}" y="{WY}" width="{TAB_W:.1f}" height="{BAR+1}" fill="{TERM_BG}"/>')
        tab_label(x, title, "#e5e5ea", 500)
        A('</g>')
        A(f'  <g opacity="{0 if i == 0 else 1}">{BEHIND[i]}')
        tab_label(x, title, "#8e8e93", 400)
        A('</g>')
    else:
        tab_label(x, title, "#8e8e93", 400)
    text(round(x + TAB_W - 30), WY + 27, f"\u2318{i+1}", fill="#636366", size=11.5)
text(TAB_X1 + 14, WY + 28, "+", fill="#8e8e93", size=18)

# A tab whose session has something new wears iTerm2's activity dot until it
# is in front.
A(f'  <g opacity="0">{cycle("opacity", "0;0;1;1;0;0", "0;0.22;0.26;0.53;0.55;1")}'
  f'<circle cx="{TAB_X0 + TAB_W + 22:.1f}" cy="{WY + BAR//2}" r="3.5" fill="{BLOCKED_BORDER}"/></g>')

# ---------------------------------------------------------------- terminal
# Claude Code's own shape: a tool call is a dot and its name, its result hangs
# under a corner; the input sits between two rules, the session named in the
# upper one, and the permission mode under it.
TERM_W = WW - PANEL_W
SPIN = "#d97757"
LH = 25


def term(x, y, spans, size=14.5):
    """One terminal line from (text, colour[, weight]) spans laid end to end."""
    parts = []
    for span in spans:
        body, colour = span[0], span[1]
        weight = span[2] if len(span) > 2 else 400
        parts.append(f'<tspan fill="{colour}" font-weight="{weight}">{esc(body)}</tspan>')
    A(f'  <text x="{x}" y="{y}" font-size="{size}" font-family="{MONO}" '
      f'xml:space="preserve">{"".join(parts)}</text>')


def rule(y, label=None):
    x1, x2 = WX + 24, WX + TERM_W - 24
    if label:
        width = len(label) * 8.7 + 16
        A(f'  <line x1="{x1}" y1="{y}" x2="{x2 - width - 12}" y2="{y}" stroke="{TERM_DIM}" opacity="0.5"/>')
        term(x2 - width, y + 5, [(label, TERM_DIM)])
        A(f'  <line x1="{x2 - 8}" y1="{y}" x2="{x2}" y2="{y}" stroke="{TERM_DIM}" opacity="0.5"/>')
    else:
        A(f'  <line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{TERM_DIM}" opacity="0.5"/>')


def input_box(top, name, mode):
    rule(top, name)
    term(tx, top + 25, [("\u276f ", TERM_DIM)])
    rule(top + 40)
    term(tx, top + 64, [("  \u23f5\u23f5 ", TERM_DIM), (mode, TERM_DIM)], size=13)


tx, ty = WX + 36, WY + BAR + 40
DOT = "\u23fa "
HANG = "  \u23bf  "

# First: the session in front is atlas, at work.
A(f'  <g>{cycle("opacity", "1;1;0;0;1;1", "0;0.53;0.55;0.86;0.88;1")}')
term(tx, ty, [("\u276f ", TERM_DIM), ("Make the token parser stream instead of buffering", TERM_FG)])
term(tx, ty + LH*2, [(DOT, TERM_FG), ("Read", TERM_FG, 700), ("(src/parser.ts)", TERM_FG)])
term(tx, ty + LH*3, [(HANG, TERM_DIM), ("Read 214 lines", TERM_DIM)])
term(tx, ty + LH*5, [(DOT, LIT), ("Update", TERM_FG, 700), ("(src/lexer.ts)", TERM_FG)])
term(tx, ty + LH*6, [(HANG, TERM_DIM), ("Updated src/lexer.ts with 18 additions and 6 removals", TERM_DIM)])
term(tx, ty + LH*8, [(DOT, LIT), ("Bash", TERM_FG, 700), ("(npm test)", TERM_FG)])
term(tx, ty + LH*9, [(HANG, TERM_DIM), ("42 passed (1.8s)", TERM_DIM)])
term(tx, ty + LH*11, [("\u273b ", SPIN), ("Writing tests\u2026 ", SPIN), ("(2m \u00b7 \u2193 4.1k tokens)", TERM_DIM)])
input_box(ty + LH*12 + 4, "atlas", "accept edits on (shift+tab to cycle)")
A('  </g>')

# Second: beacon is clicked in the panel, and its question is what shows.
A(f'  <g opacity="0">{cycle("opacity", "0;0;1;1;0;0", "0;0.53;0.55;0.86;0.88;1")}')
A(f'  <rect x="{WX}" y="{WY+BAR}" width="{TERM_W}" height="{WH-BAR}" fill="{TERM_BG}"/>')
term(tx, ty, [("\u276f ", TERM_DIM), ("Put a cache in front of the pricing lookup", TERM_FG)])
term(tx, ty + LH*2, [(DOT, TERM_FG), ("It needs a store, and two fit this codebase.", TERM_FG)])
rule(ty + LH*3 + 2)
A(f'  <rect x="{tx}" y="{ty + LH*4 - 16}" width="86" height="22" rx="3" fill="{SPIN}" opacity="0.9"/>')
term(tx + 8, ty + LH*4, [("\u2610 Store", "#1c1c1e", 700)])
term(tx, ty + LH*5 + 8, [("Which store should the cache use?", TERM_FG, 700)])
term(tx, ty + LH*6 + 16, [("\u276f ", SPIN), ("1. Postgres", SPIN)])
term(tx, ty + LH*7 + 16, [("     Alongside the primary database", TERM_DIM)])
term(tx, ty + LH*8 + 16, [("  2. SQLite", TERM_FG)])
term(tx, ty + LH*9 + 16, [("     A file next to the service", TERM_DIM)])
term(tx, ty + LH*10 + 16, [("  3. Type something.", TERM_FG)])
term(tx, ty + LH*12 + 8, [("Enter to select \u00b7 \u2191/\u2193 to navigate \u00b7 Esc to cancel", TERM_DIM)], size=13)
A('  </g>')

# ------------------------------------------------------------------ panel
def head(baseline, name, count):
    """A list heading as page.html draws it: the group's name in sentence case, then its count, muted."""
    A(f'  <text x="{PX + 24}" y="{baseline}" fill="{FG}" font-size="11.5" font-weight="600" font-family="{SANS}" '
      f'letter-spacing="-0.23">{esc(name)}<tspan dx="6" fill="{DIM}" font-weight="500">{count}</tspan></text>')


_card, _tag = card, tag
card = lambda top, height: _card(CARD_X, CARD_W, top, height)
tag = lambda name, baseline, kind, widths=NAME_W: _tag(TEXT_X + widths[name] + TAG_GAP, baseline, kind)


TEXT_X = CARD_X + 16


def card_name(baseline, name, ink=FG, weight=600):
    """A session's name on its card, in page.html's face for it."""
    text(TEXT_X, baseline, name, fill=ink, size=NAME_SIZE, weight=weight, extra=NAME_TRACKING)


# The beat in which beacon asks: its card turns amber, and the chips' counts follow it.
ASKING = ("0;0.22;0.28;0.66;0.74;1")

# The search field over the cards, the panel's own magnifier in it, and under it a chip per state with
# its count of agent cards. The Toolbelt titles the panel, so the agents' own heading is hidden.
FIND_GLASS = re.search(r'<label class="find-field">\s*<svg[^>]*><path d="([^"]+)"', PAGE.read_text()).group(1)
fy0 = WY + BAR + 8
A(f'  <rect x="{CARD_X}" y="{fy0}" width="{CARD_W}" height="30" rx="9" fill="{CARD}" stroke="{CARD_BORDER}"/>')
A(f'  <g transform="translate({CARD_X + 10},{fy0 + 8.5}) scale({13/256:.4f})" fill="{DIM}"><path d="{FIND_GLASS}"/></g>')
text(CARD_X + 30, fy0 + 19.5, "Search sessions", fill=DIM, size=12.5)
CHIP_FILL = mix(FG, BG, .06)
#: A count's width in the chip's 500 11px, whose figures are tabular, measured as MEASURED is.
COUNT_W = 7.2


def chip_words(x, baseline, label, count, shown=True, ink=FG, count_ink=DIM):
    """The chip's name and its count after it, laid out by the renderer; with shown False the name only holds
    the count's place, for a count drawn over another."""
    name = esc(label) if shown else f'<tspan fill-opacity="0">{esc(label)}</tspan>'
    A(f'  <text x="{x:.1f}" y="{baseline}" fill="{ink}" font-size="11" font-weight="500" font-family="{SANS}">'
      f'{name}<tspan dx="4" fill="{count_ink}"{TABULAR}>{count}</tspan></text>')


def find_chip(x, top, label, counts, dot=None, pressed=False):
    """One state chip: its dot, its name and its count, the count crossing to the asking beat's when it
    differs. The picked chip is pressed: filled in the ink, its words in the canvas colour and its count
    at 65% of it. -> where the next chip starts."""
    w = 7 + (7 + 4 if dot else 0) + width_of(label, 11, weight=500) + 4 + COUNT_W + 7
    fill, ink, count_ink = (FG, BG, mix(BG, FG, .65)) if pressed else (CHIP_FILL, FG, DIM)
    A(f'  <rect x="{x:.1f}" y="{top}" width="{w:.1f}" height="22" rx="11" fill="{fill}"/>')
    tx = x + 7
    if dot == "exited":
        A(f'  <circle cx="{tx + 3.5:.1f}" cy="{top + 11}" r="2.75" fill="none" stroke="{DIM}" stroke-width="1.5"/>')
    elif dot:
        A(f'  <circle cx="{tx + 3.5:.1f}" cy="{top + 11}" r="3.5" fill="{dot}"/>')
    if dot:
        tx += 7 + 4
    calm, asking = counts
    if calm == asking:
        chip_words(tx, top + 15.5, label, calm, ink=ink, count_ink=count_ink)
    else:
        text(tx, top + 15.5, label, fill=ink, size=11, weight=500)
        A(f'  <g>{cycle("opacity", "1;1;0;0;1;1", ASKING)}')
        chip_words(tx, top + 15.5, label, calm, shown=False, ink=ink, count_ink=count_ink)
        A('  </g>')
        A(f'  <g opacity="0">{cycle("opacity", "0;0;1;1;0;0", ASKING)}')
        chip_words(tx, top + 15.5, label, asking, shown=False, ink=ink, count_ink=count_ink)
        A('  </g>')
    return x + w + 4


# All is the chip picked at rest: page.html starts with no state picked, which is All.
cx0, ctop = CARD_X, fy0 + 30 + 7
for label, counts, dot in (("All", (4, 4), None), ("Needs you", (0, 1), BLOCKED_BORDER), ("Working", (3, 2), LIT),
                           ("Idle", (1, 1), DIM), ("Exited", (0, 0), "exited")):
    cx0 = find_chip(cx0, ctop, label, counts, dot, pressed=label == "All")

# A session at work, its own report under its name, and a teammate below it.
c1 = ctop + 22 + 8
card(c1, 114)
pill(CARD_X + CARD_W - 16, c1 + 15.5, "Working", LIT, mix(LIT, CARD, .14))
card_name(c1 + 31, "atlas")
tag("atlas", c1 + 31, "claude")
text(TEXT_X, c1 + 52, "Refactor the token parser", fill=DIM, size=12.5)
text(TEXT_X, c1 + 72, "Writing tests", fill=DIM, size=12.5)
x = middot(TEXT_X + width_of("Writing tests", 12.5), c1 + 72)
mark("clock", x, c1 + 62, 12, DIM)
text(x + 16, c1 + 72, "2m", fill=DIM, size=12.5)
# The port its dev server listens on, at the report line's right end, in JavaScript's tint: the panel's
# 16px badge, its words at 600 10px on the line's baseline.
A(f'  <rect x="{CARD_X + CARD_W - 16 - 38}" y="{c1 + 60}" width="38" height="16" rx="4" fill="{mix(KIND_JS, CARD, .14)}"/>')
text(CARD_X + CARD_W - 16 - 19, c1 + 72, ":5173", fill=KIND_JS, size=10, weight=600, extra=' text-anchor="middle"')
A(f'  <g mask="url(#tick)">'
  f'<rect x="{TEXT_X}" y="{c1+80}" width="330" height="5" fill="{FG}" opacity="0.16"/>'
  f'<rect x="{TEXT_X}" y="{c1+80}" width="150" height="5" fill="{LIT}">'
  f'{cycle("width", "150;150;270;270", "0;0.60;0.78;1")}</rect></g>')
chips(TEXT_X, c1 + 102, [("branch", "main", None), ("model", "Fable 5.1", None)])

t1 = c1 + 114
A(f'  <path d="M{CARD_X+36} {t1} v13 h11" fill="none" stroke="{RULE}" stroke-width="1.5"/>')
# A teammate's dots stack, 2px each and 1.5px apart, and light runs down them: page.html's cascade.
for i in range(3):
    A(f'  <circle cx="{CARD_X+60}" cy="{t1+16+(i-1)*3.5}" r="1" fill="{LIT}" opacity="0.55">'
      f'<animate attributeName="opacity" values="0.2;1;0.2" keyTimes="0;0.5;1" calcMode="spline" '
      f'keySplines="{EASE_IN_OUT};{EASE_IN_OUT}" dur="1.1s" begin="{i*0.14:.2f}s" repeatCount="indefinite"/></circle>')
text(CARD_X + 78, t1 + 22, "reviewer", fill=DIM, size=13)

# The session that needs you: beat one turns the whole card amber, and its
# report gives way to the question and a button per answer, in the same height.
# Its own edge goes while it waits: the amber ring takes its place.
c2 = t1 + 42
C2_H = 122
A(f'  <rect x="{CARD_X}" y="{c2}" width="{CARD_W}" height="{C2_H}" rx="{CARD_RX}" fill="{CARD}" '
  f'stroke="{CARD_BORDER}">{cycle("stroke-opacity", "1;1;0;0;1;1", ASKING)}</rect>')
A(f'  <g opacity="0">{cycle("opacity", "0;0;1;1;0;0", ASKING)}')
blocked_ring(CARD_X, CARD_W, c2, C2_H)
A('  </g>')
tag("beacon", c2 + 31, "claude")
A(f'  <g>{cycle("opacity", "1;1;0;0;1;1", ASKING)}')
card_name(c2 + 31, "beacon")
pill(CARD_X + CARD_W - 16, c2 + 15.5, "Working", LIT, mix(LIT, CARD, .14))
text(TEXT_X, c2 + 52, "Cache the pricing lookup", fill=DIM, size=12.5)
text(TEXT_X, c2 + 72, "Choosing a store", fill=DIM, size=12.5)
x = middot(TEXT_X + width_of("Choosing a store", 12.5), c2 + 72)
mark("clock", x, c2 + 62, 12, DIM)
text(x + 16, c2 + 72, "1m", fill=DIM, size=12.5)
A(f'  <g mask="url(#tick)">'
  f'<rect x="{TEXT_X}" y="{c2+80}" width="330" height="5" fill="{FG}" opacity="0.16"/>'
  f'<rect x="{TEXT_X}" y="{c2+80}" width="90" height="5" fill="{LIT}"/></g>')
chips(TEXT_X, c2 + 102, [("branch", "feat/cache", None), ("model", "Fable 5.1", None)])
A('  </g>')
A(f'  <g opacity="0">{cycle("opacity", "0;0;1;1;0;0", ASKING)}')
# Waiting, its name in the card's amber ink and a step heavier.
card_name(c2 + 31, "beacon", ink=BLOCKED_TEXT, weight=650)
pill(CARD_X + CARD_W - 16, c2 + 15.5, "Waiting", "#de935f", mix("#d7af5f", BLOCKED_BG, .2))
text(TEXT_X, c2 + 52, "Which store should the cache use?", fill=BLOCKED_TEXT, size=12.5)
# A button per answer, 4px apart: page.html's 4px 9px of padding round a 500 11.5px/1.3 line, the
# number's tabular figure 7.4px wide and 7px from the answer.
for i, answer in enumerate(("Postgres", "SQLite")):
    y_row = c2 + 58 + i * 27
    A(f'  <rect x="{TEXT_X}" y="{y_row}" width="{CARD_X + CARD_W - 16 - TEXT_X}" height="23" rx="6" '
      f'fill="{BLOCKED_TEXT}" fill-opacity=".14"/>')
    text(TEXT_X + 9, y_row + 15, str(i + 1), fill=BLOCKED_TEXT, size=11.5, weight=500, extra=TABULAR)
    text(TEXT_X + 23.4, y_row + 15, answer, fill=FG, size=11.5, weight=500)
A('  </g>')

# One finished, and one whose tree is eating the machine. It rests, so its name is the resting grey.
c3 = c2 + C2_H + 14
card(c3, 80)
card_name(c3 + 31, "ember", ink=DIM, weight=500)
tag("ember", c3 + 31, "openai", QUIET_NAME_W)
mark("checked", TEXT_X, c3 + 52 - 10, 11, LIT)
text(TEXT_X + 15, c3 + 52, "Complete", fill=SEV_OK, size=12.5, weight=600)
x = chips(TEXT_X, c3 + 69, [("branch", "main", None), ("model", "gpt-6-astra", None)])
A(f'  <g opacity="0">{cycle("opacity", "0;0;1;1", "0;0.32;0.40;1")}')
x = middot(x, c3 + 69)
mark("cpu", x, c3 + 58, 13, ALERT)
text(x + 17, c3 + 69, "CPU", fill=ALERT, size=12.5)
A('  </g>')
pill(CARD_X + CARD_W - 16, c3 + 15.5, "Idle", DIM, mix(FG, CARD, .08))

# An omp session: its state and its name come off its tab title, the rest
# from omp's own files. What the running tool is for sits under the name.
c4 = c3 + 94
card(c4, 100)
pill(CARD_X + CARD_W - 16, c4 + 15.5, "Working", LIT, mix(LIT, CARD, .14))
card_name(c4 + 31, "harbor")
tag("harbor", c4 + 31, "omp")
text(TEXT_X, c4 + 52, "Move the crawler to a container", fill=DIM, size=12.5)
text(TEXT_X, c4 + 72, "Check the nightly crawl finished", fill=DIM, size=12.5)
x = chips(TEXT_X, c4 + 89, [("branch", "main", None), ("model", "gpt-5.6-luna", None)])
text(x + 5, c4 + 89, "[", fill=DIM, size=12.5, family=MONO)
text(x + 12, c4 + 89, "h", fill="#929efa", size=12.5, weight=600, family=MONO)
text(x + 20, c4 + 89, "]", fill=DIM, size=12.5, family=MONO)
x = middot(x + 27, c4 + 89)
mark("gauge", x, c4 + 78, 13, DIM)
text(x + 17, c4 + 89, "31%", fill=DIM, size=12.5)

# The plain terminals, under their own heading. One running a command wears the busy dots, in grey.
s1 = c4 + 108
head(s1 + 26, "Sessions", 1)
card(s1 + 36, 50)
working_dots(CARD_X + 20, s1 + 56.5, DIM)
text(CARD_X + 44, s1 + 57, "~/src/website", fill=FG, size=13)
text(CARD_X + 44, s1 + 75, "vite dev", fill=DIM, size=11.5, family=MONO)

rule_y = WY + WH - 34
fy = rule_y - 78
for label in ("History", "Accounts"):
    dash = ' stroke-dasharray="1 2"' if label != "History" else ""
    A(f'  <line x1="{PX+14}" y1="{fy}" x2="{PX+PANEL_W-14}" y2="{fy}" stroke="{RULE}"{dash}/>')
    text(PX + 24, fy + 13, "›", fill=DIM, size=10.5, family=MONO)
    text(PX + 36, fy + 13, label, fill=DIM, size=10.5, family=MONO)
    fy += 18
mark("claude", PX + 24, fy + 2, 11, CLAUDE_MARK)
text(PX + 41, fy + 11, "work", fill=FG, size=10, family=MONO)
mark("checked", PX + 72, fy + 2, 11, LIT)
A(f'  <rect x="{PX+24}" y="{fy+18}" width="{PANEL_W-48}" height="3" rx="1.5" fill="{RULE}"/>')
A(f'  <rect x="{PX+24}" y="{fy+18}" width="{(PANEL_W-48)*.42}" height="3" rx="1.5" fill="{SEV_OK}"/>')
text(PX + 24, fy + 35, "42%", fill=DIM, size=10, family=MONO)
text(PX + PANEL_W - 24, fy + 35, "5h 2h", fill=DIM, size=10, family=MONO, extra=' text-anchor="end"')
A(f'  <line x1="{PX+14}" y1="{rule_y}" x2="{PX+PANEL_W-14}" y2="{rule_y}" stroke="{RULE}"/>')
# The taskmaster as it comes: off, its hood grey.
hood(PX + 23, rule_y + 8, on=False)
A(f'  <line x1="{PX+50}" y1="{rule_y+8}" x2="{PX+50}" y2="{rule_y+26}" stroke="{RULE}"/>')
text(PX + 59, rule_y + 22, "2026.09.20", fill=DIM, size=12, family=MONO)
mark("reload", PX + PANEL_W - 62, rule_y + 10, 14, DIM)
mark("gear", PX + PANEL_W - 34, rule_y + 10, 14, DIM)
print(f"sessions card bottom {s1 + 86}, foot rule {rule_y}", file=sys.stderr)

# The pointer arrives on the waiting card and clicks it: the terminal follows.
A(f'  <g opacity="0">{cycle("opacity", "0;0;1;1;0;0", "0;0.38;0.44;0.72;0.78;1")}')
A(f'  <circle cx="{CARD_X+286}" cy="{c2+48}" r="4" fill="{BLOCKED_BORDER}" opacity="0">'
  f'{cycle("r", "4;4;4;40;40", "0;0.52;0.55;0.62;1")}'
  f'{cycle("opacity", "0;0;0.4;0;0", "0;0.52;0.55;0.62;1")}</circle>')
A(f'  <path d="M0,0 L0,19 L4.6,14.6 L7.6,21.2 L10.6,19.9 L7.7,13.4 L13.7,13Z" '
  f'transform="translate({CARD_X+286},{c2+48})" fill="{POINTER_FILL}" stroke="{POINTER_EDGE}" '
  f'stroke-width="1.6" stroke-linejoin="round"/>')
A('  </g>')

A('  </g>')
A('</svg>')
pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
             pathlib.Path(__file__).resolve().parent / "banner.svg").write_text("\n".join(out) + "\n")
