# ABOUTME: Checks certificate admission and the exact phone route matrix.
# ABOUTME: Uses placeholder devices, real certificates and literal refusal bytes.
import hashlib
import json
import ssl
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def pairing_certificate(tmp_path, extensions):
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    argv = ["/usr/bin/openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
            "ec_paramgen_curve:prime256v1", "-pkeyopt", "ec_param_enc:named_curve",
            "-nodes", "-days", "1", "-subj", "/CN=agents-sidebar",
            "-keyout", str(key), "-out", str(cert)]
    for extension in extensions:
        argv.extend(["-addext", extension])
    subprocess.run(argv, capture_output=True, check=True, timeout=5)
    return cert


@pytest.mark.parametrize("extensions", [
    ["basicConstraints=critical,CA:FALSE"],
    ["keyUsage=digitalSignature"],
    ["basicConstraints=critical,CA:TRUE", "keyUsage=digitalSignature"],
])
def test_pair_certificate_preserves_pem_and_hashes_der(tmp_path, extensions):
    import phone

    cert = pairing_certificate(tmp_path, extensions)
    pem = cert.read_text()
    received = " \n" + pem + " " * (4094 - len(pem))
    der = subprocess.run(["/usr/bin/openssl", "x509", "-outform", "DER", "-in", str(cert)],
                         capture_output=True, check=True, timeout=5).stdout

    result = phone.check_certificate(received)

    assert result == phone.PhoneCertificate(received, hashlib.sha256(der).digest())
    assert len(result.sha256) == 32


def test_pair_certificate_refuses_more_than_4096_utf8_bytes(tmp_path):
    import phone

    pem = pairing_certificate(tmp_path, ["basicConstraints=CA:FALSE"]).read_text()
    received = pem + "\u00e9" * ((4096 - len(pem)) // 2 + 1)

    assert phone.check_certificate(received) == phone.Refused(
        400, "application/json", b'{"error":"certificate too large"}')


@pytest.mark.parametrize("pem", ["\u00e9", "\ud800"])
def test_pair_certificate_refuses_non_ascii(pem):
    import phone

    assert phone.check_certificate(pem) == phone.Refused(
        400, "application/json", b'{"error":"certificate not ASCII"}')


@pytest.mark.parametrize("case", ["garbage", "two", "duplicate", "prefix", "suffix", "reversed"])
def test_pair_certificate_requires_one_block_and_only_whitespace_outside(tmp_path, case):
    import phone

    pem = pairing_certificate(tmp_path, ["basicConstraints=CA:FALSE"]).read_text()
    if case == "two":
        other = tmp_path / "other"
        other.mkdir()
        received = pem + pairing_certificate(other, ["basicConstraints=CA:FALSE"]).read_text()
    else:
        received = {"garbage": "garbage", "duplicate": pem + pem,
                    "prefix": "garbage" + pem, "suffix": pem + "garbage",
                    "reversed": "-----END CERTIFICATE-----\n-----BEGIN CERTIFICATE-----"}[case]

    assert phone.check_certificate(received) == phone.Refused(
        400, "application/json", b'{"error":"expected exactly one certificate"}')


@pytest.mark.parametrize("body", ["garbage", "YWJj", ""])
def test_pair_certificate_refuses_a_block_that_ssl_cannot_load(body):
    import phone

    pem = "-----BEGIN CERTIFICATE-----\n" + body + "\n-----END CERTIFICATE-----"

    assert phone.check_certificate(pem) == phone.Refused(
        400, "application/json", b'{"error":"certificate does not load"}')


@pytest.mark.parametrize("extensions", [[], ["basicConstraints=critical,CA:TRUE"]])
def test_pair_certificate_refuses_certificates_that_can_sign_others(tmp_path, extensions):
    import phone

    pem = pairing_certificate(tmp_path, extensions).read_text()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=pem)
    assert context.cert_store_stats() == {"x509": 1, "crl": 0, "x509_ca": 1}

    assert phone.check_certificate(pem) == phone.Refused(
        400, "application/json", b'{"error":"certificate can vouch for others"}')


@pytest.mark.parametrize(("text", "expected"), [
    ("\x00A\n\u200bB\ud800\ue000\U000e0001", "AB"),
    ("  label  ", "label"), ("\u00e9", "\u00e9"), ("x" * 80, "x" * 80),
    (" a b ", "a b"), ("\x00 a\x07 ", "a"), (" " + "x" * 80 + " ", "x" * 80),
])
def test_pair_label_strips_category_c_characters(text, expected):
    import phone

    assert phone.check_label(text) == expected


@pytest.mark.parametrize("text", ["", "   ", "x" * 81, "\x00\n\u200b\ud800\ue000"])
def test_pair_label_requires_one_to_80_characters_after_stripping(text):
    import phone

    body = json.dumps({"error": "label must be 1 to 80 printable characters"},
                      separators=(",", ":")).encode("ascii")
    assert body == b'{"error":"label must be 1 to 80 printable characters"}'
    assert phone.check_label(text) == phone.Refused(400, "application/json", body)


def status_data():
    """`tailscale status --json` as far as the gateway reads it: whether Tailscale runs, and this Mac's addresses."""
    return {"BackendState": "Running", "Self": {"TailscaleIPs": ["100.64.0.1", "fd7a:115c:a1e0::1"]}}


PENDING = "pending-placeholder-22"
POLL_SECRET = "poll-secret-placeholder"[:22]


def pairing_for():
    import phone

    return phone.Pairing("test-pairing", bytes.fromhex("ab" * 32))


def request_head(headers=(), method="POST", target="/action"):
    return (f"{method} {target} HTTP/1.1\r\n"
            + "".join(f"{name}: {value}\r\n" for name, value in headers) + "\r\n").encode("latin-1")


@pytest.mark.parametrize("port", ["PANEL", "PAIRING"])
def test_peer_admission_is_by_the_panel_certificate_alone(port):
    import phone

    paired = pairing_for()
    digest = paired.certificate_sha256 if port == "PANEL" else None
    assert phone.admit_peer(phone.Port[port], digest, [paired]) == phone.Peer(paired if port == "PANEL" else None)


@pytest.mark.parametrize("case", ["absent", "unpaired", "another"])
def test_panel_peer_requires_a_paired_certificate(case):
    import phone

    paired = pairing_for()
    digest = {"absent": None, "unpaired": paired.certificate_sha256, "another": bytes.fromhex("cd" * 32)}[case]
    pairings = [] if case == "unpaired" else [paired]
    assert phone.admit_peer(phone.Port.PANEL, digest, pairings) == phone.Refused(
        403, "application/json", b'{"error":"not paired"}')


def test_pairing_port_never_takes_a_client_certificate():
    import phone

    with pytest.raises(ValueError) as caught:
        phone.admit_peer(phone.Port.PAIRING, bytes.fromhex("ab" * 32), [])
    assert str(caught.value) == "the pairing port asks for no certificate"


PANEL_ROUTES = {
    ("GET", "/settings"): "DATA", ("GET", "/taskmaster"): "DATA", ("GET", "/past"): "DATA", ("GET", "/activity"): "DATA",
    ("GET", "/live"): "LIVE",
    **{("POST", path): "ACTION" for path in (
        "/settings", "/taskmaster", "/action", "/accounts", "/update", "/statusline", "/tab-status",
        "/closed-windows/restore", "/closed-windows/dismiss",
        "/context", "/reopen", "/link", "/untie", "/review", "/stop-port", "/open-port",
        "/github", "/rebuild", "/page-error")},
}


def test_panel_route_matrix_and_response_headers_are_exact():
    import phone

    assert phone.ROUTES == {route: phone.RouteKind[kind] for route, kind in PANEL_ROUTES.items()}
    assert phone.RESPONSE_HEADERS == b"Cache-Control: no-store\r\n"


@pytest.mark.parametrize(("method", "path"), PANEL_ROUTES)
def test_panel_matrix_routes_admit_the_paired_peer(method, path):
    import phone

    paired = pairing_for()
    head = request_head([("Content-Type", "application/json")], method, path + "?ignored=1")
    assert phone.admit_request(phone.Port.PANEL, head, phone.Peer(paired)) == phone.Admitted(
        phone.RouteKind[PANEL_ROUTES[(method, path)]], paired)


@pytest.mark.parametrize(("method", "path", "headers", "expected"), [
    ("POST", "/pair?ignored=1", [("Content-Type", "application/json")], "PAIR"),
    ("GET", "/pair/" + PENDING + "?ignored=1", [("X-Pair-Poll", POLL_SECRET)], "POLL"),
])
def test_pairing_port_admits_only_its_request_types(method, path, headers, expected):
    import phone

    result = phone.admit_request(phone.Port.PAIRING, request_head(headers, method, path), phone.Peer(None))
    assert result == (phone.PairRequest() if expected == "PAIR" else phone.PollRequest(PENDING, POLL_SECRET))


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/"), ("GET", "/pair"), ("POST", "/pair"),
    ("GET", "/pair/" + PENDING), ("POST", "/pair/" + PENDING + "/confirm"),
    ("GET", "/phone"), ("POST", "/phone/allow"), ("GET", "/phone/other"),
    ("OPTIONS", "/settings"), ("PUT", "/settings"), ("GET", "/settings/"),
    ("GET", "/missing"), ("GET", "http://mac.tail1234.ts.net/settings"),
])
def test_panel_rejects_every_non_matrix_path(method, path):
    import phone

    paired = pairing_for()
    assert phone.admit_request(phone.Port.PANEL, request_head([], method, path), phone.Peer(paired)) == phone.Refused(
        404, "application/json", b'{"error":"not found"}')


@pytest.mark.parametrize(("method", "path"), [
    *PANEL_ROUTES, ("GET", "/pair"), ("GET", "/pair/" + "a" * 21),
    ("GET", "/pair/" + "a" * 23), ("GET", "/pair/" + "a" * 21 + "."),
    ("GET", "/pair/" + PENDING + "/"), ("POST", "/pair/" + PENDING),
    ("POST", "/pair/" + PENDING + "/confirm"), ("GET", "/phone"), ("OPTIONS", "/pair"),
])
def test_pairing_routes_are_exact(method, path):
    import phone

    assert phone.admit_request(phone.Port.PAIRING, request_head([], method, path), phone.Peer(None)) == phone.Refused(
        404, "application/json", b'{"error":"not found"}')


@pytest.mark.parametrize("head", [b"", b"GET /settings", b"GET /settings bad\r\n", b"GET settings HTTP/1.1\r\n",
    b"GET  /settings HTTP/1.1\r\n", b"GET /[bad HTTP/1.1\r\n"])
def test_request_line_failures_are_json_not_found(head):
    import phone

    paired = pairing_for()
    assert phone.admit_request(phone.Port.PANEL, head, phone.Peer(paired)) == phone.Refused(
        404, "application/json", b'{"error":"not found"}')


@pytest.mark.parametrize("port", ["PANEL", "PAIRING"])
@pytest.mark.parametrize("headers", [[], [("Content-Type", "text/plain")],
    [("Content-Type", "application/json"), ("Content-Type", "application/json")]])
def test_action_and_pair_require_exactly_one_json_content_type(port, headers):
    import phone

    paired = pairing_for()
    peer = phone.Peer(paired if port == "PANEL" else None)
    path = "/action" if port == "PANEL" else "/pair"
    assert phone.admit_request(phone.Port[port], request_head(headers, "POST", path), peer) == phone.Refused(
        415, "application/json", b'{"error":"expected application/json"}')


@pytest.mark.parametrize("headers", [[], [("X-Pair-Poll", "")], [("X-Pair-Poll", " \t")],
    [("X-Pair-Poll", POLL_SECRET), ("X-Pair-Poll", POLL_SECRET)]])
def test_pairing_admission_boundaries(headers):
    import phone

    assert phone.admit_request(phone.Port.PAIRING, request_head(headers, "GET", "/pair/" + PENDING),
                               phone.Peer(None)) == phone.Refused(
        403, "application/json", b'{"error":"missing X-Pair-Poll"}')


def test_uninstall_stays_on_the_mac():
    import phone

    paired = pairing_for()
    assert phone.admit_request(phone.Port.PANEL, request_head([], "POST", "/uninstall"), phone.Peer(paired)) == phone.Refused(
        403, "application/json", b'{"error":"uninstall stays on the Mac"}')
