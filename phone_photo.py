# ABOUTME: A photo from the phone on the Mac: the walk that admits only the one JPEG shape the app sends, the
# ABOUTME: folder it is kept in, the names the Mac makes for it, and the sweep that deletes it after 7 days.
"""Shared by the phone gateway, which checks, writes and sweeps photos, and
the daemon, which types a photo's path into a Claude Code session.

check_jpeg walks a JPEG's structure without decoding it: a photo is admitted
only as SOI, an optional JFIF APP0, ICC profile APP2s, the tables (each DQT
and DHT whole tables, never empty), one 8-bit
baseline frame of 1 or 3 components at most MAX_EDGE pixels a side, one
baseline scan, and EOI as the last two bytes. Every other segment is metadata
or a shape the app never sends, and is refused in words the phone shows.
"""

import errno
import os
import re
import secrets
import stat
import string
import time
from pathlib import Path

#: Where the folder's walk starts; tests point it at a folder of their own.
HOME = Path.home()
#: The photo folder's parts below HOME, each opened through the one before it.
FOLDER_PARTS = ("Library", "Application Support", "agents-sidebar", "phone-photos")
SHOT_PARTS = (*FOLDER_PARTS[:-1], "phone-shots")
#: How many of the last parts the Mac makes when absent, with mode 0700; the others are macOS's own.
MADE_PARTS = 2
#: A photo's name: 20 letters drawn by the Mac (94 bits, no digit to pick a dialog's option), then .jpg.
NAME = re.compile(r"[a-z]{20}\.jpg")
#: The most bytes one photo may hold: its base64 stays under the smallest per-image limit the vision page gives.
MAX_BYTES = 3 * 1024 * 1024
#: The most bytes of a file Claude Code attaches from an @ mention: a photo up to this is typed as one, a larger one
#: is pasted.
MENTION_BYTES = 256 * 1024
#: The most bytes of photos the folder keeps; past it an upload is refused.
FOLDER_LIMIT = 1024 ** 3
#: The most photos the folder keeps, whatever their bytes; at it an upload is refused.
FOLDER_FILES = 2000
#: How long a photo stays, by its mtime.
KEEP_SECONDS = 7 * 24 * 3600


class FolderUnsafe(Exception):
    """The photo folder, or a folder on the way to it, is not one the Mac may write in; the message says why."""


class Untypable(Exception):
    """The photo folder's path holds a byte the stroke cannot carry; the message names its position."""


def photo_folder(parts=FOLDER_PARTS):
    return HOME.joinpath(*parts)


class PhotoFolder:
    """The photo folder held open by descriptor, for `with`: every file operation goes through `fd`, so the
    folder cannot be swapped between its check and a write. With make, the parts the Mac owns are made when
    absent; without, an absent part raises FileNotFoundError."""

    def __init__(self, make=True, parts=FOLDER_PARTS):
        self.make = make
        self.parts = parts
        self.fd = None

    def __enter__(self):
        self.fd = open_folder(self.make, self.parts)
        return self

    def __exit__(self, *exc):
        os.close(self.fd)
        self.fd = None


def open_folder(make, parts=FOLDER_PARTS):
    """The walk from HOME, each part opened through the one before with O_NOFOLLOW -> the folder's descriptor."""
    fd = os.open(HOME, os.O_RDONLY | os.O_DIRECTORY)
    owned_from = len(parts) - MADE_PARTS
    try:
        for index, part in enumerate(parts):
            made = False
            if make and index >= owned_from:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                    made = True
                except FileExistsError:
                    pass
            try:
                inner = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as failure:
                if failure.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise FolderUnsafe(f"{HOME.joinpath(*parts[:index + 1])} is not a real directory") from None
                raise
            os.close(fd)
            fd = inner
            if index >= owned_from:
                if made:
                    os.fchmod(fd, 0o700)
                held = os.fstat(fd)
                path = HOME.joinpath(*parts[:index + 1])
                if held.st_uid != os.getuid():
                    raise FolderUnsafe(f"{path} belongs to uid {held.st_uid}, not {os.getuid()}")
                if stat.S_IMODE(held.st_mode) != 0o700:
                    raise FolderUnsafe(f"{path} has mode {stat.S_IMODE(held.st_mode):04o}, not 0700")
        return fd
    except BaseException:
        os.close(fd)
        raise


def make_name():
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(20)) + ".jpg"


def write_photo(folder, body):
    """The photo's bytes -> the Mac-made name it was written under, mode 0600, in the held folder. Never
    overwrites: a name that exists raises FileExistsError. Any failure after the file was made removes it."""
    name = make_name()
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder.fd)
    try:
        os.fchmod(fd, 0o600)
        view = memoryview(body)
        while view:
            view = view[os.write(fd, view):]
    except BaseException:
        os.close(fd)
        os.unlink(name, dir_fd=folder.fd)
        raise
    os.close(fd)
    return name


def delete_photo(folder, name):
    """Removes a photo the gateway wrote; one already gone is not an error."""
    try:
        os.unlink(name, dir_fd=folder.fd)
    except FileNotFoundError:
        pass


def is_photo(folder, name):
    """Is `name` a photo of the Mac's own in the held folder: the Mac's name pattern, a regular file of this
    user, mode 0600? Read with lstat, so a link there is never followed."""
    if not NAME.fullmatch(name):
        return False
    try:
        held = os.stat(name, dir_fd=folder.fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return stat.S_ISREG(held.st_mode) and held.st_uid == os.getuid() and stat.S_IMODE(held.st_mode) == 0o600


def sweep(folder, now=None):
    """Deletes the Mac's photos KEEP_SECONDS past their mtime -> (bytes the remaining photos hold, how many they are,
    names of the entries that are not the Mac's photos, which stay)."""
    now = time.time() if now is None else now
    kept, photos, others = 0, 0, []
    for name in sorted(os.listdir(folder.fd)):
        held = os.stat(name, dir_fd=folder.fd, follow_symlinks=False)
        if not (NAME.fullmatch(name) and stat.S_ISREG(held.st_mode)):
            others.append(name)
        elif now - held.st_mtime >= KEEP_SECONDS:
            delete_photo(folder, name)
        else:
            kept += held.st_size
            photos += 1
    return kept, photos, others


def stroke(name, parts=FOLDER_PARTS):
    """A photo's name -> the text typed for a photo of at most MENTION_BYTES: @, the photo's path in double quotes,
    and one space."""
    return f'@"{typable_path(name, parts)}" '


def paste(name, parts=FOLDER_PARTS):
    """A photo's name -> the text typed for a photo over MENTION_BYTES: its path alone in one bracketed paste, which
    Claude Code turns into an image as the paste arrives."""
    return f"\x1b[200~{typable_path(name, parts)}\x1b[201~"


def typable_path(name, parts=FOLDER_PARTS):
    """A photo's name -> its path, refused as Untypable when the folder's path holds a control character, which
    would type as a key and an ESC end a paste early, or a double quote, which would end a mention's quotes."""
    folder = str(photo_folder(parts))
    for position, character in enumerate(folder):
        if ord(character) < 0x20 or ord(character) == 0x7F or character == '"':
            raise Untypable(f"the photo folder's path holds {character!r} at position {position}")
    return f"{folder}/{name}"


#: The long edge, in pixels, that the Claude API keeps on Claude 4.7 and later; the app scales to it.
MAX_EDGE = 2576
#: At most this many bytes of ICC profile segments: a profile describes colour, and any larger is not one the
#: app sends.
MAX_ICC_BYTES = 64 * 1024

SOI, EOI, SOS, SOF0, DHT, DQT, DRI, APP0, APP2, COM = 0xD8, 0xD9, 0xDA, 0xC0, 0xC4, 0xDB, 0xDD, 0xE0, 0xE2, 0xFE
#: Start-of-frame markers other than SOF0: progressive, lossless, extended and arithmetic frames.
OTHER_FRAMES = frozenset({0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
RESTARTS = frozenset(range(0xD0, 0xD8))

NOT_A_JPEG = "not a JPEG"
NOT_BASELINE = "the photo is not a baseline JPEG"
TOO_LARGE = f"the photo is larger than {MAX_EDGE} pixels"
CUT_SHORT = "the photo is cut short"
AFTER_END = "the photo has bytes after its end"
TWO_SCANS = "the photo has more than one scan"


def metadata(marker):
    name = "COM" if marker == COM else f"APP{marker - APP0}"
    return f"the photo carries metadata ({name})"


def broken(at):
    return f"the photo's structure is broken at byte {at}"


def check_words(words):
    """Only a single line of literal prompt text can precede the checked Enter."""
    if not isinstance(words, str) or not words:
        return "the message must be nonempty text"
    try:
        if len(words.encode()) > 2000:
            return "the message exceeds 2,000 bytes"
    except UnicodeEncodeError:
        return "the message must be UTF-8"
    if words.startswith("/") or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in words):
        return "the message cannot start with / or contain control characters"
    return None


def check_jpeg(body):
    """The bytes of a photo -> None when they are the one shape admitted, else the words of the refusal."""
    if body[:2] != b"\xff\xd8":
        return NOT_A_JPEG
    at, jfif, icc_bytes, frame, tables = 2, False, 0, None, set()
    while True:
        if at + 4 > len(body):
            return CUT_SHORT
        if body[at] != 0xFF:
            return broken(at)
        marker = body[at + 1]
        length = int.from_bytes(body[at + 2:at + 4], "big")
        data = body[at + 4:at + 2 + length]
        if length < 2:
            return broken(at + 2)
        if at + 2 + length > len(body):
            return CUT_SHORT
        if marker == APP0:
            if jfif or not data.startswith(b"JFIF\0"):
                return metadata(marker)
            jfif = True
        elif marker == APP2:
            icc_bytes += len(data)
            if not data.startswith(b"ICC_PROFILE\0") or icc_bytes > MAX_ICC_BYTES:
                return metadata(marker)
        elif 0xE0 <= marker <= 0xEF or marker == COM:
            return metadata(marker)
        elif marker in OTHER_FRAMES:
            return NOT_BASELINE
        elif marker == SOF0:
            if frame is not None:
                return broken(at)
            refusal, frame = read_frame(data, at)
            if refusal:
                return refusal
        elif marker in (DQT, DHT, DRI):
            if marker != DRI and not whole_tables(marker, data):
                return broken(at)
            tables.add(marker)
        elif marker == SOS:
            if frame is None or not {DQT, DHT} <= tables:
                return broken(at)
            refusal = check_scan_header(data, frame, at)
            if refusal:
                return refusal
            return check_scan(body, at + 2 + length)
        else:
            return broken(at)
        at += 2 + length


def whole_tables(marker, data):
    """Does a DQT's or DHT's data hold one or more whole tables and nothing else? A DQT table is its precision and
    id byte, then 64 values of 1 byte, or of 2 when the precision is 1; a DHT table is its class and id byte, 16
    counts, then as many symbols as the counts add up to."""
    at = 0
    while at < len(data):
        if marker == DQT:
            precision = data[at] >> 4
            if precision > 1:
                return False
            at += 1 + 64 * (precision + 1)
        else:
            if at + 17 > len(data):
                return False
            at += 17 + sum(data[at + 1:at + 17])
    return 0 < at == len(data)


def read_frame(data, at):
    """An SOF0's data -> (refusal, None) or (None, the frame's component ids)."""
    if len(data) < 6:
        return broken(at), None
    precision, height, width, count = data[0], int.from_bytes(data[1:3], "big"), int.from_bytes(data[3:5], "big"), data[5]
    if precision != 8:
        return NOT_BASELINE, None
    if count not in (1, 3) or len(data) != 6 + 3 * count or not height or not width:
        return broken(at), None
    if height > MAX_EDGE or width > MAX_EDGE:
        return TOO_LARGE, None
    ids = [data[6 + 3 * i] for i in range(count)]
    if len(set(ids)) != count:
        return broken(at), None
    return None, frozenset(ids)


def check_scan_header(data, frame, at):
    """An SOS's data -> None when it is one baseline scan naming every component of the frame."""
    if not data or len(data) != 1 + 2 * data[0] + 3:
        return broken(at)
    count = data[0]
    ids = [data[1 + 2 * i] for i in range(count)]
    if len(set(ids)) != count or frozenset(ids) != frame:
        return broken(at)
    start, end, approximation = data[1 + 2 * count:]
    if (start, end, approximation) != (0, 63, 0):
        return NOT_BASELINE
    return None


def check_scan(body, at):
    """The entropy-coded data from `at` -> None when every 0xFF in it is stuffed or a restart, up to EOI at the end."""
    while True:
        found = body.find(b"\xff", at)
        if found < 0 or found + 1 >= len(body):
            return CUT_SHORT
        following = body[found + 1]
        if following == 0 or following in RESTARTS:
            at = found + 2
        elif following == EOI:
            return None if found + 2 == len(body) else AFTER_END
        elif following == SOS:
            return TWO_SCANS
        else:
            return broken(found)
