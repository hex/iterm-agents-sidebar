// ABOUTME: Section 6, item 3's peer check from the helper's side: connects to a Unix socket and names the process listening.
// ABOUTME: Opens no listener; peer_listen.py is the other end, and the run needs the owner's word first (README).
import Darwin
import Foundation

func runPeer(_ options: Options, _ results: Results) throws -> Outcome {
    let path = try options.path("socket")
    let fd = socket(AF_UNIX, SOCK_STREAM, 0)
    guard fd >= 0 else { throw UsageError("socket failed: \(String(cString: strerror(errno)))") }
    defer { close(fd) }
    var address = sockaddr_un()
    address.sun_family = sa_family_t(AF_UNIX)
    let capacity = MemoryLayout.size(ofValue: address.sun_path)
    guard path.utf8.count < capacity else { throw UsageError("socket path is \(path.utf8.count) bytes; at most \(capacity - 1)") }
    withUnsafeMutableBytes(of: &address.sun_path) { buffer in
        buffer.copyBytes(from: path.utf8)
        buffer[path.utf8.count] = 0
    }
    let connected = withUnsafePointer(to: &address) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
    }
    guard connected == 0 else { throw UsageError("connect to \(path) failed: \(String(cString: strerror(errno)))") }
    var peerPid: pid_t = 0
    var length = socklen_t(MemoryLayout<pid_t>.size)
    guard getsockopt(fd, SOL_LOCAL, LOCAL_PEERPID, &peerPid, &length) == 0 else {
        throw UsageError("LOCAL_PEERPID failed: \(String(cString: strerror(errno)))")
    }
    var uid: uid_t = 0, gid: gid_t = 0
    guard getpeereid(fd, &uid, &gid) == 0 else { throw UsageError("getpeereid failed: \(String(cString: strerror(errno)))") }
    var buffer = [CChar](repeating: 0, count: 4 * Int(MAXPATHLEN))
    let found = proc_pidpath(peerPid, &buffer, UInt32(buffer.count))
    let peerPath = found > 0 ? String(cString: buffer) : "unknown: proc_pidpath \(String(cString: strerror(errno)))"
    let hello = "helper \(getpid())\n"
    _ = hello.withCString { write(fd, $0, strlen($0)) }
    var reply = [UInt8](repeating: 0, count: 4096)
    let read = Darwin.read(fd, &reply, reply.count)
    results.write("peer", [
        "peerPid": Int(peerPid), "peerUid": Int(uid), "peerGid": Int(gid), "peerPath": peerPath, "ownUid": Int(getuid()),
        "ownPid": Int(getpid()), "ownPath": Bundle.main.executablePath ?? NSNull(),
        "reply": read > 0 ? String(decoding: reply[0..<read], as: UTF8.self) : NSNull(),
    ])
    return .ok(["peerPid": Int(peerPid), "peerPath": peerPath])
}
