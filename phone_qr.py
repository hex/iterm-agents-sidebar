# ABOUTME: Builds the pairing string the phone app scans and draws it as a QR PNG.
# ABOUTME: The image comes from macOS's CoreImage through osascript, with the string on stdin only.
import base64
import binascii
import ipaddress
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

import phone_network


def _base64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _check_port(name: str, port: int) -> None:
    if type(port) is not int or not 1025 <= port <= 65535:
        raise ValueError(f"{name} must be 1025 to 65535: {port!r}")


def _is_code(code: str) -> bool:
    try:
        raw = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4))
    except (binascii.Error, ValueError):
        return False
    return len(raw) == 16 and _base64url(raw) == code


def address_fields(*, local: ipaddress.IPv4Address | None, hostname: str | None,
                   tailnet: ipaddress.IPv4Address | None) -> dict[str, str]:
    """Where this Mac listens, as the QR and the first frame of a phone's /live name it: its address on the local
    network with its .local hostname (l and h, together or not at all) and its tailnet address (t), at least one of
    local and tailnet."""
    if (local is None) != (hostname is None):
        raise ValueError("local and hostname go together")
    if local is None and tailnet is None:
        raise ValueError("a local or a tailnet address is needed")
    for name, address in (("local", local), ("tailnet", tailnet)):
        if address is not None and not isinstance(address, ipaddress.IPv4Address):
            raise ValueError(f"{name} must be an IPv4 address")
    if hostname is not None and not phone_network.is_local_hostname(hostname):
        raise ValueError(f"hostname must be DNS labels ending in .local: {hostname!r}")
    fields = {"l": str(local), "h": hostname} if local is not None else {}
    return fields if tailnet is None else {**fields, "t": str(tailnet)}


def pairing_string(*, local: ipaddress.IPv4Address | None, hostname: str | None,
                   tailnet: ipaddress.IPv4Address | None, panel_port: int, pairing_port: int, key_sha256: bytes,
                   code: str) -> str:
    """The QR's string, version 2: where this Mac listens (address_fields), the panel and pairing ports, the
    public-key hash and the code."""
    fields = address_fields(local=local, hostname=hostname, tailnet=tailnet)
    _check_port("panel_port", panel_port)
    _check_port("pairing_port", pairing_port)
    if len(key_sha256) != 32:
        raise ValueError(f"key_sha256 must be 32 bytes: {len(key_sha256)}")
    if not _is_code(code):
        raise ValueError("code must be 16 bytes as unpadded base64url")
    where = "".join(f"&{name}={value}" for name, value in fields.items())
    return (f"agents-sidebar://pair?v=2{where}&p={panel_port}&q={pairing_port}"
            f"&k={_base64url(key_sha256)}&c={code}")


QR_PROGRAM = """ObjC.import('CoreImage'); ObjC.import('AppKit');
function run(argv) {
  const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
  const f = $.CIFilter.filterWithName('CIQRCodeGenerator');
  f.setValueForKey(data, 'inputMessage'); f.setValueForKey($('M'), 'inputCorrectionLevel');
  const img = f.outputImage;
  const ext = img.extent;
  const n = ext.size.width;
  const scale = 8, quiet = 3;
  const side = (n + 2 * quiet) * scale;
  const ctx = $.CIContext.contextWithOptions($());
  const scaled = img.imageByApplyingTransform($.CGAffineTransformMakeScale(scale, scale)).imageByApplyingTransform($.CGAffineTransformMakeTranslation(quiet*scale, quiet*scale));
  const white = $.CIImage.imageWithColor($.CIColor.colorWithRedGreenBlue(1,1,1)).imageByCroppingToRect($.CGRectMake(0,0,side,side));
  const out = scaled.imageByCompositingOverImage(white);
  const cg = ctx.createCGImageFromRect(out, $.CGRectMake(0,0,side,side));
  const rep = $.NSBitmapImageRep.alloc.initWithCGImage(cg);
  const png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $());
  return png.base64EncodedStringWithOptions(0).js;
}
"""
QR_TIMEOUT_S = 5.0
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _first_line(output: bytes) -> str:
    lines = output.decode("utf-8", errors="replace").splitlines()
    return lines[0][:200] if lines else ""


def _square_side(png: bytes) -> int | None:
    if len(png) < 24 or not png.startswith(PNG_SIGNATURE) or png[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", png[16:24])
    return width if width == height and width > 0 else None


@dataclass(frozen=True)
class QrImage:
    png: bytes
    side: int


@dataclass(frozen=True)
class QrUnmade:
    reason: str


def qr_png(text: str, osascript: Path = Path("/usr/bin/osascript")) -> QrImage | QrUnmade:
    try:
        result = subprocess.run([str(osascript), "-l", "JavaScript", "-e", QR_PROGRAM],
                                input=text.encode("utf-8"), capture_output=True, timeout=QR_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return QrUnmade(f"{osascript} timed out after {QR_TIMEOUT_S:g} s")
    except OSError as error:
        return QrUnmade(f"{osascript} not run: {error}")
    if result.returncode != 0:
        return QrUnmade(f"{osascript} exited {result.returncode}: {_first_line(result.stderr)}")
    try:
        png = base64.b64decode(result.stdout.removesuffix(b"\n"), validate=True)
    except binascii.Error:
        return QrUnmade(f"{osascript} printed no PNG")
    side = _square_side(png)
    if side is None:
        return QrUnmade(f"{osascript} printed no PNG")
    return QrImage(png, side)
