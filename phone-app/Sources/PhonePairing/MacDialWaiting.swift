// ABOUTME: What a dial does when Network.framework reports .waiting: wait on to its limit through what may clear, as
// ABOUTME: the Local Network prompt or a name not yet resolved, and end at once on what will not, as a refused port.

/// The verdict on a dial that Network.framework reports `.waiting` (decision 18): before the handshake a dial waits
/// through a path that may still open, up to MacDial's limit, and ends at once on what will not change by waiting.
public enum MacDialWaiting: Equatable, Sendable {
    /// Wait on: MacDial's limit ends the dial if nothing changes.
    case waitOn
    /// End the dial now, for this reason.
    case end(Ending)

    public enum Ending: Equatable, Sendable {
        /// iOS refuses the app the local network (`unsatisfiedReason == .localNetworkDenied`).
        case localNetworkDenied
        /// Nothing listens on the port there.
        case refused
        /// The address answered with a key other than the Mac's.
        case anotherKey
        /// The Mac presented no readable leaf certificate.
        case invalidLeaf
        /// The connection had passed its handshake: a wait now is a failure, read as the error says.
        case asTheErrorReads
    }

    /// What the `.waiting` state's error reads as.
    public enum Reading: Sendable {
        case refused, anotherKey, invalidLeaf, other
    }

    public init(handshook: Bool, localNetworkDenied: Bool, reads: Reading) {
        if handshook {
            self = .end(.asTheErrorReads)
        } else if localNetworkDenied {
            self = .end(.localNetworkDenied)
        } else {
            switch reads {
            case .refused: self = .end(.refused)
            case .anotherKey: self = .end(.anotherKey)
            case .invalidLeaf: self = .end(.invalidLeaf)
            case .other: self = .waitOn
            }
        }
    }
}
