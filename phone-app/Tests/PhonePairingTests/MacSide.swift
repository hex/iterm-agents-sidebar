// ABOUTME: Runs the Mac's real code from tests: the worktree's Python modules and /usr/bin/openssl.
// ABOUTME: Each run takes an argument array, feeds data on stdin, and fails the test on a nonzero exit.
import Foundation

struct CommandFailed: Error, CustomStringConvertible {
    let argv: [String]
    let status: Int32
    let stderr: String
    var description: String { "\(argv) exited \(status): \(stderr)" }
}

struct PythonNotNamed: Error, CustomStringConvertible {
    var description: String {
        "These tests run the Mac's Python code: set AGENTS_SIDEBAR_GATEWAY_PYTHON to the gateway's Python 3.12, as "
            + "docs/development.md says."
    }
}

enum MacSide {
    /// The worktree root, where `import phone` finds the Mac's phone.py.
    static let repositoryRoot = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()

    /// The gateway's Python 3.12, which runs the Mac's phone code: AGENTS_SIDEBAR_GATEWAY_PYTHON, as the Python
    /// suite names it.
    static func python() throws -> String {
        guard let path = ProcessInfo.processInfo.environment["AGENTS_SIDEBAR_GATEWAY_PYTHON"], !path.isEmpty else {
            throw PythonNotNamed()
        }
        return path
    }

    static let openssl = "/usr/bin/openssl"

    @discardableResult
    static func run(_ argv: [String], stdin: Data = Data()) throws -> Data {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: argv[0])
        process.arguments = Array(argv.dropFirst())
        process.currentDirectoryURL = repositoryRoot
        let input = Pipe(), output = Pipe(), errors = Pipe()
        process.standardInput = input
        process.standardOutput = output
        process.standardError = errors
        try process.run()
        input.fileHandleForWriting.write(stdin)
        try input.fileHandleForWriting.close()
        let out = output.fileHandleForReading.readDataToEndOfFile()
        let err = errors.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else {
            throw CommandFailed(argv: argv, status: process.terminationStatus,
                                stderr: String(decoding: err, as: UTF8.self))
        }
        return out
    }

    static func runPython(_ program: String, _ arguments: [String] = [], stdin: Data = Data()) throws -> [String: String] {
        // -B: the worktree's Python files are only read, and no bytecode is written beside them.
        let out = try run([try python(), "-B", "-c", program] + arguments, stdin: stdin)
        return try JSONDecoder().decode([String: String].self, from: out)
    }

    /// A fresh, empty folder removed when `body` returns.
    static func withScratchFolder<T>(_ body: (URL) throws -> T) throws -> T {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("phone-pairing-tests-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        return try body(folder)
    }

    struct Identity {
        let certificatePath: String
        let keyPath: String
        let spkiSHA256: Data
    }

    /// Makes this Mac's identity with phone_identity.open_identity, the daemon's own code,
    /// which runs /usr/bin/openssl with its fixed argv and hashes the SubjectPublicKeyInfo.
    static func makeIdentity(in folder: URL) throws -> Identity {
        let program = """
        import json, sys
        from pathlib import Path
        import phone_identity, phone_records
        base = Path(sys.argv[1])
        lock = phone_records.take_lock(base / "lock")
        assert isinstance(lock, phone_records.HeldLock), lock
        identity = phone_identity.open_identity(lock, base / "identity")
        assert isinstance(identity, phone_identity.Identity), identity
        print(json.dumps({"cert": str(identity.cert_path), "key": str(identity.key_path),
                          "spki_sha256": identity.spki_sha256.hex()}))
        """
        let fields = try runPython(program, [folder.path])
        return Identity(certificatePath: fields["cert"]!, keyPath: fields["key"]!,
                        spkiSHA256: Data(hex: fields["spki_sha256"]!))
    }

    static func certificateDER(atPath path: String) throws -> [UInt8] {
        Array(try run([openssl, "x509", "-in", path, "-outform", "DER"]))
    }
}

extension Data {
    init(hex: String) {
        precondition(hex.count % 2 == 0, "odd-length hex \(hex)")
        var bytes: [UInt8] = []
        var index = hex.startIndex
        while index < hex.endIndex {
            let next = hex.index(index, offsetBy: 2)
            bytes.append(UInt8(hex[index..<next], radix: 16)!)
            index = next
        }
        self.init(bytes)
    }
}
