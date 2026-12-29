# ABOUTME: Draws assets/settings.svg for the README: the settings drawer, every row read out
# ABOUTME: of page.html's SETTING_ROWS and every default out of sidebar.py, as the panel shows it.
import pathlib, re, sys
from panel_draw import *  # noqa: F401,F403
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from sidebar import DEFAULT_SETTINGS  # noqa: E402
from update import repository_page  # noqa: E402

W = 880
GUT, COL_W = 24, (W - 3 * 24) // 2
COLS = (GUT, GUT + COL_W + GUT)
SHEET = mix(FG, BG, .04)   # color-mix(--fg 4%, --bg)
GUIDE = mix(FG, CARD, .14) # color-mix(--fg 14%, transparent) over the card
TITLE_H, PLAIN_H, CHILD_H = 33, 31, 27
# A row's note: 11px type in lines 15px apart, under the row's name and across the card.
NOTE_SIZE, NOTE_LINE = 11, 15
# A slider's row is RAIL_H taller than a switch's. The rail's middle is RAIL_AT under the name's, and the names of
# its stops or its two ends are NAMES_AT under it.
RAIL_H, RAIL_AT, NAMES_AT = 36, 21, 38
PAGE_TEXT = PAGE.read_text()
# The notes the sheet writes at defaults on rows that carry none in SETTING_ROWS: Mobile access off says what
# it is for, and Follow the terminal's background names the colour it read, here the panel's own background.
PHONE_OFF_NOTE = re.search(r'^const PHONE_OFF_NOTE = "([^"]+)";$', PAGE_TEXT, re.M).group(1)
TERMINAL_NOTE = re.search(r"`(Terminal background )\$\{snapshot\.terminal_background\}`", PAGE_TEXT).group(1) + BG
# What a row of the owner's own words says under its name while it holds none.
EMPTY_WORDS = re.search(r'saved\(\)\.replace\(.*\) \|\| "([^"]+)"', PAGE_TEXT).group(1)
# The row under the last card that opens the uninstall confirmation.
UNINSTALL = re.search(r'textContent: "(Uninstall the panel[^"]*)"', PAGE_TEXT).group(1)
UNINSTALL_H = 24


def note_of(row):
    """What the sheet writes under the row at defaults."""
    if row.get("k") == "phone_access" and not DEFAULT_SETTINGS["phone_access"]:
        return PHONE_OFF_NOTE
    if row.get("k") == "follow_terminal" and DEFAULT_SETTINGS["follow_terminal"]:
        return TERMINAL_NOTE
    if "longest" in row:
        return EMPTY_WORDS
    return row.get("note", "")


def hidden_at_defaults(row):
    """Whether the sheet hides the row at defaults: an option under a switch that is off, or the button that
    brings dismissed offers back while no offer is dismissed."""
    if row.get("action") == "offers":
        return DEFAULT_SETTINGS["offer_statusline"] is not False and DEFAULT_SETTINGS["offer_tab_status"] is not False
    return bool(row.get("needs")) and not DEFAULT_SETTINGS[row["needs"]]


def note_lines(row):
    """The row's note, broken into lines that fit the card, or none."""
    lines = []
    for word in note_of(row).split():
        if lines and width_of(lines[-1] + " " + word, NOTE_SIZE) <= COL_W - 20:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


def slides(row):
    """Whether the row sets a value on a rail."""
    return "range" in row or "stops" in row


def row_height(row):
    """The row's name and control, and under them its note if it has one."""
    notes = note_lines(row)
    return ((CHILD_H if row.get("needs") else PLAIN_H) + (RAIL_H if slides(row) else 0)
            + (len(notes) * NOTE_LINE + 4 if notes else 0))


def switch(right, mid, on):
    """The 28x17 pill, green when on."""
    x, y = right - 28, mid - 8.5
    bg = LIT if on else FG
    A(f'  <rect x="{x}" y="{y}" width="28" height="17" rx="8.5" fill="{bg}" opacity="{1 if on else 0.18}"/>')
    kx = x + 13 if on else x + 2
    A(f'  <circle cx="{kx + 6.5}" cy="{mid}" r="6.5" fill="#ffffff"/>')


def rail(left, right, mid, row, v):
    """The value beside the name, and under both a rail lit up to its knob, over the names of every stop, spaced
    evenly, or of the range's two ends."""
    text(right, mid + 4, worded(row, v), fill=FG, size=12, weight=600, extra=' text-anchor="end"')
    stops = row.get("stops")
    lo, hi = (0, len(stops) - 1) if stops else row["range"][:2]
    x, end = (left + 11, right - 2) if stops else (left + 1, right - 1)
    at = lambda value: round(x + 8 + (value - lo) / (hi - lo) * (end - x - 16), 1)
    here, y = at(stops.index(v) if stops else v), mid + RAIL_AT
    A(f'  <rect x="{x}" y="{y-2}" width="{end-x}" height="4" rx="2" fill="{mix(FG, CARD, .14)}"/>')
    A(f'  <rect x="{x}" y="{y-2}" width="{here-x:.1f}" height="4" rx="2" fill="{LIT}"/>')
    if stops:
        for i, stop in enumerate(stops):
            A(f'  <circle cx="{at(i)}" cy="{y}" r="4" fill="{LIT if at(i) < here else mix(FG, CARD, .24)}"/>')
            name = worded(row, stop).replace("%", "").replace(" min", "m").replace(" h", "h")
            text(at(i), mid + NAMES_AT + 3.5, name, fill=FG if stop == v else DIM, size=10,
                 weight=600 if stop == v else 400, extra=' text-anchor="middle"')
    else:
        text(left, mid + NAMES_AT + 3.5, worded(row, lo), fill=DIM, size=10)
        text(right, mid + NAMES_AT + 3.5, worded(row, hi), fill=DIM, size=10, extra=' text-anchor="end"')
    A(f'  <circle cx="{here}" cy="{y}" r="8" fill="#ffffff"/>')


def pick(right, mid, words):
    w = width_of(words, 11) * 1.02 + 30
    x = right - w
    A(f'  <rect x="{x}" y="{mid-12}" width="{w:.1f}" height="24" rx="7" fill="{FG}" opacity="0.05"/>')
    A(f'  <rect x="{x}" y="{mid-12}" width="{w:.1f}" height="24" rx="7" fill="none" stroke="{FG}" opacity="0.16" stroke-width="0.5"/>')
    text(x + 8, mid + 4, words, fill=FG, size=11, weight=500)
    A(f'  <path d="M{right-14} {mid-3} l3 3 l3 -3 M{right-14} {mid+1} l3 -3 l3 3" fill="none" '
      f'stroke="{DIM}" stroke-width="1.2" transform="translate(0,-0.5)"/>')


def step(right, mid, words):
    w = 24 + 34 + 24
    x = right - w
    A(f'  <rect x="{x}" y="{mid-12}" width="{w}" height="24" rx="7" fill="{FG}" opacity="0.05"/>')
    A(f'  <rect x="{x}" y="{mid-12}" width="{w}" height="24" rx="7" fill="none" stroke="{FG}" opacity="0.16" stroke-width="0.5"/>')
    for lx in (x + 24, x + 58):
        A(f'  <line x1="{lx}" y1="{mid-12}" x2="{lx}" y2="{mid+12}" stroke="{FG}" opacity="0.12" stroke-width="0.5"/>')
    text(x + 12, mid + 4.5, "−", fill=FG, size=13, weight=500, extra=' text-anchor="middle"')
    text(x + 41, mid + 3.5, words, fill=FG, size=11, weight=600, family=MONO, extra=' text-anchor="middle"')
    text(x + 70, mid + 4.5, "+", fill=FG, size=13, weight=500, extra=' text-anchor="middle"')


def worded(row, v):
    """A slider's value as the sheet words it."""
    if row.get("minutes"):
        return "Instant" if v == 0 else f"{v} min" if v % 60 else f"{v // 60} h"
    if row.get("pct"):
        return f"{round(v * (100 if row.get('range', [0, 100])[1] <= 1 else 1))}%"
    return f"{v:g}{row.get('unit', '')}"


def control(row, left, right, mid):
    """The row's control at its default."""
    if "action" in row:
        return
    v = DEFAULT_SETTINGS[row["k"]]
    if slides(row):
        rail(left, right, mid, row, v)
    elif "steps" in row:
        # As the drawer writes it: two decimals, one trailing zero dropped.
        step(right, mid, f"{v:.2f}"[:-1] + "×")
    elif "choices" in row:
        pick(right, mid, dict(row["choices"])[v])
    elif "longest" in row:
        text(right, mid + 4, "Edit" if v else "Add", fill=DIM, size=11, extra=' text-anchor="end"')
    else:
        switch(right, mid, bool(v))


def about_height(master):
    """The room under a card's title for what its switch does, 2px into the title's own padding."""
    return len(note_lines(master)) * NOTE_LINE + 6 if master and master.get("note") else 0


def card_height(master, kids):
    return (TITLE_H + about_height(master) + sum(row_height(r) for r in kids)
            + (8 if kids and kids[-1].get("needs") else 0))


def sheet_card(x, y, head, master, kids):
    """One topic as a card: the title with its switch, then its rows."""
    h = card_height(master, kids)
    A(f'  <rect x="{x}" y="{y}" width="{COL_W}" height="{h}" rx="8" fill="{CARD}" stroke="{CARD_BORDER}"/>')
    text(x + 10, y + 21, master["label"] if master else head["head"], fill=FG, size=12.5, weight=600)
    right = x + COL_W - 10
    if head.get("fold"):
        A(f'  <path d="M{right-8} {y+14} l4 4 l4 -4" fill="none" stroke="{FG}" stroke-width="1.2"/>')
    if master:
        switch(right, y + 16.5, bool(DEFAULT_SETTINGS[master["k"]]))
        for k, words in enumerate(note_lines(master)):
            text(x + 10, y + TITLE_H - 2 + NOTE_SIZE + k * NOTE_LINE, words, fill=DIM, size=NOTE_SIZE)
    ry = y + TITLE_H + about_height(master)
    for i, row in enumerate(kids):
        child = bool(row.get("needs"))
        rh = row_height(row)
        line_h = CHILD_H if child else PLAIN_H
        if not child:
            A(f'  <line x1="{x}" y1="{ry}" x2="{x+COL_W}" y2="{ry}" stroke="{FG}" opacity="0.14" stroke-dasharray="1 2"/>')
        mid = ry + line_h / 2
        if child:
            # The guide: down from the title, an elbow into each option.
            last = i + 1 == len(kids) or not kids[i + 1].get("needs")
            elbow = ry + rh / 2 if slides(row) else mid
            A(f'  <line x1="{x+12}" y1="{ry}" x2="{x+12}" y2="{elbow if last else ry + rh}" stroke="{GUIDE}"/>')
            A(f'  <line x1="{x+12}" y1="{elbow}" x2="{x+18}" y2="{elbow}" stroke="{GUIDE}"/>')
        # A row the sheet hides at defaults is greyed: the figure shows every setting.
        dimmed = hidden_at_defaults(row)
        if dimmed:
            A('  <g opacity="0.4">')
        left = x + (22 if child else 10)
        text(left, mid + 4, row["label"], fill=FG, size=12)
        control(row, left, right, mid)
        for k, words in enumerate(note_lines(row)):
            text(left, ry + line_h - 4 + NOTE_SIZE + k * NOTE_LINE, words, fill=DIM, size=NOTE_SIZE)
        if dimmed:
            A('  </g>')
        ry += rh
    return h


# The drawer's last card: where the install comes from, two rows that each
# open a page on GitHub, an arrow where a control would sit. The figure shows
# the public mirror, which an install with no origin of its own leads to.
REPOSITORY_ROWS = [repository_page(None).removeprefix("https://"), "Release notes"]
REPOSITORY_H = TITLE_H + PLAIN_H * len(REPOSITORY_ROWS)


def repository_card(x, y):
    A(f'  <rect x="{x}" y="{y}" width="{COL_W}" height="{REPOSITORY_H}" rx="8" fill="{CARD}" stroke="{CARD_BORDER}"/>')
    text(x + 10, y + 21, "Repository", fill=FG, size=12.5, weight=600)
    ry = y + TITLE_H
    for label in REPOSITORY_ROWS:
        A(f'  <line x1="{x}" y1="{ry}" x2="{x+COL_W}" y2="{ry}" stroke="{FG}" opacity="0.14" stroke-dasharray="1 2"/>')
        mid = ry + PLAIN_H / 2
        text(x + 10, mid + 4, label, fill=FG, size=12)
        # The page's 256-unit arrow, drawn 12 px wide at the row's right end.
        A(f'  <path transform="translate({x + COL_W - 22} {mid - 6}) scale(0.046875)" fill="{DIM}" '
          f'd="M200,64V168a8,8,0,0,1-16,0V83.31L69.66,197.66a8,8,0,0,1-11.32-11.32L172.69,72H88a8,8,0,0,1,0-16H192A8,8,0,0,1,200,64Z"/>')
        ry += PLAIN_H
    return REPOSITORY_H


# Group the rows as settingsBody does: a head opens a card, a master row sits
# in its title, and rows follow until the next head.
cards = []
rows = setting_rows()
i = 0
while i < len(rows):
    row = rows[i]; i += 1
    if "head" in row:
        master = rows[i] if i < len(rows) and rows[i].get("master") else None
        if master:
            i += 1
        cards.append([row, master, []])
    else:
        cards[-1][2].append(row)

# Two columns in the sheet's order, parted where the longer one is shortest. Repository and the button end the second.
heights = [card_height(master, kids) + 9 for _, master, kids in cards]
longer = lambda n: max(sum(heights[:n]), sum(heights[n:]) + REPOSITORY_H + 9 + UNINSTALL_H)
parted = min(range(len(cards) + 1), key=longer)
left, right = cards[:parted], cards[parted:]
H = 24 + 20 + longer(parted) + 30

A(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" role="img" '
  f'aria-label="The settings drawer: Alerts, When a session waits for you, When one finishes, Taskmaster, Look, On a card, Rows, Experimental and Repository, '
  f'then the Uninstall button. Every setting with its default and the note under it, On a card expanded, and greyed, the rows the defaults hide, '
  f'the button that shows the foot\'s offers again among them">')
A('  <title>Settings</title>')
A(f'  <rect width="{W}" height="{H}" rx="16" fill="{SHEET}"/>')
text(GUT + 2, 30, "Settings", fill=FG, size=11.5, weight=600)
for col, x in ((left, COLS[0]), (right, COLS[1])):
    y = 44
    for title, master, kids in col:
        y += sheet_card(x, y, title, master, kids) + 9
    if col is right:
        y += repository_card(x, y) + 9
        # A plain button under the cards, in the dim 11px type, padded 10px in.
        text(x + 11, y + UNINSTALL_H / 2 + 4, UNINSTALL, fill=DIM, size=11)
A('</svg>')
pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
             pathlib.Path(__file__).resolve().parent / "settings.svg").write_text("\n".join(out) + "\n")
