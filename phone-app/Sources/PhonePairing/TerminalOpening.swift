// ABOUTME: Opens a terminal on a row's pane with POST /term, and reads the Mac's answer: the terminal's id, or the end the
// ABOUTME: view shows for each refusal the authorization matrix gives, an answer it cannot read, or no answer.
import Foundation

/// The id `POST /term` answered with, which names the terminal's socket, `/term/<id>/ws`: 22 characters of base64url,
/// what the gateway's `secrets.token_urlsafe(16)` makes and the only ids its `TERM_SOCKET_PATH` routes, so it never
/// leaves its path.
public struct TerminalID: Equatable, Sendable {
    public let text: String

    public init?(_ text: String) {
        let alphabet = Set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_".utf8)
        guard text.utf8.count == 22, text.utf8.allSatisfy(alphabet.contains) else { return nil }
        self.text = text
    }
}

/// How an open ended: the terminal's id, for its socket, or why there is no terminal.
public enum TerminalOpened: Equatable, Sendable {
    case opened(TerminalID)
    case ended(TerminalEnd)
}

public enum TerminalOpening {
    /// `POST /term` with `{"pane": "%<n>"}` and nothing else, the body the gateway takes (authorization matrix).
    public static func request(_ pane: PanelPane, to candidate: MacCandidate, port: UInt16) -> Data {
        let body = #"{"pane":"\#(pane.id)"}"#
        let head = "POST /term HTTP/1.1\r\nHost: \(candidate.host):\(port)\r\nContent-Type: application/json\r\n"
            + "Content-Length: \(body.utf8.count)\r\nConnection: close\r\n\r\n"
        return Data((head + body).utf8)
    }

    /// The Mac's answer: 200 with `{"id": …}`, or a refusal by its status and `{"error": …}`; anything else is an
    /// answer the app cannot read, which may have made a terminal.
    public static func read(_ reply: HTTPReply) -> TerminalOpened {
        guard let fields = (try? JSONSerialization.jsonObject(with: reply.body)) as? [String: Any] else {
            return .ended(.unanswered("the Mac's answer, HTTP \(reply.status), is not a JSON object."))
        }
        if reply.status == 200 {
            guard let text = fields["id"] as? String else {
                return .ended(.unanswered("the Mac's answer carries no terminal id."))
            }
            guard let id = TerminalID(text) else {
                return .ended(.unanswered("the Mac's answer names the terminal \(echoed(text)), which is not a terminal id."))
            }
            return .opened(id)
        }
        return .ended(TerminalEnd(refusal: reply.status, fields: fields))
    }
}
