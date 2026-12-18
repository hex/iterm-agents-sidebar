# ABOUTME: One phone's queue of access units as decision 7 of the phone video design rules it: a unit waiting over 500 ms
# ABOUTME: is dropped with every unit behind it, a catching_up notice goes to the head, and only a keyframe resumes; beside
# ABOUTME: it, the bytes of units sent and not yet echoed by the phone, held to a budget.
from collections import deque
from dataclasses import dataclass

#: Decision 7's age bound: time in this queue only, in nanoseconds of the sender's monotonic clock.
AGE_BOUND_NS = 500_000_000


@dataclass(frozen=True)
class Unit:
    """One access unit: `seq` numbers every unit the sender queues, `frame` is the index its picture's marker carries,
    `queued_at` the monotonic ns at which it entered the queue."""

    seq: int
    frame: int
    keyframe: bool
    data: bytes
    queued_at: int


@dataclass(frozen=True)
class CatchingUp:
    """The notice a phone gets after a drop, naming the first unit dropped."""

    first_dropped: int


class PhoneQueue:
    """Units wait here, oldest first, until the writer takes them for the phone's socket."""

    def __init__(self):
        self._items: deque[Unit | CatchingUp] = deque()
        self._waiting_for_keyframe = False
        #: Seqs removed by the age bound, and seqs never queued because the phone waited for a keyframe.
        self.dropped: list[int] = []
        self.skipped: list[int] = []

    def offer(self, unit: Unit, now: int) -> None:
        self.expire(now)
        if self._waiting_for_keyframe and not unit.keyframe:
            self.skipped.append(unit.seq)
            return
        self._waiting_for_keyframe = False
        self._items.append(unit)

    def take(self, now: int) -> Unit | CatchingUp | None:
        self.expire(now)
        return self._items.popleft() if self._items else None

    def expire(self, now: int) -> None:
        """Drops the first unit and every one behind it when the first has waited longer than the bound."""
        units = [item for item in self._items if isinstance(item, Unit)]
        if not units or now - units[0].queued_at <= AGE_BOUND_NS:
            return
        self.dropped.extend(unit.seq for unit in units)
        notice = next((item for item in self._items if isinstance(item, CatchingUp)), CatchingUp(units[0].seq))
        self._items = deque([notice])
        self._waiting_for_keyframe = True

    def head_age(self, now: int) -> int | None:
        unit = next((item for item in self._items if isinstance(item, Unit)), None)
        return None if unit is None else now - unit.queued_at

    def waiting_units(self) -> int:
        return sum(1 for item in self._items if isinstance(item, Unit))

    def waiting_bytes(self) -> int:
        return sum(len(item.data) for item in self._items if isinstance(item, Unit))

    def __bool__(self) -> bool:
        return bool(self._items)


class Outstanding:
    """The units taken for the socket whose echo has not come back, and the budget their bytes are held to. A unit is
    admitted while the outstanding bytes are under the budget, so one unit larger than the budget still goes out, and
    nothing after it until echoes bring the bytes back under. Only units are counted, never notices or pings."""

    def __init__(self, budget: int):
        if budget <= 0:
            raise ValueError(f"a budget of {budget} bytes admits nothing; it must be above 0")
        self.budget = budget
        self._by_seq: dict[int, int] = {}
        self._bytes = 0

    @property
    def bytes(self) -> int:
        return self._bytes

    def sent(self, seq: int, nbytes: int) -> None:
        if seq in self._by_seq:
            raise ValueError(f"unit {seq} was sent while already outstanding")
        self._by_seq[seq] = nbytes
        self._bytes += nbytes

    def acknowledged(self, seq: int) -> None:
        if seq not in self._by_seq:
            raise ValueError(f"unit {seq} was acknowledged while not outstanding: never sent, or echoed twice")
        self._bytes -= self._by_seq.pop(seq)

    def admits(self) -> bool:
        return self._bytes < self.budget
