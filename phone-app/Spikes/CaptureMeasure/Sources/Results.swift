// ABOUTME: The results file: one JSON object a line, each with its kind and the wall clock, closed by one end line.
// ABOUTME: A run that leaves no end line died before it finished; run.sh reads that as a failure.
import Foundation

final class Results {
    private let handle: FileHandle
    private let lock = NSLock()

    /// Refuses a file or a link that exists, so a run never mixes its lines with an earlier run's, nor writes through a
    /// link to a place outside the results folder.
    init(path: String) throws {
        let descriptor = open(path, O_WRONLY | O_CREAT | O_EXCL, 0o644)
        guard descriptor >= 0 else {
            let error = errno
            throw UsageError(error == EEXIST ? "results file \(path) exists; name a new one"
                : "cannot create results file \(path): \(String(cString: strerror(error)))")
        }
        handle = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
    }

    /// One line. `wall` is seconds since 1970, the clock the iTerm2 script and the CPU sampler stamp their lines with.
    func write(_ kind: String, _ fields: [String: Any] = [:]) {
        var line = fields
        line["kind"] = kind
        line["wall"] = Date().timeIntervalSince1970
        let data = try! JSONSerialization.data(withJSONObject: line, options: [.sortedKeys])
        lock.lock(); defer { lock.unlock() }
        handle.write(data)
        handle.write(Data("\n".utf8))
    }
}

/// Why `path` may not be the results file, or nil when it names a file directly in `folder`, the spike's results
/// folder, which build.sh writes into the app's Info.plist. Every output of a run goes beside the results file, so a
/// run named another place is refused before it writes anything.
func resultsFileProblem(_ path: String, folder: String) -> String? {
    guard !folder.isEmpty else { return "this build names no results folder; build it with build.sh" }
    let parent = URL(fileURLWithPath: path).standardizedFileURL.deletingLastPathComponent().resolvingSymlinksInPath().path
    let results = URL(fileURLWithPath: folder).standardizedFileURL.resolvingSymlinksInPath().path
    guard parent == results else { return "--out \(path) is not in \(folder), the spike's results folder; run.sh puts it there" }
    return nil
}

/// A run the helper will not make as asked, for a reason the owner can act on; it ends the run as `refused`.
struct Refusal: Error {
    let why: String
}

struct UsageError: Error, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}

/// How a run ended, the last line of every results file, and the process's exit code.
enum Outcome {
    case ok([String: Any])
    case refused(String)
    case failed(String)

    var exitCode: Int32 {
        switch self {
        case .ok: return 0
        case .failed: return 1
        case .refused: return 3
        }
    }
}

func finish(_ results: Results?, _ outcome: Outcome) -> Never {
    switch outcome {
    case .ok(let summary):
        results?.write("end", ["status": "ok", "summary": summary])
    case .refused(let why):
        results?.write("end", ["status": "refused", "why": why])
        FileHandle.standardError.write(Data("refused: \(why)\n".utf8))
    case .failed(let why):
        results?.write("end", ["status": "error", "why": why])
        FileHandle.standardError.write(Data("error: \(why)\n".utf8))
    }
    exit(outcome.exitCode)
}

func json(_ rect: CGRect) -> [Double] {
    [Double(rect.origin.x), Double(rect.origin.y), Double(rect.size.width), Double(rect.size.height)]
}

/// Seconds of CPU this process has used, user and system.
func processCpuSeconds() -> Double {
    var usage = rusage()
    getrusage(RUSAGE_SELF, &usage)
    return Double(usage.ru_utime.tv_sec + usage.ru_stime.tv_sec) + Double(usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1e6
}

/// A monotonic clock in seconds, for intervals; `wall` in each line is for joining files.
func monotonic() -> Double { Double(DispatchTime.now().uptimeNanoseconds) / 1e9 }
