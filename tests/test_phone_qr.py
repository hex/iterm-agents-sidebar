# ABOUTME: Exercises the phone pairing string and its QR image drawn by CoreImage through osascript.
# ABOUTME: Real osascript for the image and its CIDetector read-back; stand-in scripts for failure paths.
import base64
import ipaddress
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

LOCAL = ipaddress.IPv4Address("192.0.2.40")
HOSTNAME = "example.local"
TAILNET = ipaddress.IPv4Address("100.64.0.1")
KEY_SHA256 = bytes(range(32))
CODE = "paWlpaWlpaWlpaWlpaWlpQ"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
READER = """ObjC.import('CoreImage'); ObjC.import('AppKit');
function run(argv) {
  const img = $.CIImage.imageWithContentsOfURL($.NSURL.fileURLWithPath(argv[0]));
  const d = $.CIDetector.detectorOfTypeContextOptions($.CIDetectorTypeQRCode, $(), $({CIDetectorAccuracy: $.CIDetectorAccuracyHigh}));
  const fs = d.featuresInImage(img);
  return fs.count + '\\n' + (fs.count ? fs.objectAtIndex(0).messageString.js : '');
}
"""
FIXTURE = ("agents-sidebar://pair?v=2&l=192.0.2.40&h=example.local&t=100.64.0.1&p=49152&q=49153"
           "&k=AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8&c=paWlpaWlpaWlpaWlpaWlpQ")
#: The pairing string the phone app's parser test decodes: tests/test_phone_qr.py keeps it equal to what
#: pairing_string writes, so a field renamed on either side breaks a test.
PHONE_PAIRING_STRING = Path(__file__).resolve().parent.parent / "phone-app" / "Tests" / "Fixtures" / "pairing-string.txt"


def pairing(**changed):
    """pairing_string with the fixture's fields, some changed."""
    import phone_qr

    fields = {"local": LOCAL, "hostname": HOSTNAME, "tailnet": TAILNET, "panel_port": 49152, "pairing_port": 49153,
              "key_sha256": KEY_SHA256, "code": CODE, **changed}
    return phone_qr.pairing_string(**fields)


def refusal(**changed):
    with pytest.raises(ValueError) as refused:
        pairing(**changed)
    return str(refused.value)


def test_pairing_string_writes_every_field_in_order():
    assert pairing() == FIXTURE


def test_the_pairing_string_the_phone_app_parses_is_the_one_pairing_string_writes():
    """The Swift parser's test decodes phone-app/Tests/Fixtures/pairing-string.txt; this one fails when pairing_string
    no longer writes it. WRITE_PHONE_PAIRING_STRING=1 writes it afresh."""
    if os.environ.get("WRITE_PHONE_PAIRING_STRING") == "1":
        PHONE_PAIRING_STRING.write_text(pairing(), encoding="ascii")
    assert PHONE_PAIRING_STRING.read_text(encoding="ascii") == pairing()


def test_pairing_string_without_tailscale_carries_the_local_address_and_hostname_alone():
    assert pairing(tailnet=None) == FIXTURE.replace("&t=100.64.0.1", "")


def test_pairing_string_with_no_turned_on_network_carries_the_tailnet_address_alone():
    assert pairing(local=None, hostname=None) == FIXTURE.replace("&l=192.0.2.40&h=example.local", "")


@pytest.mark.parametrize(("local", "hostname"), [(LOCAL, None), (None, HOSTNAME)])
def test_pairing_string_refuses_a_local_address_and_hostname_apart(local, hostname):
    assert refusal(local=local, hostname=hostname) == "local and hostname go together"


def test_pairing_string_refuses_no_address_at_all():
    assert refusal(local=None, hostname=None, tailnet=None) == "a local or a tailnet address is needed"


@pytest.mark.parametrize("field", ["local", "tailnet"])
@pytest.mark.parametrize("address", ["192.0.2.40", ipaddress.IPv6Address("fd00::1"), 3221226024])
def test_pairing_string_refuses_an_address_that_is_not_ipv4(field, address):
    assert refusal(**{field: address}) == f"{field} must be an IPv4 address"


@pytest.mark.parametrize("hostname", ["Studio-2.local", "a.local", "mac.studio.local", "a" * 63 + ".local",
                                      ".".join(["a" * 63] * 3) + "." + "a" * 55 + ".local"])
def test_pairing_string_takes_a_hostname_of_dns_labels_ending_in_dot_local(hostname):
    assert pairing(hostname=hostname) == FIXTURE.replace("h=example.local", f"h={hostname}")


@pytest.mark.parametrize("hostname", [
    "", "local", ".local", "example", "example.local.", "example.LOCAL", "example.localx", "example..local",
    "-example.local", "example-.local", "exa_mple.local", "exa mple.local", "exämple.local", "exa%2Emple.local",
    "example.local\n", "a" * 64 + ".local", ".".join(["a" * 63] * 3) + "." + "a" * 56 + ".local",
    "example.local&x=1", b"example.local", 1,
])
def test_pairing_string_refuses_a_hostname_that_is_not_dns_labels_ending_in_dot_local(hostname):
    assert refusal(hostname=hostname) == f"hostname must be DNS labels ending in .local: {hostname!r}"


@pytest.mark.parametrize(("port", "shown"), [(1024, "1024"), (65536, "65536"), (0, "0"), (True, "True"),
                                             ("49152", "'49152'")])
def test_pairing_string_refuses_a_panel_port_outside_the_unprivileged_range(port, shown):
    assert refusal(panel_port=port) == f"panel_port must be 1025 to 65535: {shown}"


def test_pairing_string_takes_both_ends_of_the_port_range():
    assert pairing(panel_port=1025, pairing_port=65535) == FIXTURE.replace("p=49152&q=49153", "p=1025&q=65535")


@pytest.mark.parametrize(("port", "shown"), [(1024, "1024"), (65536, "65536"), (False, "False")])
def test_pairing_string_refuses_a_pairing_port_outside_the_unprivileged_range(port, shown):
    assert refusal(pairing_port=port) == f"pairing_port must be 1025 to 65535: {shown}"


@pytest.mark.parametrize(("key", "length"), [(KEY_SHA256[:31], 31), (KEY_SHA256 + b"\x20", 33), (b"", 0)])
def test_pairing_string_refuses_a_key_hash_that_is_not_32_bytes(key, length):
    assert refusal(key_sha256=key) == f"key_sha256 must be 32 bytes: {length}"


def test_pairing_string_writes_a_code_with_both_url_safe_characters_as_given():
    assert pairing(code="-__7__v_-__7__v_-__7_w") == FIXTURE.replace(CODE, "-__7__v_-__7__v_-__7_w")


@pytest.mark.parametrize("code", [
    CODE + "==",                  # padded
    "+__7__v_-__7__v_-__7_w",     # standard alphabet plus
    "-__7__v_-__7__v_-__7/w",     # standard alphabet slash
    "paWlpaWlpaWlpaWlpaWl",       # 15 bytes
    "paWlpaWlpaWlpaWlpaWlpaU",    # 17 bytes
    "paWlpaWlpaWlpaWlpaWlp",      # 21 characters, no whole byte count
    "paWlpaWlpaWlpaWlpaWlpR",     # 16 bytes with nonzero spare bits
    "paWlpaWlpaWlpaWlpaWl.Q",     # outside the alphabet
    "",
])
def test_pairing_string_refuses_a_code_that_is_not_16_bytes_of_unpadded_base64url(code):
    assert refusal(code=code) == "code must be 16 bytes as unpadded base64url"


def png_header(width, height):
    return PNG_SIGNATURE + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", width, height) + b"\x08\x00\x00\x00\x00" + b"\x00" * 4


def standin(tmp_path, source):
    binary = tmp_path / "osascript"
    binary.write_text(f"#!{sys.executable}\n" + source)
    binary.chmod(0o700)
    return binary


def test_qr_png_runs_osascript_with_the_fixed_argv_and_the_text_on_stdin(tmp_path):
    import phone_qr

    text = "a'b\"c\\d)e\nf"
    png = png_header(24, 24)
    binary = standin(tmp_path, f"""import json, sys
open({str(tmp_path / "argv.json")!r}, "w").write(json.dumps(sys.argv[1:]))
open({str(tmp_path / "stdin")!r}, "wb").write(sys.stdin.buffer.read())
print({base64.b64encode(png).decode()!r})
""")

    result = phone_qr.qr_png(text, binary)

    assert json.loads((tmp_path / "argv.json").read_text()) == ["-l", "JavaScript", "-e", phone_qr.QR_PROGRAM]
    assert (tmp_path / "stdin").read_bytes() == b"a'b\"c\\d)e\nf"
    assert result == phone_qr.QrImage(png=png, side=24)


def test_qr_png_names_the_os_error_when_osascript_cannot_run(tmp_path):
    import phone_qr

    binary = tmp_path / "missing"

    assert phone_qr.qr_png(FIXTURE, binary) == phone_qr.QrUnmade(
        f"{binary} not run: [Errno 2] No such file or directory: '{binary}'")


def test_qr_png_timeout_is_a_refusal_within_the_bound(tmp_path, monkeypatch):
    import phone_qr

    assert phone_qr.QR_TIMEOUT_S == 5.0
    monkeypatch.setattr(phone_qr, "QR_TIMEOUT_S", 0.2)
    binary = standin(tmp_path, "import time\ntime.sleep(10)\n")
    started = time.monotonic()

    result = phone_qr.qr_png(FIXTURE, binary)

    assert time.monotonic() - started < 1.2
    assert result == phone_qr.QrUnmade(f"{binary} timed out after 0.2 s")


@pytest.mark.parametrize(("stderr", "first"), [
    ("execution error: no CoreImage\nmore", "execution error: no CoreImage"),
    ("x" * 201 + "\nmore", "x" * 200),
    ("", ""),
])
def test_qr_png_error_exit_wins_over_a_valid_png(tmp_path, stderr, first):
    import phone_qr

    binary = standin(tmp_path, f"""import sys
print({base64.b64encode(png_header(24, 24)).decode()!r})
sys.stderr.write({stderr!r})
sys.exit(1)
""")

    assert phone_qr.qr_png(FIXTURE, binary) == phone_qr.QrUnmade(f"{binary} exited 1: {first}")


@pytest.mark.parametrize("stdout", [
    "modules=51 side=456",
    "iVBORw0KGgo*AAAANSUhEUgAAABgAAAAYCAAAAAAAAAAA",
    "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAAAAAAAAAAAA",
    "iVBORw0KGgoAAAAN SUhEUgAAABgAAAAYCAAAAAAAAAAA",
])
def test_qr_png_refuses_output_that_is_not_strict_base64(tmp_path, stdout):
    import phone_qr

    binary = standin(tmp_path, f"print({stdout!r})\n")

    assert phone_qr.qr_png(FIXTURE, binary) == phone_qr.QrUnmade(f"{binary} printed no PNG")


@pytest.mark.parametrize("output", [
    b"",
    b"GIF89a" + b"\x00" * 30,
    b"\x88PNG\r\n\x1a\n" + png_header(24, 24)[8:],
])
def test_qr_png_refuses_base64_that_is_not_a_png(tmp_path, output):
    import phone_qr

    binary = standin(tmp_path, f"print({base64.b64encode(output).decode()!r})\n")

    assert phone_qr.qr_png(FIXTURE, binary) == phone_qr.QrUnmade(f"{binary} printed no PNG")


@pytest.mark.parametrize("output", [
    png_header(24, 25),
    png_header(25, 24),
    png_header(0, 0),
    png_header(24, 24)[:23],
    PNG_SIGNATURE,
    png_header(24, 24).replace(b"IHDR", b"IDAT"),
])
def test_qr_png_refuses_a_png_whose_header_is_not_a_square(tmp_path, output):
    import phone_qr

    binary = standin(tmp_path, f"print({base64.b64encode(output).decode()!r})\n")

    assert phone_qr.qr_png(FIXTURE, binary) == phone_qr.QrUnmade(f"{binary} printed no PNG")


def test_qr_png_draws_the_pairing_string_with_a_four_module_quiet_zone():
    import phone_qr

    result = phone_qr.qr_png(FIXTURE)

    # 154 bytes at correction level M needs version 9 (53 modules; version 8 holds 152 bytes),
    # CoreImage adds one module each side (55), and the program adds three more each side.
    assert len(FIXTURE) == 154
    assert isinstance(result, phone_qr.QrImage), result
    assert result.side % 8 == 0
    assert result.side // 8 - 6 == 55
    assert result.side == 488



def read_back(tmp_path, png):
    image = tmp_path / "qr.png"
    image.write_bytes(png)
    result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", READER, str(image)],
                            capture_output=True, timeout=5)
    assert (result.returncode, result.stderr) == (0, b"")
    return result.stdout.decode("utf-8")


def test_qr_png_reads_back_as_the_exact_pairing_string(tmp_path):
    import phone_qr

    result = phone_qr.qr_png(FIXTURE)

    assert isinstance(result, phone_qr.QrImage), result
    assert read_back(tmp_path, result.png) == "1\n" + FIXTURE + "\n"


def test_qr_png_carries_quotes_backslashes_and_newlines_as_data(tmp_path):
    import phone_qr

    result = phone_qr.qr_png("a'b\"c\\d)e\nf`${g}")

    assert isinstance(result, phone_qr.QrImage), result
    assert read_back(tmp_path, result.png) == "1\na'b\"c\\d)e\nf`${g}\n"
