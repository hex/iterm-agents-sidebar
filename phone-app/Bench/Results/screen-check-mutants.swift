// ABOUTME: How sensitive the screen check is: feeds SwiftTermCore each recording up to each mark with cursor-forward
// ABOUTME: sequences removed, and writes the rows that then differ from tmux's to the file $MUTANT_OUT names.
import Foundation
import Testing
@testable import TermBenchKit

private let recordingsDirectory = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .appendingPathComponent("../../Recordings").standardized

/// The stream without each ESC [ <digits> C whose digits `drops` accepts, and the digits of every one it removed
/// ("" for a bare ESC [ C).
private func removingCursorForwards(_ bytes: ArraySlice<UInt8>, where drops: (String) -> Bool)
    -> (kept: [UInt8], removed: [String])
{
    var kept: [UInt8] = []
    var removed: [String] = []
    var index = bytes.startIndex
    while index < bytes.endIndex {
        if bytes[index] == 0x1b, index + 1 < bytes.endIndex, bytes[index + 1] == 0x5b {
            var end = index + 2
            while end < bytes.endIndex, (0x30...0x39).contains(bytes[end]) { end += 1 }
            if end < bytes.endIndex, bytes[end] == 0x43 {
                let digits = String(decoding: bytes[(index + 2)..<end], as: UTF8.self)
                if drops(digits) {
                    removed.append(digits)
                    index = end + 1
                    continue
                }
            }
        }
        kept.append(bytes[index])
        index += 1
    }
    return (kept, removed)
}

/// The printable text right after offset `start`, up to the next escape or 24 bytes.
private func textAfter(_ bytes: ArraySlice<UInt8>, _ start: Int) -> String {
    var end = start
    while end < bytes.endIndex, end - start < 24, bytes[end] != 0x1b { end += 1 }
    return String(decoding: bytes[start..<end], as: UTF8.self)
}

@Test func screenCheckMutants() throws {
    guard let path = ProcessInfo.processInfo.environment["MUTANT_OUT"] else {
        preconditionFailure("set MUTANT_OUT to the file the mutants' output goes to")
    }
    let variants: [(name: String, drops: (String) -> Bool)] = [
        ("original", { _ in false }),
        ("no ESC[C", { $0.isEmpty }),
        ("no ESC[<digits>C", { _ in true }),
    ]
    var lines: [String] = []
    for name in ["claude", "codex", "shell"] {
        let recording = try Recording.load(name, from: recordingsDirectory)
        for mark in recording.marks {
            let stream = recording.bytes[0..<mark.offset]
            let all = removingCursorForwards(stream) { _ in true }.removed
            let byDigits = Dictionary(grouping: all, by: { $0 }).mapValues(\.count)
                .sorted { $0.key.count != $1.key.count ? $0.key.count < $1.key.count : $0.key < $1.key }
                .map { "ESC[\($0.key)C x\($0.value)" }
            lines.append("\(name) \(mark.name): \(all.count) cursor-forwards: \(byDigits.joined(separator: ", "))")
            var bareRemovalMatches = false
            for variant in variants {
                let (kept, removed) = removingCursorForwards(stream, where: variant.drops)
                let core = SwiftTermCore(cols: recording.cols, rows: recording.rows, scrollbackLines: 500)
                core.write(kept[...])
                let comparison = ScreenComparison(expected: mark.screen,
                                                  actual: Array(core.screenRows().prefix(recording.rows - 1)))
                let removedBytes = stream.count - kept.count
                lines.append("  \(variant.name): dropped \(removed.count) sequences, \(removedBytes) bytes; "
                             + "\(comparison.differences.count) rows differ")
                for difference in comparison.differences {
                    lines.append("    row \(difference.row) want \"\(difference.expected)\" got \"\(difference.actual)\"")
                }
                if variant.name == "no ESC[C" { bareRemovalMatches = comparison.matches }
            }
            // Where removing the bare ones changes nothing, the longer ones are what the screen still depends on.
            if bareRemovalMatches {
                var index = stream.startIndex
                while index + 2 < stream.endIndex {
                    if stream[index] == 0x1b, stream[index + 1] == 0x5b {
                        var end = index + 2
                        while end < stream.endIndex, (0x30...0x39).contains(stream[end]) { end += 1 }
                        if end < stream.endIndex, stream[end] == 0x43, end > index + 2 {
                            let digits = String(decoding: stream[(index + 2)..<end], as: UTF8.self)
                            lines.append("    at \(index): ESC[\(digits)C then \"\(textAfter(stream, end + 1))\"")
                        }
                    }
                    index += 1
                }
            }
        }
    }
    try (lines.joined(separator: "\n") + "\n").write(toFile: path, atomically: true, encoding: .utf8)
}
