// ABOUTME: The keys the app's key bar and a hardware keyboard send, and the bytes xterm documents for each.
// ABOUTME: The expectations come from xterm's ctlseqs (PC-style function keys, cursor keys in both DECCKM modes).

public enum BenchKey: String, CaseIterable, Sendable {
    case escape, ctrlC, tab, shiftTab, enter, up, down, left, right

    /// The bytes an xterm-compatible terminal sends for the key, with cursor keys in normal (DECCKM reset) or
    /// application (DECCKM set) mode. Source: XTerm Control Sequences, "PC-Style Function Keys" and
    /// "Cursor keys"; Shift-Tab is CSI Z (CBT), Enter is CR, Ctrl-C is ETX.
    public func xtermBytes(applicationCursor: Bool) -> [UInt8] {
        let cursorIntroducer: [UInt8] = applicationCursor ? [0x1b, 0x4f] : [0x1b, 0x5b]
        switch self {
        case .escape: return [0x1b]
        case .ctrlC: return [0x03]
        case .tab: return [0x09]
        case .shiftTab: return [0x1b, 0x5b, 0x5a]
        case .enter: return [0x0d]
        case .up: return cursorIntroducer + [0x41]
        case .down: return cursorIntroducer + [0x42]
        case .right: return cursorIntroducer + [0x43]
        case .left: return cursorIntroducer + [0x44]
        }
    }
}

public func hex(_ bytes: some Sequence<UInt8>) -> String {
    bytes.map { byte in
        let digits = String(byte, radix: 16)
        return digits.count == 1 ? "0" + digits : digits
    }.joined(separator: " ")
}
