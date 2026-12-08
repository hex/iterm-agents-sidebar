// ABOUTME: The /term/<id>/ws wire format of spec decision 8: binary terminal bytes both ways, a resize text frame up.
// ABOUTME: Sizes outside 20-500 columns and 5-200 rows cannot be built, so the app never sends one the Mac closes on.
import Foundation

/// A terminal size the Mac accepts in a resize message.
public struct TerminalSize: Equatable, Sendable {
    public static let columnRange = 20...500
    public static let rowRange = 5...200

    public let cols: Int
    public let rows: Int

    public enum Refusal: Error, Equatable, CustomStringConvertible {
        case columnsOutOfRange(Int)
        case rowsOutOfRange(Int)

        public var description: String {
            switch self {
            case .columnsOutOfRange(let cols): "\(cols) columns is outside \(TerminalSize.columnRange)"
            case .rowsOutOfRange(let rows): "\(rows) rows is outside \(TerminalSize.rowRange)"
            }
        }
    }

    public init(cols: Int, rows: Int) throws(Refusal) {
        guard Self.columnRange.contains(cols) else { throw .columnsOutOfRange(cols) }
        guard Self.rowRange.contains(rows) else { throw .rowsOutOfRange(rows) }
        self.cols = cols
        self.rows = rows
    }
}

/// One message the phone sends on a terminal's socket.
public enum TerminalUpMessage: Equatable, Sendable {
    /// Bytes typed, as the terminal engine encoded them.
    case input([UInt8])
    case resize(TerminalSize)

    public enum Encoded: Equatable, Sendable {
        case binary(Data)
        case text(String)
    }

    public var encoded: Encoded {
        switch self {
        case .input(let bytes): .binary(Data(bytes))
        case .resize(let size): .text("{\"resize\":[\(size.cols),\(size.rows)]}")
        }
    }
}

/// What the Mac's side of a terminal socket can do, read off one received message or close.
public enum TerminalDownEvent: Equatable, Sendable {
    /// Bytes for the terminal engine.
    case output([UInt8])
    /// The pane's attach ended: the daemon closed with 1000 and reason `exited`.
    case exited
    /// Any other close, with what the Mac said.
    case closed(code: UInt16, reason: String)
    /// The Mac sent a text message, which the wire format has none of.
    case unexpectedText(String)
    /// The connection failed before the Mac closed the socket (TLS, network, or a refused upgrade).
    case failed(String)

    public static func message(binary: Data) -> TerminalDownEvent { .output([UInt8](binary)) }

    public static func message(text: String) -> TerminalDownEvent { .unexpectedText(text) }

    public static func close(code: UInt16, reason: Data?) -> TerminalDownEvent {
        let text = reason.flatMap { String(data: $0, encoding: .utf8) } ?? ""
        if code == 1000 && text == "exited" { return .exited }
        return .closed(code: code, reason: text)
    }
}
