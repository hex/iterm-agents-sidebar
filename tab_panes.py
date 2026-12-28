# ABOUTME: The panes of an iTerm2 tab, and of every tab, with those a maximized pane hides.
# ABOUTME: iTerm2 lists a hidden pane apart from its tab's sessions, though its program runs on.
import math


def of_tab(tab, rows):
    """The tab's panes in their order. iTerm2 does not say where a hidden pane sits, so while a pane is maximized
    each keeps its place in `rows`, the last reading's; a pane that reading lacks comes last."""
    if not tab.minimized_sessions:
        return list(tab.sessions)
    place = {row["session_id"]: row["pane_index"] for row in rows}
    return sorted([*tab.sessions, *tab.minimized_sessions], key=lambda session: place.get(session.session_id, math.inf))


def every(app):
    """Every pane of every tab, in no order."""
    return [session for window in app.terminal_windows for tab in window.tabs
            for session in (*tab.sessions, *tab.minimized_sessions)]
