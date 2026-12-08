// ABOUTME: What the terminal's composer types when the owner sends it: the whole text in one go, then Enter, its line
// ABOUTME: breaks inside a bracketed paste when tmux asked for one, so a multi-line prompt can arrive as one input.
import Foundation

public enum TerminalComposer {
    private static let pasteStart: [UInt8] = [0x1b, 0x5b, 0x32, 0x30, 0x30, 0x7e]
    private static let pasteEnd: [UInt8] = [0x1b, 0x5b, 0x32, 0x30, 0x31, 0x7e]
    private static let enter: UInt8 = 0x0d

    /// The bytes for `text` and Enter, nil for no text. A line break, LF or CR LF, is CR, as a terminal types Enter
    /// and pastes a break. With `bracketedPaste`, text that has a break goes between `ESC [ 200 ~` and
    /// `ESC [ 201 ~`. The mode is tmux's, not the pane's: tmux 3.8 sends `ESC [ ? 2004 h` to every client as it
    /// attaches and never follows the pane. It hands the brackets on to a pane that asked for bracketed paste, which
    /// takes the lines as one input that only the last Enter submits, and takes them away for a pane that did not,
    /// which reads each break as Enter (terminal_e2e.py checks both).
    public static func bytes(_ text: String, bracketedPaste: Bool) -> [UInt8]? {
        guard !text.isEmpty else { return nil }
        let lines = text.replacingOccurrences(of: "\r\n", with: "\n").split(separator: "\n", omittingEmptySubsequences: false)
        let typed = Array(lines.joined(separator: "\r").utf8)
        if bracketedPaste && lines.count > 1 {
            return pasteStart + typed + pasteEnd + [enter]
        }
        return typed + [enter]
    }
}
