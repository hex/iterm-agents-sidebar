# ABOUTME: The iTerm2 a pane writer's tests talk to: colours, a session's own profile and the writes made to it, an
# ABOUTME: app that finds sessions by id, refusing what iTerm2 refuses, and the connection iterm2.rpc types through.
from iterm2 import api_pb2


class Colour:
    """iterm2.Color as a profile hands it out: floats from 0 to 255."""
    def __init__(self, red, green, blue, alpha=255):
        self.red, self.green, self.blue, self.alpha = red, green, blue, alpha

    def __eq__(self, other):
        return isinstance(other, Colour) and (other.red, other.green, other.blue, other.alpha) == \
            (self.red, self.green, self.blue, self.alpha)

    def __repr__(self):
        return f"Colour{(self.red, self.green, self.blue, self.alpha)}"


#: The profile fields the pane writers set, as iterm2.LocalWriteOnlyProfile names its setters.
FIELDS = ("badge_text", "badge_color", "badge_color_light", "badge_color_dark",
          "tab_color", "tab_color_light", "tab_color_dark",
          "use_tab_color", "use_tab_color_light", "use_tab_color_dark")


class LocalProfile:
    """What iterm2.LocalWriteOnlyProfile does for a writer: takes the fields and remembers them. A setter it
    lacks is an AttributeError, as on the real one."""
    def __init__(self):
        self.values = {}

    def __getattr__(self, name):
        field = name.removeprefix("set_")
        if name.startswith("set_") and field in FIELDS:
            return lambda value: self.values.__setitem__(field, value)
        raise AttributeError(name)


class Api:
    LocalWriteOnlyProfile = LocalProfile
    Color = Colour


class Session:
    """A pane with its own profile. A write lands on the profile, a colour as the floats iTerm2 reads it back as;
    a colour of None is refused whole, as iTerm2 answers REQUEST_MALFORMED."""
    def __init__(self, sid, profile):
        self.session_id = sid
        self.profile = profile
        self.writes = []
        self.reads = 0

    async def async_get_profile(self):
        self.reads += 1
        return self.profile

    async def async_set_profile_properties(self, local):
        if any(value is None for field, value in local.values.items() if "color" in field):
            raise RuntimeError("REQUEST_MALFORMED")
        self.writes.append(dict(local.values))
        for field, value in local.values.items():
            if isinstance(value, Colour):
                value = Colour(*(c / 255 * 255 for c in (value.red, value.green, value.blue)), value.alpha)
            setattr(self.profile, field, value)


class App:
    """One tab with `sessions` in view, and `hidden` behind the one that is maximized."""
    def __init__(self, *sessions, hidden=()):
        self.sessions = {s.session_id: s for s in (*sessions, *hidden)}
        self.terminal_windows = [type("W", (), {"tabs": [type("T", (), {
            "sessions": list(sessions), "minimized_sessions": list(hidden)})()]})()]

    def get_session_by_id(self, sid):
        return self.sessions.get(sid)


OK = api_pb2.SendTextResponse.Status.OK
SESSION_NOT_FOUND = api_pb2.SendTextResponse.Status.SESSION_NOT_FOUND


class Connection:
    """What iterm2.rpc sends one pane's requests through and reads their replies from. `statuses` answers the next
    writes in turn, OK once they run out; a write answered otherwise never reaches the pane. `broadcast` is the
    other panes of the pane's broadcast group, which iTerm2 types each write into too unless the write suppresses it.
    A status that is a string is an error reply instead, which iterm2.rpc raises as RPCException. While `held` is
    an Event, a reply waits for it: an unset one is a reply that never comes. While `stalled` is one, a send that
    has typed its key waits for it before it returns; `failing`, an exception, is raised there instead."""

    def __init__(self, pane):
        self.pane, self.statuses, self.replies, self.broadcast = pane, [], {}, []
        self.held = self.stalled = self.failing = None

    async def async_send_message(self, request):
        status = self.statuses.pop(0) if self.statuses else OK
        if status == OK:
            sent = request.send_text_request
            for pane in [self.pane] + ([] if sent.suppress_broadcast else self.broadcast):
                await pane.async_send_text(sent.text)
        if self.stalled is not None:
            await self.stalled.wait()
        if self.failing is not None:
            raise self.failing
        if isinstance(status, str):
            self.replies[request.id] = api_pb2.ServerOriginatedMessage(id=request.id, error=status)
        else:
            self.replies[request.id] = api_pb2.ServerOriginatedMessage(
                id=request.id, send_text_response=api_pb2.SendTextResponse(status=status))

    async def async_dispatch_until_id(self, request_id):
        if self.held is not None:
            await self.held.wait()
        return self.replies.pop(request_id)


class TakesKeys:
    """A pane double that iterm2.rpc reaches through its connection, as it reaches an iterm2.Session."""

    @property
    def connection(self):
        if "_connection" not in vars(self):
            self._connection = Connection(self)
        return self._connection
