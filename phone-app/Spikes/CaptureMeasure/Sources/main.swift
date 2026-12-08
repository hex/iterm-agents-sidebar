// ABOUTME: The capture measuring helper: one mode a run, named on its command line, writing JSON lines to --out.
// ABOUTME: Writes only in the spike's results folder; refuses unless it is its own responsible process, before reading the grant.
import AppKit
import CoreGraphics
import Darwin
import Foundation

let noGrant = "no Screen Recording grant for this app (CGPreflightScreenCaptureAccess is false). The owner grants it in "
    + "System Settings > Privacy & Security > Screen Recording; this helper never asks for it"

let options: Options
do {
    options = try Options(Array(CommandLine.arguments.dropFirst()))
} catch {
    FileHandle.standardError.write(Data("\(error)\n\(usage)\n".utf8))
    exit(2)
}
/// The spike's results folder, which build.sh names in the app's Info.plist; empty when the build did not name one.
let resultsFolder = Bundle.main.object(forInfoDictionaryKey: "CaptureMeasureResults") as? String ?? ""
let results: Results
do {
    // Checked before anything is written: a run named outside the folder writes no line, not even its refusal.
    let out = try options.path("out")
    if let problem = resultsFileProblem(out, folder: resultsFolder) { throw UsageError(problem) }
    results = try Results(path: out)
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(2)
}

/// The process macOS holds responsible for this one, whose Screen Recording grant this one reads and captures under,
/// or nil when the system does not say. LaunchServices makes an app it launches its own responsible process. A helper
/// started from a shell is the terminal's, and stays the terminal's when that shell exits and launchd adopts it, so a
/// parent of pid 1 alone does not show the launch (check_launch.sh runs both).
func responsibleProcess() -> pid_t? {
    typealias ResponsibleFor = @convention(c) (pid_t) -> pid_t
    guard let symbol = dlsym(dlopen(nil, RTLD_NOW), "responsibility_get_pid_responsible_for_pid") else { return nil }
    return unsafeBitCast(symbol, to: ResponsibleFor.self)(getpid())
}

let responsible = responsibleProcess()
results.write("start", [
    "mode": options.mode.rawValue, "arguments": Array(CommandLine.arguments.dropFirst()), "pid": Int(getpid()),
    "parentPid": Int(getppid()), "responsiblePid": responsible.map { Int($0) } ?? NSNull(),
    "bundlePath": Bundle.main.bundlePath, "bundleID": Bundle.main.bundleIdentifier ?? NSNull(),
])
// Checked before the grant is read at all: until it passes, any grant read would be another process's.
guard let responsible else {
    finish(results, .refused("macOS does not say which process is responsible for this helper "
        + "(responsibility_get_pid_responsible_for_pid is missing), so the grant it would read could be another app's"))
}
guard responsible == getpid() else {
    finish(results, .refused("macOS holds process \(responsible) responsible for this helper, so the Screen Recording grant "
        + "it reads would be that process's; launch it with run.sh, which uses open"))
}
// CGPreflightScreenCaptureAccess only reads the grant; it never asks the owner, unlike CGRequestScreenCaptureAccess,
// which this helper never calls.
let granted = CGPreflightScreenCaptureAccess()
results.write("granted", ["granted": granted])
if options.mode.needsGrant && !granted {
    finish(results, .refused(noGrant))
}

// A window's content filter asks SkyLight about displays, which asserts unless this process has a window server
// connection; a helper with no NSApplication has none, and its first capture aborted in SLSGetDisplaysWithRect.
if options.mode.buildsContentFilter {
    NSApplication.shared.setActivationPolicy(.prohibited)
}

Task {
    let outcome: Outcome
    do {
        switch options.mode {
        case .windows: outcome = try await runWindows(options, results)
        case .contentCost: outcome = try await runContentCost(options, results)
        case .grantWatch: outcome = try await runGrantWatch(options, results)
        case .capture: outcome = try await runCapture(options, results)
        case .encode: outcome = try await runEncode(options, results)
        case .encodeSynthetic: outcome = try await runSynthetic(options, results)
        case .peer: outcome = try runPeer(options, results)
        }
    } catch let refusal as Refusal {
        outcome = .refused(refusal.why)
    } catch {
        outcome = .failed(String(describing: error))
    }
    finish(results, outcome)
}
dispatchMain()
