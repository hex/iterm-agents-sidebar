// ABOUTME: The keys of the terminal's key bar, which iOS's keyboard lacks, and the bytes each types into the pane:
// ABOUTME: xterm's, the arrows following the cursor-key mode the pane's tmux client turned on.

/// A key of the key bar, in the bar's order.
public enum TerminalKey: CaseIterable, Sendable {
    case escape, controlC, tab, shiftTab, left, up, down, right, enter
    /// tmux's default prefix, then `n` for next-window. The app cannot read the server's prefix: a server with
    /// another one gets the two bytes typed into the pane.
    case nextWindow

    /// The bytes xterm sends for the key, from XTerm Control Sequences ("PC-Style Function Keys", "Cursor keys"):
    /// Shift-Tab is CSI Z, Enter is CR, Ctrl-C is ETX, and an arrow is CSI or, with application cursor keys
    /// (DECCKM) on, SS3, then its final byte.
    public func bytes(applicationCursor: Bool) -> [UInt8] {
        let arrow: [UInt8] = applicationCursor ? [0x1b, 0x4f] : [0x1b, 0x5b]
        return switch self {
        case .escape: [0x1b]
        case .controlC: [0x03]
        case .tab: [0x09]
        case .shiftTab: [0x1b, 0x5b, 0x5a]
        case .left: arrow + [0x44]
        case .up: arrow + [0x41]
        case .down: arrow + [0x42]
        case .right: arrow + [0x43]
        case .enter: [0x0d]
        case .nextWindow: [0x02, 0x6e]
        }
    }
}
