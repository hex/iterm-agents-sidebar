# ABOUTME: Creates and loads this Mac's private key, certificate and public-key pin.
# ABOUTME: Keeps identity file operations under the daemon's held records lock.
import base64
import binascii
import hashlib
import os
import ssl
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from phone_records import HeldLock


@dataclass(frozen=True)
class Identity:
    folder: Path
    key_path: Path
    cert_path: Path
    spki_sha256: bytes


@dataclass(frozen=True)
class IdentityUnreadable:
    reason: str


def _openssl(argv: list[str], step: str, *, umask: int = -1) -> bytes | IdentityUnreadable:
    try:
        return subprocess.run(argv, capture_output=True, check=True, timeout=5, umask=umask).stdout
    except subprocess.TimeoutExpired:
        return IdentityUnreadable(f"{step}: openssl timed out after 5 s")
    except subprocess.CalledProcessError as error:
        return IdentityUnreadable(f"{step}: openssl exited {error.returncode}")
    except OSError as error:
        return IdentityUnreadable(f"{step}: {error}")


def _remove_temporaries(paths: list[Path], failure: IdentityUnreadable) -> IdentityUnreadable:
    errors = [failure.reason]
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            errors.append(f"remove {path}: {error}")
    return IdentityUnreadable("; ".join(errors))


def _create_identity(folder: Path, key: Path, cert: Path, openssl: Path) -> IdentityUnreadable | None:
    temporary, published = [], []
    step = "create identity folder"
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        step = "set identity folder mode"
        folder.chmod(0o700)
        step = "remove leftover identity temporaries"
        for path in folder.glob(".identity-*.tmp"):
            if path.is_file() or path.is_symlink():
                path.unlink()
        step = "prepare identity temporaries"
        for _ in range(2):
            fd, name = tempfile.mkstemp(prefix=".identity-", suffix=".tmp", dir=folder)
            temporary.append(Path(name))
            try:
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
        tmp_key, tmp_cert = temporary
        made = _openssl([str(openssl), "req", "-x509", "-newkey", "ec", "-pkeyopt",
                        "ec_paramgen_curve:prime256v1", "-pkeyopt", "ec_param_enc:named_curve",
                        "-nodes", "-days", "36500", "-subj", "/CN=agents-sidebar", "-addext",
                        "basicConstraints=critical,CA:FALSE", "-keyout", str(tmp_key), "-out", str(tmp_cert)],
                       "make key and certificate", umask=0o077)
        if isinstance(made, IdentityUnreadable):
            return _remove_temporaries(temporary, made)
        for path, name in zip(temporary, ("key.pem", "cert.pem")):
            step = f"fsync temporary {name}"
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
        step = "replace cert.pem"
        os.replace(tmp_cert, cert)
        published.append(cert)
        step = "replace key.pem"
        os.replace(tmp_key, key)
        published.append(key)
        step = "open identity folder for fsync"
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            step = "fsync identity folder"
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as error:
        cleanup = temporary + (published if len(published) != 2 else [])
        return _remove_temporaries(cleanup, IdentityUnreadable(f"{step}: {error}"))
    return None


def _require_lock(lock):
    if not isinstance(lock, HeldLock) or lock.fd is None:
        raise ValueError("identity requires a held lock")


def open_identity(lock: HeldLock, folder: Path, openssl: Path = Path("/usr/bin/openssl")) -> Identity | IdentityUnreadable:
    """This Mac's identity: made only at first start, when the folder does not exist yet; a folder
    without its key or certificate is unreadable until make_identity replaces them."""
    _require_lock(lock)
    try:
        if not _is_folder(folder):
            failure = _create_identity(folder, folder / "key.pem", folder / "cert.pem", openssl)
            if failure is not None:
                return failure
        return _open_identity(folder, openssl)
    except OSError as error:
        return IdentityUnreadable(f"inspect identity files: {error}")


def make_identity(lock: HeldLock, folder: Path, openssl: Path = Path("/usr/bin/openssl")) -> Identity | IdentityUnreadable:
    """Reset this Mac's identity: removes the key and certificate, then makes and opens a new pair."""
    _require_lock(lock)
    key, cert = folder / "key.pem", folder / "cert.pem"
    for path in (key, cert):
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            return IdentityUnreadable(f"remove {path.name}: {error}")
    try:
        failure = _create_identity(folder, key, cert, openssl)
        if failure is not None:
            return failure
        return _open_identity(folder, openssl)
    except OSError as error:
        return IdentityUnreadable(f"inspect identity files: {error}")


def _is_folder(path: Path) -> bool:
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def _entry_exists(path: Path) -> bool:
    try:
        path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True


def _open_identity(folder: Path, openssl: Path) -> Identity | IdentityUnreadable:
    key, cert = folder / "key.pem", folder / "cert.pem"
    if not _entry_exists(key) and not _entry_exists(cert):
        return IdentityUnreadable("key.pem and cert.pem missing")
    if not _entry_exists(key):
        return IdentityUnreadable("key.pem missing")
    if not _entry_exists(cert):
        return IdentityUnreadable("cert.pem missing")
    for path in (key, cert):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            return IdentityUnreadable(f"{path.name} is not a regular file")
        mode = stat.S_IMODE(info.st_mode)
        if mode != 0o600:
            return IdentityUnreadable(f"{path.name} mode is {mode:o}, not 600")
    mode = stat.S_IMODE(folder.stat().st_mode)
    if mode != 0o700:
        return IdentityUnreadable(f"folder mode is {mode:o}, not 700")
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key)
    except (ssl.SSLError, OSError) as error:
        return IdentityUnreadable(f"key and certificate do not load together: {error}")
    public = _openssl([str(openssl), "x509", "-pubkey", "-noout", "-in", str(cert)], "read public key")
    if isinstance(public, IdentityUnreadable):
        return public
    begin, end = b"-----BEGIN PUBLIC KEY-----", b"-----END PUBLIC KEY-----"
    if (public.count(begin) != 1 or public.count(end) != 1
            or not public.strip().startswith(begin) or not public.strip().endswith(end)):
        return IdentityUnreadable("public key output is not one PUBLIC KEY PEM block")
    body = public.strip()[len(begin):-len(end)]
    try:
        der = base64.b64decode(b"".join(body.split()), validate=True)
    except binascii.Error:
        return IdentityUnreadable("public key PEM body is not base64")
    if len(der) != 91:
        return IdentityUnreadable(f"public key is {len(der)} bytes, not a named-curve P-256 key")
    return Identity(folder, key, cert, hashlib.sha256(der).digest())
