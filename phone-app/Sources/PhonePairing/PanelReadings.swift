// ABOUTME: Interprets panel-port replies and completed handshakes without doing any networking.
public enum PanelObservation: Equatable, Sendable {
    case requestAnswered(PanelProbeOutcome)
    case responseBytes
    case closedAfterHandshake
    case networkFailure
}

/// A reading after which the panel stops trying and offers Retry and Scan again. It never drops the pairing: on a local
/// network any device in the path can forge the closes it reads (§3, TLS), so only the owner's Scan again removes it.
public enum PanelScanReason: Equatable, Sendable {
    /// Two handshakes in a row closed before any byte, or the Mac's "not paired": it no longer accepts this device.
    case notPaired

    public var message: String {
        switch self {
        case .notPaired: "This Mac no longer accepts this device."
        }
    }
}

public enum PanelReading: Equatable, Sendable {
    case paired
    case awaitingReply
    case networkFailure
    case scanAgain(PanelScanReason)
    case refused(status: Int, reason: String)
}

public struct PanelReadings: Sendable {
    private var completedHandshakeClosedEmpty = false

    public init() {}

    public mutating func record(_ observation: PanelObservation) -> PanelReading {
        switch observation {
        case .networkFailure: return .networkFailure
        case .closedAfterHandshake:
            if completedHandshakeClosedEmpty { return .scanAgain(.notPaired) }
            completedHandshakeClosedEmpty = true
            return .awaitingReply
        case .responseBytes:
            completedHandshakeClosedEmpty = false
            return .awaitingReply
        case let .requestAnswered(outcome):
            completedHandshakeClosedEmpty = false
            switch outcome {
            case .paired: return .paired
            case .notPaired: return .scanAgain(.notPaired)
            case let .refused(status, reason): return .refused(status: status, reason: reason)
            }
        }
    }
}

public enum PanelAttemptEnd: Equatable, Sendable {
    case timeout
    /// No saved address answered with the Mac's key: the pairing stays and the panel looks again in 5 s (the spec's
    /// "looks again every 5 s").
    case macNotFound
    case networkFailure
    case awaitingReply
    case refused
    case streamClosed
    case frameRefused
    case scanAgain(PanelScanReason)

    public enum NextStep: Equatable, Sendable {
        case retry(after: Duration)
        /// Stop until the owner's Retry, offering Scan again.
        case scanAgain(PanelScanReason)
    }

    public var nextStep: NextStep {
        switch self {
        case .timeout, .networkFailure, .awaitingReply, .refused, .streamClosed, .frameRefused:
            return .retry(after: .seconds(2))
        case .macNotFound:
            return .retry(after: .seconds(5))
        case let .scanAgain(reason):
            return .scanAgain(reason)
        }
    }
}
