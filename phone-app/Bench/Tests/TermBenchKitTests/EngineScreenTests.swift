// ABOUTME: Both headless engines read a hand-written VT stream to the same exact screen, title and key bytes.
// ABOUTME: Ways the harness can fail: rows built wrong (wide cells doubled, blanks kept), titles missed, cursor mode ignored.
import Testing
@testable import TermBenchKit

private let sample: [UInt8] = Array("Hello, \u{1b}[1mworld\u{1b}[0m\r\n\u{1b}[3;5Hx a\u{4e2d}b  \u{1b}]2;mark-7\u{07}".utf8)
private let sampleRows = ["Hello, world", "", "    x a\u{4e2d}b", "", ""]

@Test func ghosttyReadsTheSampleScreen() throws {
    let core = try GhosttyCore(cols: 20, rows: 5, scrollbackLines: 500)
    var titles: [String] = []
    core.onTitle = { titles.append($0) }
    core.write(sample[...])
    #expect(core.screenRows() == sampleRows)
    #expect(titles == ["mark-7"])
}

@Test func swiftTermReadsTheSampleScreen() {
    let core = SwiftTermCore(cols: 20, rows: 5, scrollbackLines: 500)
    var titles: [String] = []
    core.onTitle = { titles.append($0) }
    core.write(sample[...])
    #expect(core.screenRows() == sampleRows)
    #expect(titles == ["mark-7"])
}

@Test func ghosttyEncodesKeysAsXtermDocuments() throws {
    let core = try GhosttyCore(cols: 20, rows: 5, scrollbackLines: 500)
    for key in BenchKey.allCases {
        #expect(hex(core.encode(key)) == hex(key.xtermBytes(applicationCursor: false)), "\(key) in normal cursor mode")
    }
    core.write(Array("\u{1b}[?1h".utf8)[...])
    for key in BenchKey.allCases {
        #expect(hex(core.encode(key)) == hex(key.xtermBytes(applicationCursor: true)), "\(key) in application cursor mode")
    }
}

@Test func comparisonNamesEachDifferingRow() {
    let comparison = ScreenComparison(expected: ["abc", "def  ", ""], actual: ["abc", "dXf", "", "extra"])
    #expect(comparison.differences == [
        .init(row: 1, expected: "def", actual: "dXf"),
        .init(row: 3, expected: "", actual: "extra"),
    ])
}
