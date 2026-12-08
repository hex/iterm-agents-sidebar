// ABOUTME: The phone's side of one terminal's WebSocket, apart from its connection: the upgrade it asks for, how it
// ABOUTME: reads the Mac's answer and frames, the masked frames it sends, and the end it leaves for the view.
import Crypto
import Foundation

/// A terminal's size in character cells.
struct TerminalSize: Equatable {
    let columns: Int
    let rows: Int
}

/// What the connection under a terminal does next, in order.
public enum TerminalStep: Equatable, Sendable {
    /// Bytes to write to the connection.
    case send(Data)
    /// Output from the pane, for the terminal to draw.
    case show([UInt8])
    /// The terminal is over: the connection closes once the sends before this are written.
    case end(TerminalEnd)
}

public struct TerminalConversation {
    public enum State: Equatable, Sendable {
        case upgrading
        case open
        case ended
    }

    /// The most of an answer's head the phone holds before it gives up on it.
    static let headLimit = 16384
    /// The longest refusal body the phone reads; the gateway's are a few dozen bytes of JSON.
    static let refusalLimit = 65536
    /// The most one frame carries either way, the gateway's `LIVE_FRAME_LIMIT`.
    static let frameLimit = 65536

    public private(set) var state: State = .upgrading
    private let id: TerminalID
    private let key: String
    private let mask: () -> [UInt8]
    private var pending = Data()
    /// The size the view last asked for, and the size the Mac was last sent.
    private var wanted: TerminalSize?
    private var sent: TerminalSize?

    /// `key` is the upgrade's 16 random bytes and `mask` gives each frame's 4 random bytes (RFC 6455 §4.1, §5.3).
    public init(id: TerminalID, key: [UInt8], mask: @escaping () -> [UInt8]) {
        precondition(key.count == 16, "a WebSocket key is 16 bytes, not \(key.count)")
        self.id = id
        self.key = Data(key).base64EncodedString()
        self.mask = mask
    }

    /// `GET /term/<id>/ws` asking to switch to a WebSocket (RFC 6455 §4.1).
    public func upgradeRequest(to candidate: MacCandidate, port: UInt16) -> Data {
        Data(("GET /term/\(id.text)/ws HTTP/1.1\r\nHost: \(candidate.host):\(port)\r\nUpgrade: websocket\r\n"
              + "Connection: Upgrade\r\nSec-WebSocket-Key: \(key)\r\nSec-WebSocket-Version: 13\r\n\r\n").utf8)
    }

    /// What to do with bytes the connection read.
    public mutating func received(_ bytes: Data) -> [TerminalStep] {
        guard state != .ended else { return [] }
        pending.append(bytes)
        if state == .upgrading {
            switch readAnswer() {
            case .waiting:
                return []
            case let .refused(end):
                state = .ended
                return [.end(end)]
            case .switched:
                state = .open
                return sendWantedSize() + readFrames()
            }
        }
        return readFrames()
    }

    /// The view's size in cells, sent as `{"resize": [cols, rows]}` once the socket is open and whenever it changes.
    /// The Mac closes on a size outside 20 to 500 columns by 5 to 200 rows, so the size asked stays inside them; a
    /// view not laid out yet, with no cells, asks for nothing.
    public mutating func fit(columns: Int, rows: Int) -> [TerminalStep] {
        guard columns > 0, rows > 0, state != .ended else { return [] }
        wanted = TerminalSize(columns: min(max(columns, 20), 500), rows: min(max(rows, 5), 200))
        return sendWantedSize()
    }

    /// What the owner typed, in binary frames of at most 64 KiB each, in order. A terminal that is not open takes
    /// nothing: its view has the key bar and Send off then, and shows why.
    public mutating func type(_ bytes: [UInt8]) -> [TerminalStep] {
        guard state == .open else { return [] }
        return stride(from: 0, to: bytes.count, by: Self.frameLimit).map { start in
            .send(frame(0x2, Array(bytes[start..<min(start + Self.frameLimit, bytes.count)])))
        }
    }

    /// The owner left the view or the app left the foreground: an open terminal is closed with 1000 at once, so the
    /// Mac's window returns to full width and the terminal's place frees now.
    public mutating func leave() -> [TerminalStep] {
        defer {
            state = .ended
            pending.removeAll()
        }
        return state == .open ? [.send(frame(0x8, [0x03, 0xe8]))] : []
    }

    private mutating func sendWantedSize() -> [TerminalStep] {
        guard state == .open, let wanted, wanted != sent else { return [] }
        sent = wanted
        return [.send(frame(0x1, Array(#"{"resize":[\#(wanted.columns),\#(wanted.rows)]}"#.utf8)))]
    }

    /// What the view shows when the connection ended under the conversation.
    public mutating func connectionEnded() -> [TerminalStep] {
        switch state {
        case .ended:
            return []
        case .upgrading:
            state = .ended
            if pending.isEmpty {
                return [.end(.unanswered("the Mac closed the connection before it answered the socket"))]
            }
            return [.end(.unreadableUpgrade("the connection closed \(pending.count) bytes into its answer"))]
        case .open:
            state = .ended
            return [.end(.dropped)]
        }
    }

    private enum Answer {
        case waiting
        case switched
        case refused(TerminalEnd)
    }

    /// The upgrade's answer once it has all come: a 101 whose accept matches the key, or a refusal read whole by its
    /// length. Bytes past a 101's head are the Mac's first frames and stay pending.
    private mutating func readAnswer() -> Answer {
        guard let boundary = pending.range(of: Data([13, 10, 13, 10])) else {
            guard pending.count <= Self.headLimit else {
                return .refused(.unreadableUpgrade("its head runs past \(Self.headLimit) bytes"))
            }
            return .waiting
        }
        let lines = String(decoding: pending[..<boundary.lowerBound], as: UTF8.self).components(separatedBy: "\r\n")
        let fields = lines.dropFirst().reduce(into: [String: String]()) { fields, line in
            guard let colon = line.firstIndex(of: ":") else { return }
            fields[line[..<colon].lowercased()] = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces)
        }
        if lines[0].hasPrefix("HTTP/1.1 101 ") {
            guard let accept = fields["sec-websocket-accept"] else {
                return .refused(.unreadableUpgrade("it switched protocols with no Sec-WebSocket-Accept"))
            }
            guard accept == expectedAccept else {
                return .refused(.unreadableUpgrade("its Sec-WebSocket-Accept does not match the key sent"))
            }
            if let unread = notThisWebSocket(fields) { return .refused(.unreadableUpgrade(unread)) }
            pending.removeSubrange(..<boundary.upperBound)
            return .switched
        }
        if let length = fields["content-length"].flatMap({ Int($0) }) {
            guard length <= Self.refusalLimit else {
                return .refused(.unreadableUpgrade("its body of \(length) bytes is longer than a refusal runs"))
            }
            guard pending.count >= boundary.upperBound + length else { return .waiting }
            pending = pending.prefix(boundary.upperBound + length)
        }
        return .refused(readRefusal(pending))
    }

    /// Why a 101 whose accept matches still opens no WebSocket of the app's (RFC 6455 §4.1): it must say websocket in
    /// Upgrade and Upgrade in Connection, a list, each in any case, and turn on no extension, as the app asks for none.
    private func notThisWebSocket(_ fields: [String: String]) -> String? {
        guard let upgrade = fields["upgrade"] else { return "it switched protocols with no Upgrade" }
        guard upgrade.lowercased() == "websocket" else { return "it switched to \(echoed(upgrade)), not to a WebSocket" }
        guard let connection = fields["connection"] else { return "it switched protocols with no Connection" }
        let options = connection.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces).lowercased() }
        guard options.contains("upgrade") else { return "its Connection says \(echoed(connection)), not Upgrade" }
        if let extensions = fields["sec-websocket-extensions"] {
            return "it turned on an extension the app did not ask for, \(echoed(extensions))"
        }
        return nil
    }

    private var expectedAccept: String {
        let digest = Insecure.SHA1.hash(data: Data((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").utf8))
        return Data(digest).base64EncodedString()
    }

    private func readRefusal(_ answer: Data) -> TerminalEnd {
        let reply: HTTPReply
        do {
            reply = try HTTPReply.parse(answer)
        } catch {
            return .unreadableUpgrade(error.panelNotice)
        }
        guard let fields = (try? JSONSerialization.jsonObject(with: reply.body)) as? [String: Any],
              let reason = fields["error"] as? String else {
            return .unreadableUpgrade("its HTTP \(reply.status) carries no error")
        }
        guard let refusal = TerminalRefusal(status: reply.status, reason: reason) else {
            return .unreadableUpgrade("the Mac answered HTTP \(reply.status), \(echoed(reason))")
        }
        return .refused(refusal)
    }

    /// Every whole frame pending, in order: output to show, a ping to answer, or a close or a frame the socket never
    /// carries, which ends the terminal and leaves the rest unread.
    private mutating func readFrames() -> [TerminalStep] {
        var steps: [TerminalStep] = []
        while true {
            switch nextFrame() {
            case .partial:
                return steps
            case let .unreadable(which):
                state = .ended
                pending.removeAll()
                return steps + [.send(frame(0x8, [0x03, 0xea])), .end(.unreadableMessage(which))]
            case let .whole(opcode, payload):
                switch opcode {
                case 0x2 where payload.isEmpty, 0xa:
                    break
                case 0x2:
                    steps.append(.show(payload))
                case 0x9:
                    steps.append(.send(frame(0xa, payload)))
                case 0x8:
                    state = .ended
                    pending.removeAll()
                    guard payload.count >= 2 else { return steps + [.send(frame(0x8, [])), .end(.closed(1005, ""))] }
                    let code = Int(payload[0]) << 8 | Int(payload[1])
                    let reason = String(decoding: payload.dropFirst(2), as: UTF8.self)
                    return steps + [.send(frame(0x8, Array(payload.prefix(2)))), .end(TerminalEnd(close: code, reason: reason))]
                default:
                    preconditionFailure("nextFrame passed a frame of opcode \(opcode)")
                }
            }
        }
    }

    private enum Frame {
        case partial
        case whole(opcode: UInt8, payload: [UInt8])
        case unreadable(String)
    }

    /// The first frame pending, judged from its head before its payload has come.
    private mutating func nextFrame() -> Frame {
        let head = [UInt8](pending.prefix(10))
        guard head.count >= 2 else { return .partial }
        guard head[0] & 0x70 == 0 else { return .unreadable("a frame with reserved bits set") }
        let opcode = head[0] & 0x0f
        switch opcode {
        case 0x1: return .unreadable("a text message")
        case 0x0: return .unreadable("a fragment")
        case 0x2, 0x8, 0x9, 0xa: break
        default: return .unreadable("a frame of opcode \(opcode)")
        }
        guard head[0] & 0x80 != 0 else { return .unreadable("a fragment") }
        guard head[1] & 0x80 == 0 else { return .unreadable("a masked frame") }
        var length = UInt64(head[1] & 0x7f)
        var headLength = 2
        if length == 126 {
            guard head.count >= 4 else { return .partial }
            length = UInt64(head[2]) << 8 | UInt64(head[3])
            headLength = 4
        } else if length == 127 {
            guard head.count >= 10 else { return .partial }
            length = head[2..<10].reduce(0) { $0 << 8 | UInt64($1) }
            headLength = 10
        }
        guard opcode < 0x8 || length <= 125 else { return .unreadable("a control frame over 125 bytes") }
        guard length <= UInt64(Self.frameLimit) else { return .unreadable("a frame of \(length) bytes, over 64 KiB") }
        let end = headLength + Int(length)
        guard pending.count >= end else { return .partial }
        let payload = [UInt8](pending.prefix(end).dropFirst(headLength))
        pending.removeFirst(end)
        return .whole(opcode: opcode, payload: payload)
    }

    /// A frame from the phone: whole, and masked with a fresh mask as every client frame is (RFC 6455 §5.3).
    private func frame(_ opcode: UInt8, _ payload: [UInt8]) -> Data {
        let key = mask()
        precondition(key.count == 4, "a frame's mask is 4 bytes, not \(key.count)")
        var bytes: [UInt8] = [0x80 | opcode]
        switch payload.count {
        case ..<126:
            bytes.append(0x80 | UInt8(payload.count))
        case ...0xffff:
            bytes += [0xfe, UInt8(payload.count >> 8), UInt8(payload.count & 0xff)]
        default:
            bytes.append(0xff)
            bytes += (0..<8).reversed().map { UInt8(truncatingIfNeeded: UInt64(payload.count) >> ($0 * 8)) }
        }
        bytes += key
        bytes += payload.enumerated().map { $1 ^ key[$0 % 4] }
        return Data(bytes)
    }
}
