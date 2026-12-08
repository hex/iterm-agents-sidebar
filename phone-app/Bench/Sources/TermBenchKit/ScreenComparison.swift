// ABOUTME: Compares an engine's screen text with tmux's rendering of the same recorded bytes.
// ABOUTME: Rows are compared exactly after trimming trailing blanks, which capture-pane already does.

/// One screen row as capture-pane prints it: a never-written cell (NUL in SwiftTerm's text) reads as a blank,
/// and trailing blanks are trimmed.
public func screenRowText(_ raw: String) -> String {
    let blanked = raw.replacingOccurrences(of: "\u{0}", with: " ")
    return String(blanked.reversed().drop(while: { $0 == " " }).reversed())
}

public struct ScreenComparison: Equatable, Sendable, Codable {
    public struct Difference: Equatable, Sendable, Codable {
        public let row: Int
        public let expected: String
        public let actual: String
    }

    public let rows: Int
    public let differences: [Difference]

    public var matches: Bool { differences.isEmpty }

    public init(expected: [String], actual: [String]) {
        let count = max(expected.count, actual.count)
        rows = count
        differences = (0..<count).compactMap { row in
            let want = row < expected.count ? screenRowText(expected[row]) : ""
            let got = row < actual.count ? screenRowText(actual[row]) : ""
            return want == got ? nil : Difference(row: row, expected: want, actual: got)
        }
    }}
