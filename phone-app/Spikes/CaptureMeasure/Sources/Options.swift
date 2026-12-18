// ABOUTME: The command line: a mode, then --name value pairs and bare flags, each checked against the mode's own list.
// ABOUTME: Parses sizes, rects and numbers once at this boundary and refuses anything malformed with the offending text.
import CoreGraphics
import Foundation

enum Mode: String, CaseIterable {
    case windows, capture, encode, contentCost = "content-cost", grantWatch = "grant-watch"
    case encodeSynthetic = "encode-synthetic", peer

    /// Modes that call ScreenCaptureKit, and so must find the grant before their first call: an SCShareableContent
    /// read without it is how macOS comes to ask the owner, and this helper never asks.
    var needsGrant: Bool {
        switch self {
        case .windows, .capture, .encode, .contentCost: return true
        case .grantWatch, .encodeSynthetic, .peer: return false
        }
    }

    /// Modes that build a window's SCContentFilter, which asks SkyLight about displays and aborts unless this process
    /// has a window server connection. windows and content-cost only read SCShareableContent (windows CGDisplayBounds
    /// too), and live windows reads succeeded with no such connection.
    var buildsContentFilter: Bool {
        switch self {
        case .capture, .encode: return true
        case .windows, .contentCost, .grantWatch, .encodeSynthetic, .peer: return false
        }
    }

    var options: Set<String> {
        switch self {
        case .windows: return ["out", "every", "seconds"]
        case .capture: return ["out", "window", "frame", "marker", "seconds", "fps", "rect", "watch-onscreen", "pause-at", "resume-at"]
        case .encode:
            return ["out", "window", "frame", "marker", "seconds", "fps", "rect", "box", "stream", "scaler", "keyframe-seconds", "bitrate", "dirty-filter",
                    "dirty-area", "watch-onscreen"]
        case .contentCost: return ["out", "seconds"]
        case .grantWatch: return ["out", "seconds"]
        case .encodeSynthetic: return ["out", "seconds", "fps", "rect", "box", "stream", "keyframe-seconds", "bitrate", "source", "still-after"]
        case .peer: return ["out", "socket"]
        }
    }
}

let flags: Set<String> = ["watch-onscreen"]

let usage = """
usage: CaptureMeasure <mode> --out <results.jsonl> [options]; run it through run.sh, which launches it with open
  and names --out in the spike's results folder; --stream is a bare name, written beside --out
  windows          [--every <s> --seconds <n>]   iTerm2's SCWindows and the displays, once or every s seconds
  capture          --window <id> --frame x,y,w,h --marker <text> --seconds <n> [--fps 30] [--rect x,y,w,h] [--watch-onscreen]
                   [--pause-at <s> --resume-at <s>: stopCapture, then startCapture on the same stream, as decision 13 pauses]
  encode           --window <id> --frame x,y,w,h --marker <text> --seconds <n> --box w,h --stream <name> [--fps 30] [--rect x,y,w,h]
                   [--scaler sck|helper] [--keyframe-seconds 2] [--bitrate 342000] [--dirty-filter on|off]
                   [--dirty-area x,y,w,h in the frame's pixels; the pane's crop by default] [--watch-onscreen]
  content-cost     --seconds <n>                 times an SCShareableContent read once a second
  grant-watch      --seconds <n>                 reads the Screen Recording grant once a second, never asking for it
  encode-synthetic --seconds <n> --source w,h --box w,h --stream <name> [--fps 30] [--rect x,y,w,h] [--still-after <s>]
                   [--keyframe-seconds 2] [--bitrate 342000]   drawn frames, no capture
  peer             --socket <path>               connects to a Unix socket and names the process at the other end
The first four need the Screen Recording grant and refuse without it. capture and encode take only the one iTerm2
window whose title holds --marker, and refuse it unless it is --window and still at --frame: --window is the id the
owner confirmed once (pick_window.py new), --frame its frame read just before (pick_window.py frame).
"""

struct Options {
    let mode: Mode
    private let values: [String: String]
    private let present: Set<String>

    init(_ arguments: [String]) throws {
        guard let first = arguments.first, let mode = Mode(rawValue: first) else {
            throw UsageError("no mode named; the modes are \(Mode.allCases.map(\.rawValue).joined(separator: ", "))")
        }
        self.mode = mode
        var values: [String: String] = [:]
        var present: Set<String> = []
        var rest = arguments.dropFirst()
        while let word = rest.popFirst() {
            guard word.hasPrefix("--") else { throw UsageError("unexpected argument '\(word)'") }
            let name = String(word.dropFirst(2))
            guard mode.options.contains(name) else { throw UsageError("\(mode.rawValue) takes no --\(name)") }
            guard !present.contains(name) else { throw UsageError("--\(name) given twice") }
            present.insert(name)
            if flags.contains(name) { continue }
            guard let value = rest.popFirst() else { throw UsageError("--\(name) needs a value") }
            values[name] = value
        }
        self.values = values
        self.present = present
    }

    func flag(_ name: String) -> Bool { present.contains(name) }

    func string(_ name: String) throws -> String {
        guard let value = values[name] else { throw UsageError("\(mode.rawValue) needs --\(name)") }
        return value
    }

    func optionalString(_ name: String) -> String? { values[name] }

    /// A stream's path without its extension: a bare name, written beside the results file, so every output of a run
    /// lands in the folder run.sh gave the results file.
    func streamPath() throws -> String {
        let name = try string("stream")
        guard !name.isEmpty, !name.contains("/"), name != ".", name != ".." else {
            throw UsageError("--stream must be a bare name, written beside the results file, not '\(name)'")
        }
        return (try path("out") as NSString).deletingLastPathComponent + "/" + name
    }

    /// A file path, absolute: LaunchServices starts the helper in /, so a relative path would land there.
    func path(_ name: String) throws -> String {
        let text = try string(name)
        guard text.hasPrefix("/") else { throw UsageError("--\(name) must be an absolute path, not '\(text)'") }
        return text
    }

    func number(_ name: String, default fallback: Double? = nil, above floor: Double = 0) throws -> Double {
        guard let text = values[name] else {
            if let fallback { return fallback }
            throw UsageError("\(mode.rawValue) needs --\(name)")
        }
        guard let value = Double(text), value.isFinite, value > floor else {
            throw UsageError("--\(name) must be a number above \(floor), not '\(text)'")
        }
        return value
    }

    func integer(_ name: String, default fallback: Int? = nil) throws -> Int {
        guard let text = values[name] else {
            if let fallback { return fallback }
            throw UsageError("\(mode.rawValue) needs --\(name)")
        }
        guard let value = Int(text), value > 0 else { throw UsageError("--\(name) must be a whole number above 0, not '\(text)'") }
        return value
    }

    /// A rect in points, x,y,w,h, with a positive width and height.
    func rect(_ name: String) throws -> CGRect? {
        guard let text = values[name] else { return nil }
        let parts = text.split(separator: ",", omittingEmptySubsequences: false).map { Double($0) }
        guard parts.count == 4, parts.allSatisfy({ $0 != nil && $0!.isFinite }), parts[2]! > 0, parts[3]! > 0 else {
            throw UsageError("--\(name) must be x,y,w,h with w and h above 0, not '\(text)'")
        }
        return CGRect(x: parts[0]!, y: parts[1]!, width: parts[2]!, height: parts[3]!)
    }

    /// A size in pixels, w,h, each side within the range given.
    func size(_ name: String, within range: ClosedRange<Int>) throws -> PixelSize {
        let text = try string(name)
        let parts = text.split(separator: ",", omittingEmptySubsequences: false).map { Int($0) }
        guard parts.count == 2, let width = parts[0], let height = parts[1], range.contains(width), range.contains(height) else {
            throw UsageError("--\(name) must be w,h, each a whole number from \(range.lowerBound) to \(range.upperBound), not '\(text)'")
        }
        return PixelSize(width: width, height: height)
    }
}
