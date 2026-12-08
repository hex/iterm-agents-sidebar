# ABOUTME: Section 6, item 3's peer check from the listening side: one Unix socket in a new 0700 folder, one connection.
# ABOUTME: Needs the owner's OK before it runs (README); usage: python peer_listen.py <parent folder> <CaptureMeasure.app> --out <name>
"""Makes a 0700 folder under the parent, listens there on one Unix socket (no network socket), writes the socket's path
as its first line, and waits up to 60 s for one connection, which `run.sh ... peer --socket <path>` makes. It reads
the peer's pid with LOCAL_PEERPID and its uid with LOCAL_PEERCRED, finds the pid's executable with proc_pidpath, and
says whether it is the helper bundle's own executable, as decision 13's check needs. Then it removes the socket and
the folder. The helper writes the same from its side, naming this process, in its own results file.
"""
import argparse
import ctypes
import json
import os
import shutil
import socket
import struct
import tempfile
import time

from results_dir import open_new

SOL_LOCAL = 0
LOCAL_PEERCRED = 0x001
LOCAL_PEERPID = 0x002
# struct xucred: u_int cr_version; uid_t cr_uid; short cr_ngroups; gid_t cr_groups[16]
XUCRED = struct.Struct("IIh2x16I")
PROC_PIDPATHINFO_MAXSIZE = 4096


def pid_path(pid):
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    buffer = ctypes.create_string_buffer(PROC_PIDPATHINFO_MAXSIZE)
    length = libproc.proc_pidpath(pid, buffer, PROC_PIDPATHINFO_MAXSIZE)
    if length <= 0:
        return f"unknown: proc_pidpath errno {ctypes.get_errno()}"
    return buffer.value.decode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("parent")
    parser.add_argument("app")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    expected = os.path.realpath(os.path.join(args.app, "Contents", "MacOS", "CaptureMeasure"))
    folder = tempfile.mkdtemp(prefix="cm-peer-", dir=args.parent)
    path = os.path.join(folder, "s")
    if len(path.encode()) > 103:
        shutil.rmtree(folder)
        raise SystemExit(f"socket path {path} is over 103 bytes; name a shorter parent folder")
    with open_new(args.out) as out:
        def write(kind, **fields):
            out.write(json.dumps({"kind": kind, "wall": time.time(), **fields}, sort_keys=True) + "\n")
            out.flush()

        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.bind(path)
            listener.listen(1)
            listener.settimeout(60)
            write("listening", socket=path, folderMode=oct(os.stat(folder).st_mode & 0o777), pid=os.getpid())
            connection, _ = listener.accept()
            with connection:
                pid = struct.unpack("i", connection.getsockopt(SOL_LOCAL, LOCAL_PEERPID, 4))[0]
                _, uid, _, *_ = XUCRED.unpack(connection.getsockopt(SOL_LOCAL, LOCAL_PEERCRED, XUCRED.size))
                found = pid_path(pid)
                connection.settimeout(10)
                hello = connection.recv(4096).decode(errors="replace")
                connection.sendall(f"listener {os.getpid()}\n".encode())
                write("peer", peerPid=pid, peerUid=uid, ownUid=os.getuid(), peerPath=found, expected=expected,
                      isHelper=os.path.realpath(found) == expected, hello=hello)
            write("end", status="ok")
        finally:
            listener.close()
            shutil.rmtree(folder)


if __name__ == "__main__":
    main()
