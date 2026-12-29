# ABOUTME: Reads the Mac's session lock and time since hardware input for phone notifications and the taskmaster.
# ABOUTME: An unavailable reading counts as the owner at the Mac and is reported once.
import ctypes
import math
import time
from dataclasses import dataclass
from functools import lru_cache

HID_SYSTEM_STATE = 1
ANY_INPUT_EVENT = 0xffffffff
UTF8 = 0x08000100


def away(locked: bool, idle_seconds: float) -> bool:
    return locked or idle_seconds >= 120


@lru_cache(maxsize=1)
def _frameworks():
    graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    foundation = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    pointer = ctypes.c_void_p
    graphics.CGSessionCopyCurrentDictionary.argtypes = []
    graphics.CGSessionCopyCurrentDictionary.restype = pointer
    graphics.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
    graphics.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
    foundation.CFRelease.argtypes = [pointer]
    foundation.CFRelease.restype = None
    foundation.CFStringCreateWithCString.argtypes = [pointer, ctypes.c_char_p, ctypes.c_uint32]
    foundation.CFStringCreateWithCString.restype = pointer
    foundation.CFDictionaryGetValue.argtypes = [pointer, pointer]
    foundation.CFDictionaryGetValue.restype = pointer
    return graphics, foundation


def _locked(graphics, foundation):
    session = graphics.CGSessionCopyCurrentDictionary()
    if not session:
        raise OSError("no window server session")
    try:
        key = foundation.CFStringCreateWithCString(None, b"CGSSessionScreenIsLocked", UTF8)
        if not key:
            raise OSError("could not create screen lock key")
        try:
            flag = foundation.CFDictionaryGetValue(session, key)
            # WindowServer can omit the entry when the screen is unlocked.
            if not flag or flag == ctypes.c_void_p.in_dll(foundation, "kCFBooleanFalse").value:
                return False
            if flag == ctypes.c_void_p.in_dll(foundation, "kCFBooleanTrue").value:
                return True
            raise ValueError("unexpected screen lock value")
        finally:
            foundation.CFRelease(key)
    finally:
        foundation.CFRelease(session)


@dataclass(frozen=True)
class Reading:
    away: bool
    last_input: float  # Epoch seconds, like a row's idle_since.


class Presence:
    def __init__(self, log_fn):
        self.log = log_fn
        self._reported = False

    def away(self) -> bool:
        reading = self.reading()
        return reading is not None and reading.away

    def reading(self) -> Reading | None:
        """One sample of the lock and hardware clock. No sample means at the Mac."""
        try:
            graphics, foundation = _frameworks()
            locked = _locked(graphics, foundation)
            seconds = graphics.CGEventSourceSecondsSinceLastEventType(HID_SYSTEM_STATE, ANY_INPUT_EVENT)
            if not math.isfinite(seconds) or seconds < 0:
                raise ValueError(f"invalid hardware idle time: {seconds}")
        except (OSError, AttributeError, ValueError) as error:
            if not self._reported:
                self.log(f"Mac presence unreadable: {error}")
                self._reported = True
            return None
        return Reading(away(locked, seconds), time.time() - seconds)
