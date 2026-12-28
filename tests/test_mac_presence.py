# ABOUTME: Checks when a locked screen or hardware inactivity counts as away.
# ABOUTME: Uses elapsed seconds directly so a test never has to lock the Mac.
from mac_presence import Presence, away


def test_lock_or_two_minutes_without_hardware_input():
    assert away(locked=False, idle_seconds=119.999) is False
    assert away(locked=False, idle_seconds=120) is True
    assert away(locked=False, idle_seconds=121) is True
    assert away(locked=True, idle_seconds=0) is True


def test_a_reading_that_fails_counts_as_at_the_mac_and_is_said_once(monkeypatch):
    def unavailable():
        raise OSError("no window server session")

    monkeypatch.setattr("mac_presence._frameworks", unavailable)
    said = []
    presence = Presence(said.append)
    assert presence.away() is False
    assert presence.reading() is None
    assert said == ["Mac presence unreadable: no window server session"]
