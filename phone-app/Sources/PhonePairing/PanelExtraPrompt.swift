// ABOUTME: The owner's own words for the taskmaster while they are typed, as page.html's box holds them: what a save
// ABOUTME: sends, how long that is and whether the Mac takes it.
import Foundation

public struct PanelExtraPrompt: Equatable, Sendable {
    /// The most characters the Mac keeps; it refuses a longer text whole.
    public static let longest = 2000

    /// The words as they stand in the box.
    public var typed: String

    public init(_ typed: String) { self.typed = typed }

    /// What a save sends: the Mac keeps no blank ends.
    public var words: String { typed.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// How long the words are as the Mac counts them, by code point.
    public var length: Int { words.unicodeScalars.count }

    public var isTooLong: Bool { length > Self.longest }

    /// The count under the box: "104 of 2,000".
    public var count: String { "\(Self.grouped(length)) of \(Self.grouped(Self.longest))" }

    /// How they begin, on one line, for the row that opens them: a row at a large text size wraps instead of cutting.
    public var start: String {
        let line = words.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return line.count > 100 ? "\(line.prefix(99))…" : line
    }

    /// Whether a save would change what the Mac holds, and the Mac would take it.
    public func isSavable(over saved: String) -> Bool { !isTooLong && words != saved }

    private static func grouped(_ count: Int) -> String {
        count.formatted(.number.locale(Locale(identifier: "en_US")))
    }
}
