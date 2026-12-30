# ABOUTME: Checks each phone request's authority by its pinned certificate alone, whatever address it comes from.
# ABOUTME: Keeps the authorization matrix and response policy independent of listeners and storage.
import hashlib
import hmac
import json
import re
import ssl
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Pairing:
    pairing_id: str
    certificate_sha256: bytes
    answer_sha256: bytes | None = None
    voice_sha256: bytes | None = None


class RouteKind(Enum):
    DATA = "data"
    ACTION = "action"
    LIVE = "live"
    PAIR = "pair"
    POLL = "poll"
    #: POST /term: a terminal on a pane, served in the gateway.
    TERM = "term"
    #: GET /term/<id>/ws: that terminal's WebSocket.
    TERM_SOCKET = "term socket"
    #: POST /photo: a JPEG the gateway checks, keeps and has the daemon type the path of.
    PHOTO = "photo"
    #: GET /shot: an answer for a shot this pairing uploaded.
    SHOT = "shot"
    NOTICES = "notices"
    NOTICE_ANSWER = "notice answer"
    VOICE = "voice"
    WAITING = "waiting"
    WAITING_ANSWER = "waiting answer"


@dataclass(frozen=True)
class PairRequest:
    pass


@dataclass(frozen=True)
class PollRequest:
    pending_id: str
    poll_secret: str


@dataclass(frozen=True)
class Admitted:
    kind: RouteKind
    pairing: Pairing
    #: The terminal a TERM_SOCKET request names; None for every other route.
    terminal_id: str | None = None


@dataclass(frozen=True)
class Refused:
    status: int
    content_type: str
    body: bytes


@dataclass(frozen=True)
class PhoneCertificate:
    pem: str
    sha256: bytes


def check_certificate(pem: str) -> PhoneCertificate | Refused:
    if len(pem.encode("utf-8", errors="surrogatepass")) > 4096:
        return _refusal("certificate too large")
    if not pem.isascii():
        return _refusal("certificate not ASCII")
    begin, end = "-----BEGIN CERTIFICATE-----", "-----END CERTIFICATE-----"
    if (pem.count(begin) != 1 or pem.count(end) != 1
            or not pem.strip().startswith(begin) or not pem.strip().endswith(end)):
        return _refusal("expected exactly one certificate")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        context.load_verify_locations(cadata=pem)
    except ssl.SSLError:
        return _refusal("certificate does not load")
    stats = context.cert_store_stats()
    if stats["x509"] != 1:
        return _refusal("expected exactly one certificate")
    if stats["x509_ca"] != 0:
        return _refusal("certificate can vouch for others")
    der = ssl.PEM_cert_to_DER_cert(pem.strip())
    return PhoneCertificate(pem, hashlib.sha256(der).digest())


def _refusal(reason: str, status: int = 400) -> Refused:
    return Refused(status, "application/json", json.dumps({"error": reason}, separators=(",", ":")).encode("ascii"))


def check_label(text: str) -> str | Refused:
    label = "".join(char for char in text if not unicodedata.category(char).startswith("C")).strip()
    if not 1 <= len(label) <= 80:
        return _refusal("label must be 1 to 80 printable characters")
    return label


class Port(Enum):
    PANEL = "panel"
    PAIRING = "pairing"


class Role(Enum):
    FIRST = "first"
    ANSWER = "answer"
    VOICE = "voice"


@dataclass(frozen=True)
class Peer:
    pairing: Pairing | None
    role: Role = Role.FIRST


def admit_peer(port: Port, certificate_sha256: bytes | None, pairings: Iterable[Pairing]) -> Peer | Refused:
    """A connection's peer by its certificate's exact hash against the live pairings, on the panel port; the pairing
    port asks for no certificate and admits every peer to its routes. The peer's address decides nothing."""
    if port is Port.PAIRING and certificate_sha256 is not None:
        raise ValueError("the pairing port asks for no certificate")
    if port is Port.PAIRING:
        return Peer(None)
    if certificate_sha256 is not None:
        for item in pairings:
            if hmac.compare_digest(certificate_sha256, item.certificate_sha256):
                return Peer(item)
            if item.answer_sha256 is not None and hmac.compare_digest(certificate_sha256, item.answer_sha256):
                return Peer(item, Role.ANSWER)
            if item.voice_sha256 is not None and hmac.compare_digest(certificate_sha256, item.voice_sha256):
                return Peer(item, Role.VOICE)
    return _refusal("not paired", 403)


#: The panel routes the gateway forwards to the daemon. The terminal routes, served in the gateway, are matched apart.
ROUTES = {
    ("GET", "/settings"): RouteKind.DATA,
    ("GET", "/taskmaster"): RouteKind.DATA,
    ("GET", "/past"): RouteKind.DATA,
    ("GET", "/activity"): RouteKind.DATA,
    ("GET", "/live"): RouteKind.LIVE,
    **{("POST", path): RouteKind.ACTION for path in (
        "/settings", "/taskmaster", "/action", "/accounts", "/update", "/statusline", "/tab-status",
        "/closed-windows/restore", "/closed-windows/dismiss",
        "/context", "/reopen", "/link", "/untie", "/review", "/stop-port", "/open-port",
        "/github", "/rebuild", "/page-error",
    )},
}
PANEL = {
    **{route: (Role.FIRST, kind) for route, kind in ROUTES.items()},
    ("POST", "/term"): (Role.FIRST, RouteKind.TERM),
    ("POST", "/photo"): (Role.FIRST, RouteKind.PHOTO),
    ("GET", "/shot"): (Role.FIRST, RouteKind.SHOT),
    ("POST", "/notices"): (Role.FIRST, RouteKind.NOTICES),
    ("POST", "/notice-answer"): (Role.ANSWER, RouteKind.NOTICE_ANSWER),
    ("POST", "/voice"): (Role.FIRST, RouteKind.VOICE),
    ("GET", "/waiting"): (Role.VOICE, RouteKind.WAITING),
    ("POST", "/waiting"): (Role.VOICE, RouteKind.WAITING_ANSWER),
}
#: A terminal's WebSocket, by the id POST /term answered: secrets.token_urlsafe(16).
TERM_SOCKET_PATH = re.compile(r"/term/([A-Za-z0-9_-]{22})/ws")
RESPONSE_HEADERS = b"Cache-Control: no-store\r\n"


def admit_request(port: Port, head: bytes, peer: Peer) -> Admitted | PairRequest | PollRequest | Refused:
    lines = head.decode("latin-1").split("\r\n")
    try:
        method, target, version = lines[0].split(" ")
        if not target.startswith("/") or not version.startswith("HTTP/"):
            return _refusal("not found", 404)
        path = urlsplit(target).path
    except ValueError:
        return _refusal("not found", 404)
    headers = {}
    for line in lines[1:]:
        name, separator, value = line.partition(":")
        if separator and name.lower() in ("content-type", "x-pair-poll"):
            headers.setdefault(name.lower(), []).append(value.strip(" \t"))
    if port is Port.PAIRING:
        pending = re.fullmatch(r"/pair/([A-Za-z0-9_-]{22})", path)
        kind = (RouteKind.PAIR if (method, path) == ("POST", "/pair") else
                RouteKind.POLL if method == "GET" and pending is not None else None)
    else:
        terminal = TERM_SOCKET_PATH.fullmatch(path) if method == "GET" else None
        route = (Role.FIRST, RouteKind.TERM_SOCKET) if terminal else PANEL.get((method, path))
        if route is None and peer.role is Role.FIRST:
            if (method, path) == ("POST", "/uninstall"):
                return _refusal("uninstall stays on the Mac", 403)
            return _refusal("not found", 404)
        if route is None or peer.role is not route[0]:
            return _refusal("wrong certificate role", 403)
        kind = route[1]
        if (peer.role is not Role.FIRST or kind is RouteKind.VOICE) and target != path:
            return _refusal("malformed body")
    if kind is None:
        return _refusal("not found", 404)
    if kind in (RouteKind.ACTION, RouteKind.PAIR, RouteKind.TERM, RouteKind.NOTICES, RouteKind.NOTICE_ANSWER,
                RouteKind.VOICE, RouteKind.WAITING_ANSWER):
        content_types = headers.get("content-type", [])
        if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() != "application/json":
            return _refusal("expected application/json", 415)
    if kind is RouteKind.PHOTO:
        content_types = headers.get("content-type", [])
        if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() != "image/jpeg":
            return _refusal("expected image/jpeg", 415)
    if kind is RouteKind.PAIR:
        return PairRequest()
    if kind is RouteKind.POLL:
        poll_secrets = headers.get("x-pair-poll", [])
        if len(poll_secrets) != 1 or not poll_secrets[0]:
            return _refusal("missing X-Pair-Poll", 403)
        return PollRequest(pending[1], poll_secrets[0])
    assert peer.pairing is not None, "the panel port requires a paired peer"
    return Admitted(kind, peer.pairing, terminal[1] if terminal is not None else None)

