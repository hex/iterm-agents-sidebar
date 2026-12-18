// ABOUTME: A phone terminal's WebSocket to /term/<id>/ws, over a TLS connection the caller configures.
// ABOUTME: Sends input and resize messages, hands over output bytes, and reports how the socket ended.
import Foundation
import Network

/// The terminal id `POST /term` answered with: 128 bits the Mac encodes; only URL-path-safe characters pass.
public struct TerminalID: Equatable, Sendable {
    public let text: String

    public init?(_ text: String) {
        let allowed = Set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
        guard (16...64).contains(text.count), text.allSatisfy(allowed.contains) else { return nil }
        self.text = text
    }
}

/// One terminal socket. Every callback and all state live on one serial queue.
public final class TerminalSocket: @unchecked Sendable {
    private let queue = DispatchQueue(label: "termbench.terminal-socket")
    private let connection: NWConnection
    private let onEvent: @Sendable (TerminalDownEvent) -> Void
    private var ended = false

    /// `configureTLS` sets what the app's panel connection sets: TLS 1.3 only, the Mac's key pin in the verify
    /// block, and the phone's identity. The bench has no pairing of its own, so a live run takes the app's.
    public init(host: String, port: UInt16, terminal: TerminalID,
                configureTLS: (NWProtocolTLS.Options) -> Void,
                onEvent: @escaping @Sendable (TerminalDownEvent) -> Void) throws {
        let text = "wss://\(host):\(port)/term/\(terminal.text)/ws"
        guard let url = URL(string: text) else { throw URLError(.badURL) }
        let tls = NWProtocolTLS.Options()
        configureTLS(tls)
        let parameters = NWParameters(tls: tls)
        let webSocket = NWProtocolWebSocket.Options()
        webSocket.autoReplyPing = true
        parameters.defaultProtocolStack.applicationProtocols.insert(webSocket, at: 0)
        connection = NWConnection(to: .url(url), using: parameters)
        self.onEvent = onEvent
    }

    public func start() {
        connection.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            if case .failed(let error) = state { self.end(.failed("\(error)")) }
        }
        connection.start(queue: queue)
        receive()
    }

    public func send(_ message: TerminalUpMessage) {
        let (content, opcode): (Data, NWProtocolWebSocket.Opcode) = switch message.encoded {
        case .binary(let data): (data, .binary)
        case .text(let text): (Data(text.utf8), .text)
        }
        let metadata = NWProtocolWebSocket.Metadata(opcode: opcode)
        let context = NWConnection.ContentContext(identifier: "terminal", metadata: [metadata])
        connection.send(content: content, contentContext: context, isComplete: true,
                        completion: .contentProcessed { [weak self] error in
            guard let error, let self else { return }
            self.queue.async { self.end(.failed("send: \(error)")) }
        })
    }

    /// Leaves the terminal: a normal close, which ends the attach on the Mac.
    public func close() {
        queue.async { [self] in
            guard !ended else { return }
            let metadata = NWProtocolWebSocket.Metadata(opcode: .close)
            metadata.closeCode = .protocolCode(.normalClosure)
            let context = NWConnection.ContentContext(identifier: "close", metadata: [metadata])
            connection.send(content: nil, contentContext: context, isComplete: true,
                            completion: .contentProcessed { [weak self] _ in self?.connection.cancel() })
            ended = true
        }
    }

    private func receive() {
        connection.receiveMessage { [weak self] content, context, _, error in
            guard let self else { return }
            if let error { self.end(.failed("receive: \(error)")); return }
            guard let metadata = context?.protocolMetadata(definition: NWProtocolWebSocket.definition)
                    as? NWProtocolWebSocket.Metadata else {
                self.end(.failed("a message without WebSocket metadata"))
                return
            }
            switch metadata.opcode {
            case .binary:
                self.onEvent(.message(binary: content ?? Data()))
            case .text:
                self.onEvent(.message(text: String(decoding: content ?? Data(), as: UTF8.self)))
            case .close:
                self.end(.close(code: Self.number(of: metadata.closeCode), reason: content))
                return
            default:
                break
            }
            self.receive()
        }
    }

    private func end(_ event: TerminalDownEvent) {
        guard !ended else { return }
        ended = true
        onEvent(event)
        connection.cancel()
    }

    private static func number(of code: NWProtocolWebSocket.CloseCode) -> UInt16 {
        switch code {
        case .protocolCode(let defined): defined.rawValue
        case .applicationCode(let value): value
        case .privateCode(let value): value
        @unknown default: preconditionFailure("a WebSocket close code Network.framework added: \(code)")
        }
    }
}
