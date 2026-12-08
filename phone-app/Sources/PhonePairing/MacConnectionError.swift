// ABOUTME: How a connection to the Mac failed, as the app's Network.framework connection reports it, so what each
// ABOUTME: failure means for a look, a poll or a pairing request is decided where package tests hold it.
import Foundation

/// How a connection to one of the Mac's candidates failed.
public enum MacConnectionError: Error, Equatable, LocalizedError {
    case invalidPort(UInt16)
    case anotherKey
    case invalidLeaf
    case verificationMissing
    case connectionRefused
    case localNetworkDenied
    case closedBeforeReply
    case timedOut
    case responseTooLarge(Int)
    /// Network.framework failed the connection; the text is its error as Network.framework describes it.
    case network(String)
    case interruptedReply(bytes: Int, reason: String)
    case invalidLiveURL(String)
    case unexpectedLiveMessage(String)

    public var errorDescription: String? {
        switch self {
        case let .invalidPort(port): "Invalid port \(port)."
        case .anotherKey: "The address answered with a key other than this Mac's."
        case .invalidLeaf: "The Mac did not present a readable leaf certificate."
        case .verificationMissing: "The connection had no verified Mac key."
        case .connectionRefused: "The Mac refused the connection."
        case .localNetworkDenied: "Local Network access is off for Agents Sidebar."
        case .closedBeforeReply: "The Mac closed the connection before sending a reply."
        case .timedOut: "The Mac did not reply before the connection deadline."
        case let .responseTooLarge(bytes): "The Mac’s reply exceeded the limit at \(bytes) bytes."
        case let .network(error): "The connection failed: \(error)."
        case let .interruptedReply(bytes, reason): "The reply ended after \(bytes) bytes. \(reason)"
        case let .invalidLiveURL(url): "Could not construct the live URL \(url)."
        case let .unexpectedLiveMessage(detail): "Invalid live WebSocket message (\(detail))."
        }
    }

}
