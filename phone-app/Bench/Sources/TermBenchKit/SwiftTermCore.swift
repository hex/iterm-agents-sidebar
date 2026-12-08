// ABOUTME: SwiftTerm's terminal without a view: bytes in, replies and titles out, the screen as text.
// ABOUTME: The headless half of the SwiftTerm side, for parse-only timing and screen comparison off the main thread.
import Foundation
import SwiftTerm

public final class SwiftTermCore: TerminalDelegate {
    public private(set) var terminal: Terminal!
    public var onReply: (([UInt8]) -> Void)?
    public var onTitle: ((String) -> Void)?

    public init(cols: Int, rows: Int, scrollbackLines: Int) {
        terminal = Terminal(delegate: self, options: TerminalOptions(cols: cols, rows: rows, scrollback: scrollbackLines))
    }

    public func write(_ bytes: ArraySlice<UInt8>) {
        terminal.feed(buffer: bytes)
    }

    /// The viewport as text, one string per row, trailing blanks trimmed, as tmux's capture-pane prints it.
    public func screenRows() -> [String] {
        Self.screenRows(of: terminal)
    }

    public static func screenRows(of terminal: Terminal) -> [String] {
        (0..<terminal.rows).map { row in
            screenRowText(terminal.getLine(row: row)?.translateToString(skipNullCellsFollowingWide: true) ?? "")
        }
    }

    public func send(source: Terminal, data: ArraySlice<UInt8>) {
        onReply?(Array(data))
    }

    public func setTerminalTitle(source: Terminal, title: String) {
        onTitle?(title)
    }
}
